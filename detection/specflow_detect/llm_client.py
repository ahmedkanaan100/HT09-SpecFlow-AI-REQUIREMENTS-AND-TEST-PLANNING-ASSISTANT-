"""LLM clients behind one tiny interface so the pipeline never cares which one it is talking to.

* AnthropicClient  - the real thing. Forced tool use: the model must answer by calling the tool.
* MockClient       - deterministic keyword heuristics, NO LLM. Lets everyone run the pipeline offline
                     and gives Ahmed Kanaan realistic sample data. Its numbers are NOT LLM results and
                     must never be reported as such (run JSON carries model="mock-heuristic").
* ScriptedClient   - returns pre-written responses; used by the tests to inject bad model output.
"""
from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass
from typing import Any, Callable, Protocol

from . import constants as C


@dataclass
class LLMResponse:
    tool_input: dict | None
    model: str
    latency_s: float = 0.0
    input_tokens: int | None = None
    output_tokens: int | None = None
    stop_reason: str | None = None
    error: str | None = None


class LLMClient(Protocol):
    model: str
    is_mock: bool

    def complete(self, system: str, user: str, tool: dict) -> LLMResponse: ...


# --------------------------------------------------------------------------- real client
class AnthropicClient:
    is_mock = False

    def __init__(
        self,
        model: str | None = None,
        api_key: str | None = None,
        temperature: float | None = None,
        max_tokens: int = 4096,
        max_retries: int = 3,
        timeout: float = 120.0,
    ) -> None:
        try:
            import anthropic
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError("The 'anthropic' package is required: pip install -r requirements.txt") from exc
        self._anthropic = anthropic
        self.model = model or os.environ.get("SPECFLOW_MODEL", C.DEFAULT_MODEL)
        if temperature is None:
            env = os.environ.get("SPECFLOW_TEMPERATURE", "0")
            temperature = None if env.strip().lower() == "none" else float(env)
        # Newer SDK versions no longer accept `temperature` (and some models reject it); only send it when
        # the installed SDK's messages.create still has the parameter.
        import inspect
        params = inspect.signature(anthropic.resources.messages.Messages.create).parameters
        self.temperature = temperature if "temperature" in params else None  # None = do not send the parameter
        self.max_tokens = max_tokens
        # Keys that are not scoped to a workspace need a workspace id (ANTHROPIC_WORKSPACE_ID).
        self.workspace_id = os.environ.get("ANTHROPIC_WORKSPACE_ID") or None
        self._workspace_kwarg = "workspace_id" in params
        headers = {"anthropic-workspace-id": self.workspace_id} if self.workspace_id and not self._workspace_kwarg else None
        self._client = anthropic.Anthropic(api_key=api_key, max_retries=max_retries, timeout=timeout, default_headers=headers)
        # Some newer models reject a forced tool_choice; we then fall back to "auto" plus an explicit
        # instruction (the validators still reject any reply that is not a proper tool call).
        self.forced_tool_choice = os.environ.get("SPECFLOW_TOOL_CHOICE", "forced").strip().lower() != "auto"

    def complete(self, system: str, user: str, tool: dict) -> LLMResponse:
        kwargs: dict[str, Any] = dict(
            model=self.model,
            max_tokens=self.max_tokens,
            system=system,
            messages=[{"role": "user", "content": user}],
            tools=[tool],
        )
        if self.temperature is not None:
            kwargs["temperature"] = self.temperature
        if self.workspace_id and self._workspace_kwarg:
            kwargs["workspace_id"] = self.workspace_id
        t0 = time.perf_counter()
        try:
            resp = self._create(kwargs, system, tool)
        except self._anthropic.BadRequestError as exc:
            if not (self.forced_tool_choice and "tool_choice" in str(exc)):
                return LLMResponse(None, self.model, time.perf_counter() - t0, error=f"{type(exc).__name__}: {exc}")
            self.forced_tool_choice = False  # remember for the rest of the run
            try:
                resp = self._create(kwargs, system, tool)
            except self._anthropic.APIError as exc2:
                return LLMResponse(None, self.model, time.perf_counter() - t0, error=f"{type(exc2).__name__}: {exc2}")
        except self._anthropic.APIError as exc:
            return LLMResponse(None, self.model, time.perf_counter() - t0, error=f"{type(exc).__name__}: {exc}")
        latency = time.perf_counter() - t0
        tool_input = None
        for block in resp.content:
            if getattr(block, "type", None) == "tool_use" and block.name == tool["name"]:
                tool_input = block.input
                break
        usage = getattr(resp, "usage", None)
        return LLMResponse(
            tool_input=tool_input,
            model=self.model,
            latency_s=latency,
            input_tokens=getattr(usage, "input_tokens", None),
            output_tokens=getattr(usage, "output_tokens", None),
            stop_reason=resp.stop_reason,
            error=None if tool_input is not None else "model did not call the tool",
        )

    def _create(self, kwargs: dict, system: str, tool: dict):
        if self.forced_tool_choice:
            call = {**kwargs, "tool_choice": {"type": "tool", "name": tool["name"]}}
        else:
            call = {**kwargs, "tool_choice": {"type": "auto"},
                    "system": system + f"\n\nRespond only by calling the {tool['name']} tool exactly once; do not reply in prose."}
        return self._client.messages.create(**call)


# --------------------------------------------------------------------------- scripted test double
class ScriptedClient:
    """Return queued responses in order. Each item may be a dict (tool input), an LLMResponse,
    or a callable(system, user, tool) -> dict | LLMResponse. Records every call in .calls."""

    is_mock = True

    def __init__(self, responses: list, model: str = "scripted") -> None:
        self._queue = list(responses)
        self.model = model
        self.calls: list[dict] = []

    def complete(self, system: str, user: str, tool: dict) -> LLMResponse:
        self.calls.append({"system": system, "user": user, "tool": tool["name"]})
        if not self._queue:
            raise AssertionError("ScriptedClient ran out of queued responses")
        item = self._queue.pop(0)
        if callable(item):
            item = item(system, user, tool)
        if isinstance(item, LLMResponse):
            return item
        return LLMResponse(tool_input=item, model=self.model, latency_s=0.001, input_tokens=10, output_tokens=10, stop_reason="tool_use")


# --------------------------------------------------------------------------- offline heuristic mock
_REQ_RE = re.compile(r'<requirement id="(?P<id>[^"]*)">\n(?P<text>.*?)\n</requirement>', re.S)
_PAIR_RE = re.compile(
    r"<pair>\s*<similarity>(?P<sim>[^<]*)</similarity>\s*<suspected_type>(?P<st>[^<]*)</suspected_type>\s*"
    r'<requirement_a id="(?P<ida>[^"]*)">\n(?P<ta>.*?)\n</requirement_a>\s*'
    r'<requirement_b id="(?P<idb>[^"]*)">\n(?P<tb>.*?)\n</requirement_b>\s*</pair>',
    re.S,
)

_LEXICON: dict[str, list[re.Pattern]] = {
    "ambiguous": [re.compile(p, re.I) for p in (r"\bappropriate\b", r"\betc\.?", r"\band so on\b", r"\bas needed\b", r"\band it (?:shall|must|will)\b")],
    "missing_measure": [
        re.compile(p, re.I)
        for p in (r"\bquickly\b", r"\bfast\b", r"\btimely manner\b", r"\ba reasonable amount of time\b", r"\ba large number of\b", r"\bhigh availability\b")
    ],
    "untestable": [
        re.compile(p, re.I)
        for p in (r"\buser[- ]friendly\b", r"\bintuitive\b", r"\beasy[- ]to[- ]use\b", r"\brobust\b", r"\bthe best possible\b", r"\ball possible\b", r"\bseamless\b")
    ],
}
_MOCK_PAIR_MIN_SIMILARITY = 0.7


class MockClient:
    """Keyword heuristics standing in for an LLM. NOT an evaluation baseline - plumbing only."""

    is_mock = True
    model = "mock-heuristic"

    def __init__(self) -> None:
        self.calls: list[dict] = []

    def complete(self, system: str, user: str, tool: dict) -> LLMResponse:
        self.calls.append({"system": system, "user": user, "tool": tool["name"]})
        t0 = time.perf_counter()
        if tool["name"] == "propose_test_cases":
            results = self._tests(user)
            payload = {"test_cases": results}
        elif 'mode="pair"' in user:
            results = self._pairs(user)
            payload = {"results": results}
        else:
            results = self._singles(user)
            payload = {"results": results}
        return LLMResponse(
            tool_input=payload,
            model=self.model,
            latency_s=time.perf_counter() - t0,
            input_tokens=len(user) // 4,
            output_tokens=40 * max(1, len(results)),
            stop_reason="tool_use",
        )

    @staticmethod
    def _singles(user: str) -> list[dict]:
        results = []
        for m in _REQ_RE.finditer(user):
            findings = []
            body = m.group("text")
            still = re.search(r"<still_to_check>(.*?)</still_to_check>", body)
            allowed = {t.strip() for t in still.group(1).split(",")} if still else None
            text = body.split("\n<already_reported>")[0]
            for issue_type, patterns in _LEXICON.items():
                if allowed is not None and issue_type not in allowed:
                    continue
                for pat in patterns:
                    hit = pat.search(text)
                    if hit:
                        findings.append(
                            {
                                "issue_type": issue_type,
                                "evidence_quote": hit.group(0),
                                "confidence": 0.7,
                                "explanation": f"Mock heuristic matched the phrase '{hit.group(0)}' (keyword rule, not an LLM judgement).",
                            }
                        )
                        break
            results.append({"requirement_id": m.group("id"), "related_requirement_id": None, "findings": findings})
        return results

    @staticmethod
    def _tests(user: str) -> list[dict]:
        import html as _html
        out = []
        for m in _TG_REQ_RE.finditer(user):
            rid = m.group("id")
            findings = list(_TG_FINDING_RE.finditer(m.group("findings")))
            targets = [(f.group("fid"), f.group("it"), _html.unescape(f.group("q")), f.group("rel")) for f in findings] or [(None, None, "", None)]
            for fid, it, q, rel in targets:
                title, steps, expected = _MOCK_TEST_TEMPLATES.get(it, _MOCK_TEST_TEMPLATES[None])
                fmt = dict(rid=rid, rel=rel or "", q=q)
                out.append({
                    "requirement_id": rid, "finding_id": fid, "title": title.format(**fmt),
                    "preconditions": ["MOCK test case (template, not an LLM proposal)", "System under test deployed in the reference environment"],
                    "steps": [s.format(**fmt) for s in steps], "expected_result": expected.format(**fmt),
                })
        return out

    @staticmethod
    def _pairs(user: str) -> list[dict]:
        results = []
        for m in _PAIR_RE.finditer(user):
            findings = []
            try:
                sim = float(m.group("sim"))
            except ValueError:
                sim = 0.0
            issue = C.SUSPECTED_TO_ISSUE.get(m.group("st"))
            if issue and sim >= _MOCK_PAIR_MIN_SIMILARITY:
                head = re.match(r"\S+(?:\s+\S+){0,7}", m.group("ta").strip())
                findings.append(
                    {
                        "issue_type": issue,
                        "evidence_quote": head.group(0) if head else m.group("ta").strip(),
                        "confidence": 0.6,
                        "explanation": f"Mock heuristic trusted the upstream suspected_type={m.group('st')} (similarity {sim}); not an LLM judgement.",
                    }
                )
            results.append({"requirement_id": m.group("ida"), "related_requirement_id": m.group("idb"), "findings": findings})
        return results


_TG_REQ_RE = re.compile(r'<requirement id="(?P<id>[^"]*)">\n<text>\n(?P<text>.*?)\n</text>\n<findings>\n?(?P<findings>.*?)</findings>', re.S)
_TG_FINDING_RE = re.compile(r'<finding id="(?P<fid>[^"]*)" issue_type="(?P<it>[^"]*)"(?: related_requirement_id="(?P<rel>[^"]*)")? evidence_quote="(?P<q>[^"]*)">')

# Template tests per issue type: (title, steps, expected_result). {q} = evidence quote, {rid}/{rel} = ids.
_MOCK_TEST_TEMPLATES = {
    None: ("Verify {rid} as written",
           ["Set up the system in the reference test configuration", "Perform the behaviour stated in {rid} 10 times",
            "Record the observed outcome of each attempt"],
           "The behaviour stated in {rid} is observed in 10 of 10 attempts."),
    "missing_measure": ("Measure '{q}' in {rid}",
                        ["Set up the system in the reference test configuration", "Exercise the behaviour described by '{q}' 20 times",
                         "Record the measured value for each attempt"],
                        "At least 19 of 20 measurements are within 2 s (assumed threshold - confirm with requirement owner)."),
    "ambiguous": ("Pin down the reading of '{q}' in {rid}",
                  ["Write down the chosen interpretation of '{q}' for the test log", "Perform the behaviour stated in {rid} under that interpretation",
                   "Record the observed outcome"],
                  "The outcome matches the stated interpretation in 5 of 5 attempts."),
    "untestable": ("Measurable proxy for '{q}' in {rid}",
                   ["Recruit 5 representative users for the session", "Ask each user to complete the core task covered by {rid}",
                    "Record task completion and error counts per user"],
                   "At least 4 of 5 users complete the task with 0 errors (assumed criterion - confirm with requirement owner)."),
    "potential_conflict": ("Boundary test for {rid} vs {rel}",
                           ["Prepare data at the boundary where {rid} and {rel} disagree", "Trigger the behaviour covered by both requirements",
                            "Record which requirement the observed outcome satisfies"],
                           "Exactly 1 of {rid} or {rel} is satisfied by the observed outcome, confirming the conflict for the reviewer."),
    "duplicate_meaning": ("Shared behaviour of {rid} and {rel}",
                          ["Set up the system in the reference test configuration", "Perform the behaviour described in both {rid} and {rel}",
                           "Record the observed outcome"],
                          "The behaviour is observed in 10 of 10 attempts and is recorded against both {rid} and {rel}."),
}


def make_client(kind: str, model: str | None = None) -> LLMClient:
    if kind == "mock":
        return MockClient()
    if kind == "anthropic":
        return AnthropicClient(model=model)
    raise ValueError(f"unknown client kind {kind!r} (use 'mock' or 'anthropic')")
