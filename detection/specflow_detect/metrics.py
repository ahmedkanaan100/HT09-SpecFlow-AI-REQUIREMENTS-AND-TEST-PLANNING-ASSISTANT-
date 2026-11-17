"""Week 10 measurement: the numbers the milestone asks for, computed from a run JSON and a gold set.

evaluation.py answers "which findings were right?" and stays the single matching rule. This module adds the
statistics around it, all computed from files a run already writes, so no extra model call is needed:

  bootstrap_prf        precision / recall / F1 with a percentile 95% interval, resampling requirements and
                       candidate pairs (the units a reviewer actually looks at), pooled across sets
  agreement            Cohen's kappa between the model's findings and the human labels, per issue type, on the
                       requirement x issue-type grid (pairs x pair-type grid for the pair types)
  unsupported_claims   what the model proposed that the validator had to stop, before the reviewer saw it
  latency_distribution per-call latency percentiles, by mode, from the call log (mock calls excluded)
  audit_batches        proof the batch log is complete: every checked requirement and pair sits in exactly one
                       successful call, and every call carries the fields needed to trace a number back to it
  weighted_kappa       quadratic-weighted kappa for two raters on a 1-5 scale (the rubric scoring pass)

Pure Python, deterministic (fixed seed), no numpy.
"""
from __future__ import annotations

import math
import random
from collections import Counter, defaultdict

from . import constants as C
from .evaluation import evaluate
from .validator import R_ID_NOT_IN_BATCH, R_PAIR_NOT_IN_CANDIDATES, UNGROUNDED_REASONS, pair_label

UNSUPPORTED_REASONS = frozenset(UNGROUNDED_REASONS | {R_PAIR_NOT_IN_CANDIDATES, R_ID_NOT_IN_BATCH})
CALL_FIELDS = ("run_id", "batch_id", "attempt", "mode", "model", "prompt_version", "system_sha256", "units",
               "latency_s", "input_tokens", "output_tokens")


# ---------------------------------------------------------------------------------------------- units
def units(gold: dict) -> list[tuple]:
    """Every unit a run is asked about: one per requirement, one per candidate pair."""
    out = [("single", r["requirement_id"]) for r in gold["requirements"]]
    out += [("pair", pair_label(p["id_a"], p["id_b"])) for p in gold.get("candidate_pairs", [])]
    return out


def unit_counts(run: dict, gold: dict, tag: str = "") -> dict:
    """{(tag, kind, unit): Counter(TP/FP/FN)} for every unit, including units with nothing to count."""
    rows, _ = evaluate(run, gold)
    counts = {(tag, *u): Counter() for u in units(gold)}
    for r in rows:
        if r["related_requirement_id"]:
            key = (tag, "pair", pair_label(r["requirement_id"], r["related_requirement_id"]))
        else:
            key = (tag, "single", r["requirement_id"])
        counts.setdefault(key, Counter())[r["outcome"]] += 1
    return counts


def _prf(tp: int, fp: int, fn: int) -> tuple:
    p = tp / (tp + fp) if tp + fp else None
    r = tp / (tp + fn) if tp + fn else None
    f = 2 * p * r / (p + r) if p and r else (0.0 if p is not None and r is not None else None)
    return p, r, f


def _pct(sorted_vals: list[float], q: float) -> float | None:
    """Percentile with linear interpolation between closest ranks (the 'type 7' definition)."""
    if not sorted_vals:
        return None
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    h = (len(sorted_vals) - 1) * q
    lo = math.floor(h)
    return sorted_vals[lo] + (h - lo) * (sorted_vals[min(lo + 1, len(sorted_vals) - 1)] - sorted_vals[lo])


def bootstrap_prf(counts: dict, n_boot: int = 2000, seed: int = 20261115, alpha: float = 0.05) -> dict:
    """Point estimate and percentile interval for precision, recall and F1, resampling units with replacement."""
    keys = list(counts)
    tot = Counter()
    for c in counts.values():
        tot.update(c)
    p, r, f = _prf(tot["TP"], tot["FP"], tot["FN"])
    rng = random.Random(seed)
    samples = {"precision": [], "recall": [], "f1": []}
    for _ in range(n_boot):
        s = Counter()
        for _k in keys:
            s.update(counts[keys[rng.randrange(len(keys))]])
        bp, br, bf = _prf(s["TP"], s["FP"], s["FN"])
        for name, v in (("precision", bp), ("recall", br), ("f1", bf)):
            if v is not None:
                samples[name].append(v)
    rnd = lambda x: None if x is None else round(x, 4)
    out = {"units": len(keys), "tp": tot["TP"], "fp": tot["FP"], "fn": tot["FN"], "n_boot": n_boot, "seed": seed}
    for name, point in (("precision", p), ("recall", r), ("f1", f)):
        vals = sorted(samples[name])
        out[name] = rnd(point)
        out[f"{name}_ci95"] = [rnd(_pct(vals, alpha / 2)), rnd(_pct(vals, 1 - alpha / 2))] if vals else [None, None]
    return out


# ---------------------------------------------------------------------------------------------- agreement
def cohen_kappa(a: list, b: list) -> float | None:
    """Unweighted Cohen's kappa. None when chance agreement is 1 (both raters constant and equal)."""
    n = len(a)
    if n == 0 or n != len(b):
        return None
    po = sum(x == y for x, y in zip(a, b)) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum(ca[k] * cb[k] for k in set(ca) | set(cb)) / (n * n)
    return None if pe == 1 else round((po - pe) / (1 - pe), 4)


def label_grid(run: dict, gold: dict, tag: str = "") -> dict:
    """{issue_type: [(cell, human 0/1, model 0/1), ...]} over requirements x single types and
    candidate pairs x pair types. A cell is 1 when that unit carries that type."""
    human, model = set(), set()
    for r in gold["requirements"]:
        for lab in r["labels"]:
            rel = lab.get("related_requirement_id")
            human.add((pair_label(r["requirement_id"], rel), lab["issue_type"]) if rel else (r["requirement_id"], lab["issue_type"]))
    for f in run["findings"]:
        rel = f.get("related_requirement_id")
        model.add((pair_label(f["requirement_id"], rel), f["issue_type"]) if rel else (f["requirement_id"], f["issue_type"]))
    grid = defaultdict(list)
    for kind, unit in units(gold):
        for it in (C.PAIR_ISSUE_TYPES if kind == "pair" else C.SINGLE_ISSUE_TYPES):
            grid[it].append(((tag, unit), int((unit, it) in human), int((unit, it) in model)))
    return grid


def agreement(grids: list[dict]) -> dict:
    """Kappa per issue type and overall, pooled over the grids given (one per evaluation set)."""
    pooled = defaultdict(list)
    for g in grids:
        for it, cells in g.items():
            pooled[it].extend(cells)
    out = {}
    all_h, all_m = [], []
    for it in C.ISSUE_TYPES:
        cells = pooled.get(it, [])
        h = [c[1] for c in cells]
        m = [c[2] for c in cells]
        all_h += h
        all_m += m
        out[it] = {"cells": len(cells), "human_positive": sum(h), "model_positive": sum(m),
                   "both_positive": sum(1 for x, y in zip(h, m) if x and y),
                   "observed_agreement": round(sum(x == y for x, y in zip(h, m)) / len(h), 4) if h else None,
                   "kappa": cohen_kappa(h, m)}
    out["overall"] = {"cells": len(all_h), "human_positive": sum(all_h), "model_positive": sum(all_m),
                      "both_positive": sum(1 for x, y in zip(all_h, all_m) if x and y),
                      "observed_agreement": round(sum(x == y for x, y in zip(all_h, all_m)) / len(all_h), 4) if all_h else None,
                      "kappa": cohen_kappa(all_h, all_m)}
    return out


def weighted_kappa(a: list[int], b: list[int], categories=(1, 2, 3, 4, 5)) -> float | None:
    """Quadratic-weighted Cohen's kappa for two raters on an ordinal scale."""
    n = len(a)
    if n == 0 or n != len(b):
        return None
    k = len(categories)
    idx = {c: i for i, c in enumerate(categories)}
    w = [[((i - j) ** 2) / ((k - 1) ** 2) for j in range(k)] for i in range(k)]
    obs = [[0.0] * k for _ in range(k)]
    for x, y in zip(a, b):
        obs[idx[x]][idx[y]] += 1 / n
    ra = [sum(obs[i]) for i in range(k)]
    rb = [sum(obs[i][j] for i in range(k)) for j in range(k)]
    num = sum(w[i][j] * obs[i][j] for i in range(k) for j in range(k))
    den = sum(w[i][j] * ra[i] * rb[j] for i in range(k) for j in range(k))
    return None if den == 0 else round(1 - num / den, 4)


# ---------------------------------------------------------------------------------------------- claims
def unsupported_claims(run: dict) -> dict:
    """What the model proposed that had no support in the input, stopped by the validator.
    rate_proposed is the model's own rate; what reaches the reviewer is 0 by construction."""
    stats = run.get("stats", {})
    raw = stats.get("raw_findings", 0)
    by = Counter()
    for rej in run.get("rejected", []):
        by[rej["reason"]] += rej.get("count", 1) or 1
    unsupported = sum(v for k, v in by.items() if k in UNSUPPORTED_REASONS)
    return {"raw_findings": raw, "accepted": stats.get("accepted_findings", 0),
            "unsupported": unsupported, "rate_proposed": round(unsupported / raw, 4) if raw else None,
            "rate_reaching_reviewer": 0.0, "other_rejections": {k: v for k, v in by.items() if k not in UNSUPPORTED_REASONS}}


# ---------------------------------------------------------------------------------------------- latency + log
def is_live(call: dict) -> bool:
    return not str(call.get("model", "")).startswith("mock")


def latency_distribution(calls: list[dict]) -> dict:
    """Per-call latency percentiles, overall and by mode, live calls only; plus seconds per unit."""
    live = [c for c in calls if is_live(c) and c.get("latency_s") is not None and not c.get("error")]

    def dist(cs):
        lat = sorted(c["latency_s"] for c in cs)
        per_unit = sorted(c["latency_s"] / max(1, len(c.get("units") or [])) for c in cs)
        return {"calls": len(lat), "mean": round(sum(lat) / len(lat), 3) if lat else None,
                **{f"p{int(q * 100)}": (round(_pct(lat, q), 3) if lat else None) for q in (0.5, 0.9, 0.95, 0.99)},
                "max": round(lat[-1], 3) if lat else None,
                "per_unit_p50": round(_pct(per_unit, 0.5), 3) if per_unit else None,
                "per_unit_p95": round(_pct(per_unit, 0.95), 3) if per_unit else None}

    out = {"all": dist(live)}
    for mode in sorted({c.get("mode") for c in live}):
        out[mode] = dist([c for c in live if c.get("mode") == mode])
    out["excluded_mock_calls"] = sum(1 for c in calls if not is_live(c))
    return out


def audit_batches(run: dict) -> dict:
    """Every checked requirement / pair must appear in exactly one successful call of this run, and every call
    must carry the fields that tie a reported number back to the batch that produced it."""
    calls = [c for c in run.get("calls", []) if c.get("mode") in (C.MODE_SINGLE, C.MODE_PAIR)]
    ok_units = Counter(u for c in calls if not c.get("error") for u in c.get("units") or [])
    checked = [c["check_key"] for c in run.get("checks", []) if c.get("status") == C.CHECK_CHECKED]
    missing_fields = sorted({f for c in calls for f in CALL_FIELDS if f not in c})
    return {
        "run_id": run.get("run_id"),
        "calls": len(calls),
        "retries": sum(1 for c in calls if c.get("attempt", 1) > 1),
        "units_checked": len(checked),
        "units_in_no_successful_call": sorted(u for u in checked if ok_units[u] == 0),
        "units_in_several_successful_calls": sorted(u for u in checked if ok_units[u] > 1),
        "calls_missing_fields": missing_fields,
        "complete": not missing_fields and all(ok_units[u] == 1 for u in checked),
    }
