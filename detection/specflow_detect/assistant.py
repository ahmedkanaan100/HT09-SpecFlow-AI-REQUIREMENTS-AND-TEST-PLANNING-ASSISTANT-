"""Optional reviewer assistant (Week 10). Off by default.

Why it is separate from the rest of the module
----------------------------------------------
Detection and test generation earn their place by being *checked*: forced tool use, a closed issue list,
verbatim-quote validation, and a reviewer who makes every decision. This assistant has none of that
machinery, so it is deliberately confined:

  * READ-ONLY. Its tools only read the store. It cannot accept, reject, edit, generate or delete anything.
    A reviewer's decision stays a reviewer's decision, which is a property the module claims and tests.
  * GROUNDED. Every tool returns records that already exist. The assistant has no tool that invents a
    finding, a test or a threshold.
  * CITED. The system prompt requires every claim to name the finding or test ID it rests on, so a reader
    can check it against the workspace.
  * OPTIONAL. Disabled unless SPECFLOW_ASSISTANT=on, and absent entirely unless langchain is installed.
    Nothing else in the pipeline imports it, so the Week 11 freeze is unaffected.

It exists because a reviewer facing a 44-requirement workspace after a revision has to cross-reference
findings, tests, trace flags and archived versions by hand to answer "what changed and which of my
decisions are now stale". That is a navigation problem, and it is the one thing here an LLM is a
reasonable tool for.

Week 12 additions
-----------------
  * A PRODUCT GUIDE it can search (specflow_detect/guide.py): a pre-loaded user guide, or one the user uploads,
    so "how do I..." questions are answered from a document and cite its section, not from the model's memory.
  * LIVE RUNS: tools over the run history (run_history.py), so "how long did the last run take, and where?"
    is answered from the recorded stage timings of real runs.
  * OFFLINE MODE (answer_offline): with no model available the assistant still answers, deterministically, from
    the guide and the stored records. Every answer states its mode. Still read-only.

Usage:
    from specflow_detect.assistant import Assistant, assistant_enabled, answer_offline, WorkspaceReader
    if assistant_enabled():
        print(Assistant(store).ask("which of my decisions went stale?")["answer"])
    print(answer_offline("how do I upload a revised version?", WorkspaceReader(store))["answer"])
"""
from __future__ import annotations

import os
import re
from typing import Any

from . import constants as C
from .guide import load_guide

SYSTEM_PROMPT = """You are a read-only assistant inside SpecFlow, a requirements review tool.

You help a human reviewer navigate findings, generated test cases and what a document revision changed.
You cannot change anything: accepting, rejecting and editing are the reviewer's decisions alone, and you
have no tool that writes. If asked to make or apply a decision, say plainly that the reviewer has to do it
and point them at the item.

Rules you must follow:
- Answer only from what the tools return. If the tools do not show it, say you cannot see it.
- Never invent a finding, a test case, a requirement, an ID or a threshold.
- Cite the ID (finding, test case or requirement) behind every claim you make, so it can be checked.
- When a test rests on an assumed threshold or a chosen reading, say so and say the requirement does not
  state it.
- For questions about how to use SpecFlow, call search_guide and answer from the sections it returns,
  naming the section you used. Do not describe screens or buttons the guide does not mention.
- For questions about runs, timing or performance, call list_runs or run_breakdown and quote the recorded
  seconds. Say when a run used the offline mock rather than the model.
- Be brief. A reviewer is mid-task."""

ENV_FLAG = "SPECFLOW_ASSISTANT"
ENV_MODEL = "SPECFLOW_ASSISTANT_MODEL"
DEFAULT_MODEL = C.DEFAULT_MODEL
MAX_ROWS = 40          # keep tool output small enough to stay readable in a prompt


def assistant_enabled() -> bool:
    """Opt-in only: the pipeline behaves identically when this is off."""
    return os.environ.get(ENV_FLAG, "").strip().lower() in ("1", "on", "true", "yes")


def langchain_available() -> bool:
    try:
        import langchain_anthropic  # noqa: F401
        from langchain.agents import create_agent  # noqa: F401
        return True
    except ImportError:
        try:
            import langchain_anthropic  # noqa: F401
            from langgraph.prebuilt import create_react_agent  # noqa: F401
            return True
        except ImportError:
            return False


def status() -> dict:
    """What the API reports when asked whether the assistant can run."""
    enabled, available = assistant_enabled(), langchain_available()
    has_key = bool(os.environ.get("ANTHROPIC_API_KEY"))
    if not enabled:
        reason = f"disabled; set {ENV_FLAG}=on to enable"
    elif not available:
        reason = "langchain and langchain-anthropic are not installed (pip install -r requirements-assistant.txt)"
    elif not has_key:
        reason = "ANTHROPIC_API_KEY is not set"
    else:
        reason = "ready"
    ready = enabled and available and has_key
    return {"enabled": enabled, "langchain_installed": available, "api_key_present": has_key,
            "ready": ready, "detail": reason,
            "model": os.environ.get(ENV_MODEL, DEFAULT_MODEL), "read_only": True,
            # Week 12: offline mode needs no model, so the assistant can always answer something
            "offline_available": True, "mode": "model" if ready else "offline"}


# --------------------------------------------------------------------------- read-only views of the store
class WorkspaceReader:
    """Every question the assistant can ask of the workspace. Read-only by construction: this class has
    no method that writes, and the assistant is given nothing else.

    The data is snapshotted once, in the calling thread. That keeps the agent away from the SQLite
    connection (its tools run in a thread pool, and the connection is thread-bound), and it means one
    answer describes one consistent point in time even if a reviewer is clicking at the same moment."""

    def __init__(self, store, guide=None) -> None:
        self._guide = guide if guide is not None else load_guide(store)
        self._runs = list(store.get_history(10)) if hasattr(store, "get_history") else []
        self._requirements = list(store.get_requirements())
        self._findings = list(store.get_findings())
        self._tests = list(store.get_test_cases())
        self._flags = list(store.get_trace_flags())
        self._changes = list(store.get_requirement_changes())
        self._versions = [{"version_id": v["version_id"], "archived_at": v["archived_at"],
                           "requirements": len(v.get("requirements", []))} for v in store.get_versions()]

    # -- summary ---------------------------------------------------------
    def overview(self) -> dict:
        reqs = self._requirements
        findings = self._findings
        tests = self._tests
        by_status: dict[str, int] = {}
        for f in findings:
            by_status[f["status"]] = by_status.get(f["status"], 0) + 1
        return {
            "requirements": len(reqs),
            "findings": len(findings),
            "findings_by_status": by_status,
            "test_cases": len(tests),
            "tests_resting_on_an_assumption": sum(1 for t in tests if t.get("assumptions")),
            "decisions_flagged_for_re_review": len(self._flags),
            "archived_versions": len(self._versions),
        }

    # -- findings --------------------------------------------------------
    def list_findings(self, status: str | None = None, issue_type: str | None = None) -> list[dict]:
        out = []
        for f in self._findings:
            if status and f["status"] != status:
                continue
            if issue_type and f["issue_type"] != issue_type:
                continue
            out.append({"finding_id": f["finding_id"], "requirement_id": f["requirement_id"],
                        "issue_type": f["issue_type"], "status": f["status"],
                        "confidence": f.get("confidence"), "evidence_quote": f.get("evidence_quote")})
        return out[:MAX_ROWS]

    def explain_finding(self, finding_id: str) -> dict:
        match = [f for f in self._findings if f["finding_id"] == finding_id]
        if not match:
            return {"error": f"no finding with id {finding_id!r}"}
        f = match[0]
        reqs = {r["requirement_id"]: r for r in self._requirements}
        tests = [t for t in self._tests if t.get("finding_id") == finding_id]
        flags = [x for x in self._flags if x["item_id"] == finding_id]
        return {
            "finding": {k: f.get(k) for k in ("finding_id", "requirement_id", "related_requirement_id",
                                              "issue_type", "evidence_quote", "explanation",
                                              "confidence", "status", "model")},
            "requirement_text": reqs.get(f["requirement_id"], {}).get("text"),
            "related_requirement_text": reqs.get(f.get("related_requirement_id") or "", {}).get("text"),
            "test_cases": [{"test_case_id": t["test_case_id"], "title": t["title"],
                            "expected_result": t["expected_result"], "status": t["status"],
                            "assumptions": t.get("assumptions", [])} for t in tests],
            "flagged_for_re_review": flags,
        }

    # -- the two things the FLC asked to be clear to users -----------------
    def list_assumptions(self) -> list[dict]:
        """Tests that chose a value or a reading the requirement never gave."""
        reqs = {r["requirement_id"]: r for r in self._requirements}
        out = []
        for t in self._tests:
            found = t.get("assumptions") or []
            if not found:
                continue
            out.append({"test_case_id": t["test_case_id"], "requirement_id": t["requirement_id"],
                        "requirement_text": reqs.get(t["requirement_id"], {}).get("text"),
                        "status": t["status"],
                        "assumptions": [{"kind": a["kind"], "text": a["text"]} for a in found]})
        return out[:MAX_ROWS]

    def list_stale_decisions(self) -> list[dict]:
        """Reviewed items whose requirement changed or was removed after the decision was made."""
        flags = self._flags
        findings = {f["finding_id"]: f for f in self._findings}
        tests = {t["test_case_id"]: t for t in self._tests}
        changes = {c["requirement_id"]: c for c in self._changes}
        out = []
        for flag in flags:
            item = findings.get(flag["item_id"]) or tests.get(flag["item_id"])
            change = changes.get(flag.get("requirement_id") or "")
            out.append({
                "item_type": flag["item_type"], "item_id": flag["item_id"],
                "requirement_id": flag.get("requirement_id"),
                "reason": flag["reason"], "detail": flag.get("detail"),
                "current_status": (item or {}).get("status"),
                "change_type": (change or {}).get("change_type"),
                "old_text": (change or {}).get("old_text"),
                "new_text": (change or {}).get("new_text"),
            })
        return out[:MAX_ROWS]

    def describe_revision(self) -> dict:
        """What the most recent revision changed, and what it archived."""
        changes = self._changes
        counts: dict[str, int] = {}
        for c in changes:
            counts[c["change_type"]] = counts.get(c["change_type"], 0) + 1
        versions = self._versions
        return {
            "change_counts": counts,
            "changes": [{"requirement_id": c["requirement_id"], "change_type": c["change_type"],
                         "old_text": c.get("old_text"), "new_text": c.get("new_text")}
                        for c in changes if c["change_type"] != "unchanged"][:MAX_ROWS],
            "archived_versions": versions,
            "note": ("Reviewer decisions on archived versions are kept. Ones that no longer apply are "
                     "flagged for re-review and are never changed automatically."),
        }

    # -- Week 12: the product guide and the live runs ----------------------
    def search_guide(self, query: str, k: int = 3) -> dict:
        """The guide sections that best match a question, with the guide's name so the answer can cite it."""
        return {"guide": self._guide.name, "guide_source": self._guide.source,
                "sections": self._guide.search(query, k)}

    def list_runs(self) -> list[dict]:
        """Recent analyses, newest first: what was analysed, live or mock, and how long it took."""
        out = []
        for r in self._runs:
            out.append({"run": r.get("history_id"), "label": r.get("label"), "status": r.get("status"),
                        "mode": r.get("mode"), "is_mock": r.get("is_mock"), "model": r.get("model"),
                        "started_at": r.get("started_at"), "backend_s": r.get("backend_s"),
                        "end_to_end_s": r.get("end_to_end_s"), "counts": r.get("counts"),
                        "error": r.get("error")})
        return out[:MAX_ROWS]

    def describe_run(self, run: int | None = None) -> dict:
        """One run's stages in order, with the seconds each took and the module that owns it."""
        if not self._runs:
            return {"error": "no runs recorded yet; analyse a document first"}
        pick = self._runs[0] if not run else next((r for r in self._runs if r.get("history_id") == run), None)
        if pick is None:
            return {"error": f"no run #{run} among the {len(self._runs)} most recent"}
        return {k: pick.get(k) for k in ("history_id", "label", "status", "mode", "is_mock", "model",
                                         "started_at", "backend_s", "end_to_end_s", "stages", "counts", "error")}

    def list_tests(self, requirement_id: str | None = None, status: str | None = None) -> list[dict]:
        out = []
        for t in self._tests:
            if requirement_id and t["requirement_id"] != requirement_id:
                continue
            if status and t["status"] != status:
                continue
            out.append({"test_case_id": t["test_case_id"], "requirement_id": t["requirement_id"],
                        "finding_id": t.get("finding_id"), "title": t["title"],
                        "expected_result": t["expected_result"], "status": t["status"],
                        "assumptions": t.get("assumptions", [])})
        return out[:MAX_ROWS]


# --------------------------------------------------------------------------- the agent
def build_tools(reader: WorkspaceReader) -> list:
    """LangChain tools over the reader. Every one is a read; none takes a write path."""
    from langchain_core.tools import tool

    @tool
    def workspace_overview() -> dict:
        """Counts for the current workspace: requirements, findings by status, tests, how many tests rest
        on an assumption, how many decisions are flagged for re-review, and how many versions are archived."""
        return reader.overview()

    @tool
    def list_findings(status: str = "", issue_type: str = "") -> list:
        """List findings, optionally filtered by status (pending, accepted, not_accepted) or by issue_type
        (ambiguous, missing_measure, untestable, duplicate_meaning, potential_conflict)."""
        return reader.list_findings(status or None, issue_type or None)

    @tool
    def explain_finding(finding_id: str) -> dict:
        """Everything stored about one finding: its requirement text, evidence quote, the model's
        explanation, the tests generated for it, and whether it is flagged for re-review."""
        return reader.explain_finding(finding_id)

    @tool
    def list_assumed_values() -> list:
        """Every test case that rests on a threshold or a reading the requirement never stated. These are
        the tests a reviewer has to confirm before approving."""
        return reader.list_assumptions()

    @tool
    def list_stale_decisions() -> list:
        """Reviewed findings and tests whose requirement changed or was removed after the decision was
        made, with the reason and the old and new requirement text."""
        return reader.list_stale_decisions()

    @tool
    def describe_revision() -> dict:
        """What the latest revision changed (added, modified, removed, unchanged) and which earlier
        versions of the document are archived."""
        return reader.describe_revision()

    @tool
    def list_test_cases(requirement_id: str = "", status: str = "") -> list:
        """List generated test cases, optionally for one requirement or one status."""
        return reader.list_tests(requirement_id or None, status or None)

    @tool
    def search_guide(query: str) -> dict:
        """Search the SpecFlow user guide (pre-loaded, or the one the user uploaded) for how to do something in
        the product. Returns the best-matching sections with their titles; answer from them and cite the title."""
        return reader.search_guide(query)

    @tool
    def list_runs() -> list:
        """Recent analyses, newest first: input, live model or offline mock, backend seconds, end-to-end seconds
        as measured in the browser, and counts of requirements, findings, tests and model calls."""
        return reader.list_runs()

    @tool
    def run_breakdown(run: int = 0) -> dict:
        """Stage-by-stage timing of one run (0 = the latest): extraction, candidate pairs, detection, test
        generation, store and export, and the browser render, each with its owning module."""
        return reader.describe_run(run or None)

    return [workspace_overview, list_findings, explain_finding, list_assumed_values,
            list_stale_decisions, describe_revision, list_test_cases, search_guide, list_runs, run_breakdown]


class Assistant:
    """Read-only reviewer assistant. Construct with a FindingStore; call .ask()."""

    def __init__(self, store, model: str | None = None, llm: Any = None, max_steps: int = 8) -> None:
        self.reader = WorkspaceReader(store)
        self.model = model or os.environ.get(ENV_MODEL, DEFAULT_MODEL)
        self.max_steps = max_steps
        self._llm = llm          # injectable, so tests never need a network call
        self._agent = None

    def _build(self):
        if self._agent is not None:
            return self._agent
        tools = build_tools(self.reader)
        llm = self._llm
        if llm is None:
            from langchain_anthropic import ChatAnthropic
            kwargs = {"model": self.model, "max_tokens": 1024}
            ws = os.environ.get("ANTHROPIC_WORKSPACE_ID")
            if ws:
                kwargs["default_headers"] = {"anthropic-workspace-id": ws}
            llm = ChatAnthropic(**kwargs)
        try:
            from langchain.agents import create_agent
            self._agent = create_agent(llm, tools, system_prompt=SYSTEM_PROMPT)
        except ImportError:
            from langgraph.prebuilt import create_react_agent
            self._agent = create_react_agent(llm, tools, prompt=SYSTEM_PROMPT)
        return self._agent

    def ask(self, question: str) -> dict:
        """Answer one question about the workspace. Returns {answer, tools_used, read_only}."""
        if not question or not question.strip():
            return {"error": "ask a question", "read_only": True}
        agent = self._build()
        result = agent.invoke({"messages": [{"role": "user", "content": question.strip()}]},
                              {"recursion_limit": self.max_steps * 2})
        messages = result.get("messages", []) if isinstance(result, dict) else []
        answer, tools_used = "", []
        for m in messages:
            name = getattr(m, "name", None)
            for call in (getattr(m, "tool_calls", None) or []):
                tools_used.append(call.get("name") if isinstance(call, dict) else getattr(call, "name", None))
            if getattr(m, "type", None) == "ai" or m.__class__.__name__ == "AIMessage":
                content = getattr(m, "content", "")
                if isinstance(content, list):
                    content = " ".join(part.get("text", "") for part in content if isinstance(part, dict))
                if content and not name:
                    answer = content
        return {"answer": answer.strip(), "tools_used": [t for t in tools_used if t],
                "model": self.model, "read_only": True, "mode": "model"}


# --------------------------------------------------------------------------- offline mode (Week 12)
# Deterministic, no model: route the question to the guide or to one stored view, and phrase the result.
# It never guesses: an unmatched question gets the closest guide sections and says so.
_ASKS_ABOUT_DATA = re.compile(r"\b(which|list|show|how many|latest|last|recent|my|our|current|this|so far)\b", re.I)
_INTENTS = [
    ("runs", re.compile(r"\b(runs?|latency|slow|fast|stages?|took|timing|seconds|end[- ]to[- ]end|e2e|performance)\b", re.I)),
    ("assumptions", re.compile(r"\b(assum\w*|thresholds?|amber|unstated|confirm)\b", re.I)),
    ("stale", re.compile(r"\b(stale|re-?review|revision|revised|changed|archived)\b", re.I)),
    ("pending", re.compile(r"\b(pending|undecided|not reviewed|left to review|outstanding)\b", re.I)),
    ("overview", re.compile(r"\b(how many|overview|summary|status|counts?|progress)\b", re.I)),
]
_STAGE_SHORT = {"extract": "Extract", "candidate_pairs": "Candidate pairs", "detection": "Detection",
                "test_generation": "Test generation", "store_export": "Store and export", "frontend": "UI render"}


def _secs(x) -> str:
    return "n/a" if x is None else (f"{x * 1000:.0f} ms" if x < 1 else f"{x:.1f} s")


def _describe_run(r: dict) -> str:
    kind = "offline mock (keyword detector, not the model)" if r.get("is_mock") else f"live model {r.get('model')}"
    head = (f"Run #{r.get('history_id')} ({r.get('label')}, {r.get('mode')} analysis, {kind}) "
            f"{'failed: ' + str(r.get('error')) if r.get('status') == 'error' else 'finished'}. "
            f"Backend time {_secs(r.get('backend_s'))}"
            + (f", {_secs(r.get('end_to_end_s'))} end to end in the browser." if r.get("end_to_end_s") else "."))
    lines = [head]
    for st in r.get("stages") or []:
        d = st.get("detail") or {}
        extra = ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in d.items()
                          if k in ("requirements", "pairs", "llm_calls", "findings", "tests", "source"))
        lines.append(f"- {_STAGE_SHORT.get(st['key'], st['key'])}, {st.get('owner')}: "
                     f"{_secs(st.get('seconds')) if st.get('seconds') is not None else st.get('state')}"
                     + (f"; {extra}" if extra else ""))
    c = r.get("counts") or {}
    lines.append(f"Totals: {c.get('requirements', 0)} requirements, {c.get('findings', 0)} findings, "
                 f"{c.get('test_cases', 0)} tests, {c.get('llm_calls', 0)} model calls.")
    return "\n".join(lines)


def answer_offline(question: str, reader: WorkspaceReader) -> dict:
    """Answer without a model. Returns {answer, mode, sources, tools_used, read_only, run?}."""
    q = (question or "").strip()
    if not q:
        return {"error": "ask a question", "read_only": True, "mode": "offline"}
    about_data = bool(_ASKS_ABOUT_DATA.search(q)) and not re.match(r"\s*(how (do|can|should) i|where|what (is|does|are))\b", q, re.I)
    intent = next((name for name, rx in _INTENTS if rx.search(q)), None) if about_data else None
    out = {"mode": "offline", "read_only": True, "sources": [], "tools_used": []}

    if intent == "runs":
        r = reader.describe_run()
        out["tools_used"] = ["run_breakdown"]
        if "history_id" not in r:          # describe_run returned {"error": ...}: nothing recorded yet
            out["answer"] = "No runs are recorded yet. Analyse a document or load the sample set, then ask again."
        else:
            out["answer"], out["run"] = _describe_run(r), r
            out["sources"] = [{"kind": "run", "id": str(r.get("history_id"))}]
        return out
    if intent == "assumptions":
        items = reader.list_assumptions()
        out["tools_used"] = ["list_assumed_values"]
        if not items:
            out["answer"] = "No test case rests on an assumed value or reading."
        else:
            lines = [f"{len(items)} test case(s) rest on something the requirement does not state. Confirm each "
                     f"with the requirement owner before approving:"]
            for t in items[:12]:
                lines.append(f"- {t['test_case_id']} ({t['requirement_id']}, {t['status']}): "
                             + "; ".join(a["text"] for a in t["assumptions"])[:160])
            out["answer"] = "\n".join(lines)
            out["sources"] = [{"kind": "test_case", "id": t["test_case_id"]} for t in items[:12]]
        return out
    if intent == "stale":
        items, rev = reader.list_stale_decisions(), reader.describe_revision()
        out["tools_used"] = ["list_stale_decisions", "describe_revision"]
        counts = ", ".join(f"{v} {k}" for k, v in sorted(rev["change_counts"].items())) or "no revision recorded"
        lines = [f"Last revision: {counts}. {len(rev['archived_versions'])} earlier version(s) archived."]
        if items:
            lines.append(f"{len(items)} decision(s) need re-review:")
            lines += [f"- {i['item_id']} ({i['requirement_id']}): {i['reason']}, now {i['current_status']}"
                      for i in items[:12]]
            out["sources"] = [{"kind": i["item_type"], "id": i["item_id"]} for i in items[:12]]
        else:
            lines.append("No reviewed decision is flagged for re-review.")
        out["answer"] = "\n".join(lines)
        return out
    if intent == "pending":
        items = reader.list_findings(status="pending")
        out["tools_used"] = ["list_findings"]
        out["answer"] = (f"{len(items)} finding(s) still pending:\n" + "\n".join(
            f"- {f['finding_id']} ({f['issue_type']}): \"{f['evidence_quote']}\"" for f in items[:15])
            if items else "No findings are pending.")
        out["sources"] = [{"kind": "finding", "id": f["finding_id"]} for f in items[:15]]
        return out
    if intent == "overview":
        o = reader.overview()
        out["tools_used"] = ["workspace_overview"]
        by = ", ".join(f"{v} {k.replace('_', ' ')}" for k, v in sorted(o["findings_by_status"].items())) or "none"
        out["answer"] = (f"{o['requirements']} requirements, {o['findings']} findings ({by}), {o['test_cases']} test "
                         f"cases, of which {o['tests_resting_on_an_assumption']} rest on an assumption. "
                         f"{o['decisions_flagged_for_re_review']} decision(s) flagged for re-review; "
                         f"{o['archived_versions']} archived version(s).")
        return out

    hits = reader.search_guide(q)
    out["tools_used"] = ["search_guide"]
    secs = hits["sections"]
    if not secs:
        out["answer"] = (f"I could not find that in the guide ({hits['guide']}). Try naming the tab or the action, "
                         "for example \"upload a revision\" or \"approve a test\".")
        return out
    best = secs[0]
    text = best["text"] if len(best["text"]) <= 1200 else best["text"][:1200].rsplit(" ", 1)[0] + " ..."
    out["answer"] = f"From the guide, \"{best['path']}\":\n\n{text}"
    if len(secs) > 1 and secs[1]["score"] >= 0.6 * best["score"]:
        out["answer"] += f"\n\nSee also: \"{secs[1]['path']}\"."
    out["sources"] = [{"kind": "guide", "id": s["path"]} for s in secs[:2]]
    out["guide"] = hits["guide"]
    return out
