"""Week 8: test-case quality rubric (1-5 on three dimensions).

The validator in testgen.py answers "is this test well formed?" with a yes/no. The rubric answers the
different question "is this test any good?", which only a reviewer can finally decide.

What this module does is compute the objective signals a reviewer would otherwise count by hand
(term overlap with the requirement, number of steps, numbers in the expected result, ...) and turn them
into a SUGGESTED score per dimension using the documented bucket rules below. The suggested score is a
starting point to speed up review, not a verdict: scripts/make_rubric_sheet.py writes it into a sheet
next to empty reviewer columns, and the reviewer's score is the one that counts.

Dimensions (docs/test_quality_rubric.md holds the full anchors):
  verifies    does the test actually exercise what the requirement says?
  concrete    can a tester run it without inventing anything?
  measurable  is the pass/fail decision objective?
"""
from __future__ import annotations

import re
import statistics
from dataclasses import dataclass, field

DIMENSIONS = ("verifies", "concrete", "measurable")

# Short function words carry no topical signal, so they are dropped before measuring overlap.
_STOP = frozenset("""a an and are as at be been by for from has have if in into is it its of on or shall should that
the their then there these this to under until up was were when where which while will with within without must may
each any all both other such no not only own same than too very can could would system test tests case""".split())
_WORD = re.compile(r"[A-Za-z][A-Za-z0-9_-]+")
_NUMBER = re.compile(r"\b\d+(?:\.\d+)?\s*(?:%|ms|s|sec|secs|seconds?|m|min|mins|minutes?|h|hours?|days?|months?|years?|"
                     r"kb|mb|gb|hz|khz|°c|c|f|px|chars?|characters?|bytes?|items?|users?|times?|attempts?|entries?)?\b")
_COMPARATOR = re.compile(r"\b(?:at most|at least|no more than|no fewer than|not exceed|within|exactly|equal to|"
                         r"greater than|less than|between|>=|<=|==|>|<)\b", re.I)
_STATE = re.compile(
    r"\b(?:is|are|shall be|must be|returns?|displays?|shows?|logs?|contains?|rejects?|accepts?|grants?|denies?|"
    r"completes?|completed|finish(?:es|ed)?|responds?|renders?|rendered|loads?|loaded|succeeds?|fails?|starts?|"
    r"stops?|appears?|matches?|equals?|remains?|exceeds?|occurs?|triggers?|triggered|unlocks?|unlocked|locks?|"
    r"locked|opens?|opened|closes?|closed|delivers?|delivered|arrives?|arrived|stored|written|created|deleted|"
    r"updated|archived|enabled|disabled|present|absent|visible|recorded|sent|received|granted|denied|found|"
    r"removed|retained)\b", re.I)
_VAGUE = re.compile(r"\b(?:quickly|fast|slow|soon|promptly|timely|reasonable|appropriate|acceptable|good|bad|"
                    r"properly|correctly|as expected|user-friendly|intuitive|seamless|robust|efficient|smooth)\b", re.I)
_PLACEHOLDER = re.compile(r"\bTBD\b|\bTODO\b|\bTBC\b|\?\?\?|\.\.\.|…|\betc\.?(?=\s|$)|<[^<>\n]{1,40}>", re.I)
_ASSUMED = re.compile(r"assum\w*|confirm with (?:the )?requirement owner|interpretation:", re.I)

MAX_TOTAL = 5 * len(DIMENSIONS)


def content_words(text: str) -> set:
    return {w.lower() for w in _WORD.findall(text or "") if w.lower() not in _STOP and len(w) > 2}


def overlap(requirement_text: str, test_text: str) -> float:
    """Share of the requirement's content words that also appear in the test. 0.0 when the requirement is empty."""
    req = content_words(requirement_text)
    if not req:
        return 0.0
    return round(len(req & content_words(test_text)) / len(req), 4)


@dataclass
class Signals:
    """Objective, countable facts about one test case."""
    test_case_id: str
    requirement_id: str
    finding_id: str | None = None
    traceable: bool = True            # requirement (and finding, when given) exist in the run
    term_overlap: float = 0.0         # share of requirement content words present in the test
    mentions_evidence: bool = False   # test text mentions the finding's evidence quote terms
    n_steps: int = 0
    n_preconditions: int = 0
    shortest_step_words: int = 0
    has_placeholder: bool = False
    expected_has_number: bool = False
    expected_has_comparator: bool = False
    expected_has_state: bool = False
    expected_has_vague_word: bool = False
    assumption_marked: bool = False   # an assumed threshold is present AND labelled as one
    suggested: dict = field(default_factory=dict)

    def to_row(self) -> dict:
        row = {"test_case_id": self.test_case_id, "requirement_id": self.requirement_id,
               "finding_id": self.finding_id or "", "traceable": int(self.traceable),
               "term_overlap": self.term_overlap, "mentions_evidence": int(self.mentions_evidence),
               "n_preconditions": self.n_preconditions, "n_steps": self.n_steps,
               "shortest_step_words": self.shortest_step_words, "has_placeholder": int(self.has_placeholder),
               "expected_has_number": int(self.expected_has_number),
               "expected_has_comparator": int(self.expected_has_comparator),
               "expected_has_state": int(self.expected_has_state),
               "expected_has_vague_word": int(self.expected_has_vague_word),
               "assumption_marked": int(self.assumption_marked)}
        for d in DIMENSIONS:
            row[f"suggested_{d}"] = self.suggested.get(d)
        row["suggested_total"] = self.suggested.get("total")
        return row


_CLAUSE_SPLIT = re.compile(r";\s*|,\s+|\s+and\s+")


def clause_of(requirement_text: str, evidence_quote: str) -> str:
    """The clause of a stacked requirement that holds the finding's evidence: the requirement split at
    'and', commas and semicolons, keeping every piece the quote touches. Falls back to the whole text."""
    text = requirement_text or ""
    start = text.find(evidence_quote or "\0")
    if not evidence_quote or start < 0:
        return text
    end = start + len(evidence_quote)
    pieces, pos = [], 0
    for m in _CLAUSE_SPLIT.finditer(text):
        pieces.append((pos, m.start()))
        pos = m.end()
    pieces.append((pos, len(text)))
    kept = [(a, b) for a, b in pieces if a < end and b > start]
    return text[kept[0][0]:kept[-1][1]] if kept else text


def signals_for(test: dict, requirement_text: str, finding: dict | None = None, traceable: bool = True,
                stacked: bool = False) -> Signals:
    """stacked=True when the requirement carries two or more findings. A correct test then answers only the
    clause its own finding sits in, so term overlap is measured against that clause (Week 10 bias fix)."""
    steps = [s for s in test.get("steps") or [] if s.strip()]
    pre = [p for p in test.get("preconditions") or [] if p.strip()]
    expected = test.get("expected_result") or ""
    whole = " ".join([test.get("title") or "", *pre, *steps, expected])

    ev = (finding or {}).get("evidence_quote") or ""
    ev_words = content_words(ev)
    scope = clause_of(requirement_text, ev) if stacked and finding else requirement_text
    sig = Signals(
        test_case_id=test.get("test_case_id", ""),
        requirement_id=test.get("requirement_id", ""),
        finding_id=test.get("finding_id"),
        traceable=traceable,
        term_overlap=overlap(scope, whole),
        mentions_evidence=bool(ev_words) and len(ev_words & content_words(whole)) / len(ev_words) >= 0.5,
        n_steps=len(steps),
        n_preconditions=len(pre),
        shortest_step_words=min((len(s.split()) for s in steps), default=0),
        has_placeholder=bool(_PLACEHOLDER.search(whole)),
        expected_has_number=bool(_NUMBER.search(expected)),
        expected_has_comparator=bool(_COMPARATOR.search(expected)),
        expected_has_state=bool(_STATE.search(expected)),
        expected_has_vague_word=bool(_VAGUE.search(expected)),
        assumption_marked=bool(_ASSUMED.search(" ".join(pre) + " " + expected)),
    )
    sig.suggested = suggest(sig)
    return sig


def suggest(s: Signals) -> dict:
    """Bucket rules turning the signals into a suggested 1-5 per dimension. Documented in docs/test_quality_rubric.md."""
    # --- verifies: does it exercise this requirement?
    if not s.traceable:
        verifies = 1
    elif s.term_overlap >= 0.55 and (s.mentions_evidence or s.finding_id is None):
        verifies = 5
    elif s.term_overlap >= 0.40:
        verifies = 4
    elif s.term_overlap >= 0.25:
        verifies = 3
    elif s.term_overlap >= 0.12:
        verifies = 2
    else:
        verifies = 1

    # --- concrete: can a tester run it as written?
    if s.has_placeholder or s.n_steps == 0:
        concrete = 1
    elif s.n_steps >= 3 and s.n_preconditions >= 1 and s.shortest_step_words >= 5:
        concrete = 5
    elif s.n_steps >= 3 and s.n_preconditions >= 1:
        concrete = 4
    elif s.n_steps >= 2:
        concrete = 3
    else:
        concrete = 2

    # --- measurable: is pass/fail objective?
    objective = s.expected_has_number or s.expected_has_comparator
    if s.expected_has_vague_word:
        measurable = 2 if objective else 1
    elif objective and s.expected_has_state:
        measurable = 5
    elif objective:
        measurable = 4
    elif s.expected_has_state:
        measurable = 3
    else:
        measurable = 2

    out = {"verifies": verifies, "concrete": concrete, "measurable": measurable}
    out["total"] = sum(out.values())
    return out


def summarize(rows: list[dict], prefix: str = "suggested") -> dict:
    """Distribution of scores over a sheet. Works on suggested_* or reviewer_* columns."""
    out = {"n": len(rows), "scored": 0}
    totals = []
    for d in DIMENSIONS:
        vals = [r[f"{prefix}_{d}"] for r in rows if isinstance(r.get(f"{prefix}_{d}"), (int, float))]
        out[d] = {
            "n": len(vals),
            "mean": round(statistics.fmean(vals), 2) if vals else None,
            "min": min(vals) if vals else None,
            "max": max(vals) if vals else None,
            "distribution": {str(k): sum(1 for v in vals if v == k) for k in range(1, 6)} if vals else {},
        }
    for r in rows:
        vals = [r.get(f"{prefix}_{d}") for d in DIMENSIONS]
        if all(isinstance(v, (int, float)) for v in vals):
            totals.append(sum(vals))
    out["scored"] = len(totals)
    out["total"] = {
        "mean": round(statistics.fmean(totals), 2) if totals else None,
        "min": min(totals) if totals else None,
        "max": max(totals) if totals else None,
        "max_possible": MAX_TOTAL,
        "at_or_above_12": sum(1 for t in totals if t >= 12) if totals else 0,
        "below_9": sum(1 for t in totals if t < 9) if totals else 0,
    }
    return out


SHEET_COLUMNS = [
    "test_case_id", "requirement_id", "finding_id", "requirement_text", "issue_type", "test_title",
    "expected_result", "traceable", "term_overlap", "mentions_evidence", "n_preconditions", "n_steps",
    "shortest_step_words", "has_placeholder", "expected_has_number", "expected_has_comparator",
    "expected_has_state", "expected_has_vague_word", "assumption_marked",
    "suggested_verifies", "suggested_concrete", "suggested_measurable", "suggested_total",
    # reviewer fills these in; they override the suggestion
    "reviewer_verifies", "reviewer_concrete", "reviewer_measurable", "reviewer_comment",
]
