#!/usr/bin/env python3
"""Week 11: freeze the detection module's contract surface for final integration.

  python scripts/freeze.py --check            # exit 1 if any frozen file changed (CI / before a demo)
  python scripts/freeze.py --write            # record the current hashes (only when the group agrees)

Frozen: every prompt in prompts/ and every schema in schemas/ (including the tool definitions the model is
forced to call and the mirrored upstream contracts). A frozen file is never edited: a change is a new file
(detect_v3.md, schema version 1.1.0) and a new --write, so Ahmed's integration can rely on the old one.

Hashes are SHA-256 of the file with CRLF normalised to LF, so a Windows checkout gives the same value.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from specflow_detect import constants as C  # noqa: E402

MANIFEST = ROOT / "FREEZE.json"
PATTERNS = ("prompts/*.md", "schemas/*.json", "schemas/tools/*.json", "schemas/upstream/*.json")


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def current() -> dict:
    return {p.relative_to(ROOT).as_posix(): digest(p) for pat in PATTERNS for p in sorted(ROOT.glob(pat))}


def check(manifest: dict) -> list[str]:
    now, frozen = current(), manifest["files"]
    problems = [f"changed: {f}" for f in frozen if f in now and now[f] != frozen[f]]
    problems += [f"missing: {f}" for f in frozen if f not in now]
    problems += [f"not frozen: {f}" for f in now if f not in frozen]
    if manifest.get("default_detect_prompt") != C.DEFAULT_DETECT_PROMPT:
        problems.append(f"default prompt is {C.DEFAULT_DETECT_PROMPT}, manifest says {manifest.get('default_detect_prompt')}")
    if sorted(manifest.get("archived_prompts", [])) != sorted(C.ARCHIVED_DETECT_PROMPTS):
        problems.append(f"archived prompts are {list(C.ARCHIVED_DETECT_PROMPTS)}, manifest says {manifest.get('archived_prompts', [])}")
    if C.DEFAULT_DETECT_PROMPT in C.ARCHIVED_DETECT_PROMPTS:
        problems.append(f"the default prompt {C.DEFAULT_DETECT_PROMPT} is marked archived")
    for name in C.ARCHIVED_DETECT_PROMPTS:
        if f"prompts/{name}" not in manifest["files"]:
            problems.append(f"archived prompt {name} is not frozen: archived prompts are kept, never deleted")
    return problems


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--check", action="store_true")
    g.add_argument("--write", action="store_true")
    ap.add_argument("--note", default="", help="with --write: why the freeze was (re)recorded")
    args = ap.parse_args()

    if args.write:
        manifest = {
            "frozen_on": date.today().isoformat(),
            "schema_version": C.SCHEMA_VERSION,
            "default_detect_prompt": C.DEFAULT_DETECT_PROMPT,
            "archived_prompts": list(C.ARCHIVED_DETECT_PROMPTS),
            "note": args.note,
            "rule": "A frozen file is never edited. Changes are a new file plus a new --write agreed by the group.",
            "files": current(),
        }
        MANIFEST.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        print(f"wrote {MANIFEST.name}: {len(manifest['files'])} files, default prompt {C.DEFAULT_DETECT_PROMPT}")
        return 0

    problems = check(json.loads(MANIFEST.read_text(encoding="utf-8")))
    for p in problems:
        print(p)
    print("frozen files unchanged" if not problems else f"{len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
