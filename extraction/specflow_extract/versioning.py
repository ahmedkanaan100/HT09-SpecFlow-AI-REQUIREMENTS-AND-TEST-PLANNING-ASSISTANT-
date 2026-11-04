"""Version handling: match the requirements of two versions of one document, keep ids stable, flag what changed.

    diff = diff_versions(old_records, new_records)                 # VersionDiff
    diff.records        # the new version's records, with ids carried over from the old version
    diff.changes        # one change record per requirement (unchanged / modified / added / removed)
    handoff = flag_affected(diff, findings, test_cases)            # what Ahmed Kanaan's traceability must re-review

Matching is layered (docs/version_handling_design.md); every layer is one-to-one and greedy by score:
  1. exact       - same match key (case, whitespace, quotes/dashes and punctuation normalized)  -> unchanged
  2. anchored    - same document label ("SR-01", "3.1.2 a)") with similarity >= low_threshold, or
                   same section and same ordinal in that section with similarity >= anchor_threshold -> modified
  3. similarity  - any remaining pair with similarity >= low_threshold                          -> modified
                   (low_confidence when similarity < match_threshold)
  4. left over   - old -> removed (id retired), new -> added (new id, never one used before)
Re-ordered or moved requirements stay `unchanged`; `moved` records that their relative order or section changed.

Ids: unchanged and modified requirements keep the old id. Added ones keep the id the extractor gave them
(sha1 of doc | section | text) unless that id was ever issued before, in which case they get the next free
"-<n>" suffix. The IdLedger remembers every id issued for a document, so retired ids are never reused.
"""
from __future__ import annotations

import copy
import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path
from typing import Callable

DIFF_FORMAT_VERSION = "1.0.0"
HANDOFF_FORMAT_VERSION = "1.0.0"

UNCHANGED, MODIFIED, ADDED, REMOVED = "unchanged", "modified", "added", "removed"


@dataclass(frozen=True)
class MatchConfig:
    """Thresholds (0..1). Change them here or from the CLI, never inside the matching code."""
    match_threshold: float = 0.85    # >= this: a confident match
    low_threshold: float = 0.60      # [low, match): still a match, but `low_confidence: true`
    anchor_threshold: float = 0.70   # same section + ordinal needs at least this (a shared label only needs low)
    similarity: Callable[[str, str], float] | None = field(default=None, compare=False)  # default: lexical

    def to_dict(self) -> dict:
        name = getattr(self.similarity, "__qualname__", None) if self.similarity else "lexical"
        return {"match_threshold": self.match_threshold, "low_threshold": self.low_threshold,
                "anchor_threshold": self.anchor_threshold, "similarity": name}


# --------------------------------------------------------------------------- text keys and similarity
def match_key(text: str) -> str:
    """Case, whitespace, quotes, dashes and punctuation normalized: the 'exact match' key."""
    s = (text or "").lower().replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    s = re.sub(r"[‐-―]", "-", s)
    s = re.sub(r"(?<=\w)[.,](?=\d)", "", s)        # keep "1.2" / "1,000" as one token
    s = re.sub(r"[^\w\s%]", " ", s)
    return " ".join(s.split())


def lexical_similarity(a: str, b: str) -> float:
    """Mean of the character-level and word-level difflib ratios of the match keys.
    The word-level ratio stops two sentences that share boilerplate ('The system shall ...') looking alike."""
    ka, kb = match_key(a), match_key(b)
    if not ka and not kb:
        return 1.0
    if not ka or not kb:
        return 0.0
    chars = SequenceMatcher(None, ka, kb, autojunk=False).ratio()
    words = SequenceMatcher(None, ka.split(), kb.split(), autojunk=False).ratio()
    return round((chars + words) / 2, 4)


def _text(rec: dict) -> str:
    return rec.get("normalized_text") or rec.get("text") or ""


def _section_key(rec: dict) -> str:
    sec = rec.get("section")
    if sec:
        return str(sec)
    title = rec.get("section_title")
    return re.sub(r"\s+", " ", title).strip().lower() if title else ""


@dataclass
class _Item:
    idx: int            # position in its version
    rec: dict
    key: str
    section: str
    ordinal: int        # position among the requirements of its section
    label: str | None


def _items(records: list[dict]) -> list[_Item]:
    out, per_section = [], {}
    for i, r in enumerate(records):
        sec = _section_key(r)
        per_section[sec] = per_section.get(sec, 0) + 1
        out.append(_Item(i, r, match_key(_text(r)), sec, per_section[sec], r.get("label")))
    return out


# --------------------------------------------------------------------------- id ledger
@dataclass
class IdLedger:
    """Every requirement id ever issued for one document, so a retired id is never handed out again.

    Persist it next to the document's outputs (`--ledger`); without one, only the ids in the old version are
    protected (an id retired two versions ago could come back if its exact text returns)."""
    doc_id: str | None = None
    ids: dict[str, dict] = field(default_factory=dict)     # id -> {first_version, last_version, status, retired_in}
    versions: list[str] = field(default_factory=list)

    @classmethod
    def load(cls, path: str | Path) -> "IdLedger":
        p = Path(path)
        if not p.exists():
            return cls()
        data = json.loads(p.read_text(encoding="utf-8"))
        return cls(data.get("doc_id"), data.get("ids", {}), data.get("versions", []))

    def save(self, path: str | Path) -> None:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(json.dumps({"ledger_format_version": "1.0.0", "doc_id": self.doc_id,
                                          "versions": self.versions, "ids": self.ids}, indent=2, ensure_ascii=False) + "\n",
                              encoding="utf-8")

    def issued(self, rid: str) -> bool:
        return rid in self.ids

    def record_version(self, version: str | None, active_ids: list[str]) -> None:
        if version and version not in self.versions:
            self.versions.append(version)
        for rid in active_ids:
            e = self.ids.setdefault(rid, {"first_version": version, "last_version": version, "status": "active",
                                          "retired_in": None})
            e["last_version"], e["status"], e["retired_in"] = version, "active", None

    def retire(self, rid: str, version: str | None) -> None:
        e = self.ids.setdefault(rid, {"first_version": None, "last_version": None, "status": "active", "retired_in": None})
        e["status"], e["retired_in"] = "retired", version

    def allocate(self, candidate: str, taken: set[str]) -> str:
        """The candidate id if it has never been issued and is not taken in this version, else the next free
        '<base>-<n>' (n >= 2, the extractor's own suffix for repeated sentences)."""
        if not self.issued(candidate) and candidate not in taken:
            return candidate
        base = re.sub(r"-\d+$", "", candidate)
        n = 2
        while self.issued(f"{base}-{n}") or f"{base}-{n}" in taken:
            n += 1
        return f"{base}-{n}"


# --------------------------------------------------------------------------- the diff
@dataclass
class VersionDiff:
    doc_id: str | None
    old_version: str | None
    new_version: str | None
    old_source_doc: str | None
    new_source_doc: str | None
    config: MatchConfig
    changes: list[dict]
    records: list[dict]                    # new version's records with carried-over ids
    id_map: dict[str, str]                 # extractor id in the new version -> assigned id (only where different)
    retired_ids: list[str]

    @property
    def summary(self) -> dict:
        c = {t: 0 for t in (UNCHANGED, MODIFIED, ADDED, REMOVED)}
        for ch in self.changes:
            c[ch["change_type"]] += 1
        c["moved"] = sum(1 for ch in self.changes if ch["moved"])
        c["low_confidence"] = sum(1 for ch in self.changes if ch["low_confidence"])
        return c

    def to_dict(self) -> dict:
        return {"diff_format_version": DIFF_FORMAT_VERSION, "doc_id": self.doc_id,
                "old_version": self.old_version, "new_version": self.new_version,
                "old_source_doc": self.old_source_doc, "new_source_doc": self.new_source_doc,
                "thresholds": self.config.to_dict(), "summary": self.summary, "changes": self.changes,
                "id_map": self.id_map, "retired_ids": self.retired_ids}


def _first(records: list[dict], key: str):
    return next((r.get(key) for r in records if r.get(key)), None)


def _location(it: _Item | None) -> dict | None:
    if it is None:
        return None
    r = it.rec
    return {"page": r.get("page"), "page_end": r.get("page_end", r.get("page")), "section": r.get("section"),
            "section_title": r.get("section_title"), "label": r.get("label"),
            "char_start": r.get("char_start"), "char_end": r.get("char_end"), "position": it.idx}


def _greedy(cands: list[tuple], used_old: set[int], used_new: set[int], pairs: dict, method: str) -> None:
    """cands: (score, tie-breakers..., old_idx, new_idx). Highest score first; one-to-one."""
    for c in sorted(cands, key=lambda c: c[:-2], reverse=True):
        o, n = c[-2], c[-1]
        if o in used_old or n in used_new:
            continue
        used_old.add(o)
        used_new.add(n)
        pairs[n] = (o, method, c[0])


def _lis_members(seq: list[int]) -> set[int]:
    """Indices (into seq) of one longest increasing subsequence - the matches that kept their relative order."""
    import bisect
    tails, tails_idx, prev = [], [], [-1] * len(seq)
    for i, v in enumerate(seq):
        k = bisect.bisect_left(tails, v)
        if k == len(tails):
            tails.append(v)
            tails_idx.append(i)
        else:
            tails[k], tails_idx[k] = v, i
        prev[i] = tails_idx[k - 1] if k else -1
    out, i = set(), tails_idx[-1] if tails_idx else -1
    while i != -1:
        out.add(i)
        i = prev[i]
    return out


def diff_versions(old_reqs: list[dict], new_reqs: list[dict], config: MatchConfig | None = None,
                  ledger: IdLedger | None = None, old_version: str | None = None,
                  new_version: str | None = None) -> VersionDiff:
    """Classify every requirement as unchanged / modified / added / removed and carry ids over.

    `old_reqs` / `new_reqs` are extraction records (schemas/requirement.schema.json), in document order.
    `ledger` is updated in place (pass one loaded from disk to protect ids retired in earlier versions)."""
    cfg = config or MatchConfig()
    sim_fn = cfg.similarity or lexical_similarity
    old_reqs = [r for r in old_reqs if isinstance(r, dict)]
    new_reqs = [r for r in new_reqs if isinstance(r, dict)]
    olds, news = _items(old_reqs), _items(new_reqs)
    old_version = old_version or _first(old_reqs, "version")
    new_version = new_version or _first(new_reqs, "version")
    doc_id = _first(new_reqs, "doc_id") or _first(old_reqs, "doc_id")

    used_old: set[int] = set()
    used_new: set[int] = set()
    pairs: dict[int, tuple[int, str, float]] = {}       # new idx -> (old idx, method, similarity)
    sim_cache: dict[tuple[int, int], float] = {}

    def sim(o: _Item, n: _Item) -> float:
        k = (o.idx, n.idx)
        if k not in sim_cache:
            if o.key == n.key:
                sim_cache[k] = 1.0
            elif o.rec.get("split") and n.rec.get("split") and o.rec.get("source_text") and n.rec.get("source_text"):
                # Two pieces of split requirements share their lead-in ("...alarm sources: <item>"); compare the
                # items themselves, or every item of a list looks like every other.
                sim_cache[k] = float(sim_fn(o.rec["source_text"], n.rec["source_text"]))
            else:
                sim_cache[k] = float(sim_fn(_text(o.rec), _text(n.rec)))
        return sim_cache[k]

    # 1. exact: identical match keys (prefer same section, then the closest position)
    by_key: dict[str, list[_Item]] = {}
    for o in olds:
        by_key.setdefault(o.key, []).append(o)
    cands = [(1.0, o.section == n.section, -abs(o.idx - n.idx), o.idx, n.idx)
             for n in news for o in by_key.get(n.key, [])]
    _greedy(cands, used_old, used_new, pairs, "exact")

    # 2. anchored: same document label, or same section + ordinal
    cands = []
    for n in news:
        if n.idx in used_new:
            continue
        for o in olds:
            if o.idx in used_old:
                continue
            same_label = bool(n.label and o.label and n.label == o.label)
            same_slot = n.section == o.section and n.ordinal == o.ordinal     # "" = no section: document order
            if not (same_label or same_slot):
                continue
            s = sim(o, n)
            if s >= (cfg.low_threshold if same_label else cfg.anchor_threshold):
                cands.append((s, same_label, -abs(o.idx - n.idx), o.idx, n.idx))
    _greedy(cands, used_old, used_new, pairs, "anchored")

    # 3. similarity over everything still unmatched
    cands = []
    for n in news:
        if n.idx in used_new:
            continue
        for o in olds:
            if o.idx in used_old:
                continue
            s = sim(o, n)
            if s >= cfg.low_threshold:
                cands.append((s, o.section == n.section, -abs(o.idx - n.idx), o.idx, n.idx))
    _greedy(cands, used_old, used_new, pairs, "similarity")

    # moved: matched pairs outside the longest run that kept its relative order, or whose section changed
    ordered = sorted(pairs.items())                    # by new position
    in_order = _lis_members([o for _, (o, _, _) in ordered])
    moved = {n for k, (n, (o, _, _)) in enumerate(ordered)
             if k not in in_order or olds[o].section != news[n].section}

    # ids
    ledger = ledger if ledger is not None else IdLedger(doc_id)
    if ledger.doc_id is None:
        ledger.doc_id = doc_id
    ledger.record_version(old_version, [o.rec.get("requirement_id") for o in olds if o.rec.get("requirement_id")])
    assigned: dict[int, str] = {n: olds[o].rec["requirement_id"] for n, (o, _, _) in pairs.items()}
    taken = set(assigned.values())
    for n in news:
        if n.idx not in assigned:
            rid = ledger.allocate(n.rec.get("requirement_id") or "REQ-NEW", taken)
            assigned[n.idx] = rid
            taken.add(rid)

    changes, records, id_map = [], [], {}
    for n in news:
        rec = copy.deepcopy(n.rec)
        rid = assigned[n.idx]
        if rec.get("requirement_id") != rid:
            id_map[rec.get("requirement_id")] = rid
        rec["requirement_id"] = rid
        records.append(rec)
        if n.idx in pairs:
            o_idx, method, s = pairs[n.idx]
            o = olds[o_idx]
            kind = UNCHANGED if method == "exact" else MODIFIED
            low = kind == MODIFIED and s < cfg.match_threshold
        else:
            o, method, s, kind, low = None, None, None, ADDED, False
        changes.append(_change(rid, kind, method, s, low, n.idx in moved, o, n, old_version, new_version))
    retired = []
    for o in olds:
        if o.idx not in used_old:
            rid = o.rec.get("requirement_id")
            retired.append(rid)
            changes.append(_change(rid, REMOVED, None, None, False, False, o, None, old_version, new_version))
    ledger.record_version(new_version, [r["requirement_id"] for r in records])
    for rid in retired:
        if rid and rid not in taken:
            ledger.retire(rid, new_version)
    return VersionDiff(doc_id, old_version, new_version, _first(old_reqs, "source_doc"), _first(new_reqs, "source_doc"),
                       cfg, changes, records, id_map, retired)


def _change(rid, kind, method, s, low, moved, o: _Item | None, n: _Item | None, old_v, new_v) -> dict:
    return {
        "requirement_id": rid,
        "change_type": kind,
        "match_method": method,
        "old_version": old_v,
        "new_version": new_v,
        "old_text": _text(o.rec) if o else None,
        "new_text": _text(n.rec) if n else None,
        "similarity": None if s is None else round(s, 4),
        "low_confidence": low,
        "moved": moved,
        "extracted_id": n.rec.get("requirement_id") if n else None,   # what the extractor alone would have called it
        "old_location": _location(o),
        "new_location": _location(n),
    }


# --------------------------------------------------------------------------- flagging (handoff to traceability)
STALE_REASONS = {MODIFIED: "requirement_modified", REMOVED: "requirement_removed"}


def flag_affected(diff: VersionDiff, findings: list[dict], test_cases: list[dict]) -> dict:
    """Findings and test cases linked to a modified or removed requirement -> needs_review flags.

    Pure function: nothing is deleted and no status (approved or otherwise) is changed; the reviewer decides.
    A finding is linked through requirement_id or related_requirement_id (pair findings belong to both); a test
    case through requirement_id or through a flagged finding_id."""
    changed = {c["requirement_id"]: c for c in diff.changes if c["change_type"] in STALE_REASONS}
    finding_flags, flagged_findings = [], {}
    for f in findings:
        hit = changed.get(f.get("requirement_id")) or changed.get(f.get("related_requirement_id"))
        if not hit:
            continue
        via = "requirement_id" if f.get("requirement_id") in changed else "related_requirement_id"
        flag = {"finding_id": f.get("finding_id"), "requirement_id": hit["requirement_id"], "linked_via": via,
                "needs_review": True, "stale_reason": STALE_REASONS[hit["change_type"]],
                "triggered_by_version": diff.new_version, "low_confidence_match": hit["low_confidence"],
                "status": f.get("status")}
        finding_flags.append(flag)
        flagged_findings[f.get("finding_id")] = hit
    test_flags = []
    for t in test_cases:
        hit = changed.get(t.get("requirement_id"))
        via = "requirement_id"
        if not hit and t.get("finding_id") in flagged_findings:
            hit, via = flagged_findings[t["finding_id"]], "finding_id"
        if not hit:
            continue
        test_flags.append({"test_case_id": t.get("test_case_id"), "requirement_id": hit["requirement_id"],
                           "finding_id": t.get("finding_id"), "linked_via": via, "needs_review": True,
                           "stale_reason": STALE_REASONS[hit["change_type"]], "triggered_by_version": diff.new_version,
                           "low_confidence_match": hit["low_confidence"], "status": t.get("status"),
                           "approved": t.get("status") == "approved"})
    per_req = []
    for rid, c in changed.items():
        tf = [t for t in test_flags if t["requirement_id"] == rid]
        per_req.append({"requirement_id": rid, "change_type": c["change_type"], "low_confidence": c["low_confidence"],
                        "old_text": c["old_text"], "new_text": c["new_text"],
                        "finding_ids": [f["finding_id"] for f in finding_flags if f["requirement_id"] == rid],
                        "test_case_ids": [t["test_case_id"] for t in tf],
                        "approved_test_case_ids": [t["test_case_id"] for t in tf if t["approved"]]})
    return {
        "handoff_format_version": HANDOFF_FORMAT_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "doc_id": diff.doc_id, "old_version": diff.old_version, "new_version": diff.new_version,
        "summary": {"changed_requirements": len(changed), "flagged_findings": len(finding_flags),
                    "flagged_test_cases": len(test_flags),
                    "flagged_approved_test_cases": sum(1 for t in test_flags if t["approved"])},
        "id_map": diff.id_map, "retired_ids": diff.retired_ids,
        "requirements": per_req,
        "findings": finding_flags,
        "test_cases": test_flags,
    }


def annotate(items: list[dict], flags: list[dict], id_key: str) -> list[dict]:
    """Copies of findings / test cases with needs_review, stale_reason and stale_since_version added (for in-memory
    or UI use; these fields are NOT in the v1.0.0 finding/test-case schemas, see schema_change_proposal_versioning.md).
    `status` is never touched."""
    by_id = {f[id_key]: f for f in flags}
    out = []
    for it in items:
        it = dict(it)
        f = by_id.get(it.get(id_key))
        if f:
            it.update(needs_review=True, stale_reason=f["stale_reason"], stale_since_version=f["triggered_by_version"])
        out.append(it)
    return out
