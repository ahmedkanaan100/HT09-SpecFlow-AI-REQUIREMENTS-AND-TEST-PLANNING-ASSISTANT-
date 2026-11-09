"""Loading and validating the JSON schemas in detection/schemas/."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

SCHEMA_DIR = Path(__file__).resolve().parent.parent / "schemas"


@lru_cache(maxsize=None)
def load_schema(relpath: str) -> dict:
    return json.loads((SCHEMA_DIR / relpath).read_text(encoding="utf-8"))


@lru_cache(maxsize=None)
def _validator(relpath: str) -> Draft202012Validator:
    return Draft202012Validator(load_schema(relpath))


def _errors(relpath: str, obj: Any) -> list[str]:
    errs = sorted(_validator(relpath).iter_errors(obj), key=lambda e: [str(p) for p in e.absolute_path])
    return [f"{'/'.join(str(p) for p in e.absolute_path) or '<root>'}: {e.message}" for e in errs]


def errors_for_finding(obj: Any) -> list[str]:
    """Return a list of human-readable schema violations (empty list = valid)."""
    return _errors("finding.schema.json", obj)


def errors_for_case(obj: Any) -> list[str]:
    return _errors("test_case.schema.json", obj)


def tool_definition(name: str) -> dict:
    """Tool definition in the exact shape the Anthropic Messages API expects."""
    return load_schema(f"tools/{name}.tool.json")


def errors_for_requirement(obj: Any) -> list[str]:
    return _errors("upstream/requirement.schema.json", obj)


def errors_for_pair(obj: Any) -> list[str]:
    return _errors("upstream/candidate_pair.schema.json", obj)
