"""Loads detection/.env into the environment for the API and the one-command launcher (Week 12).

Anyone can run SpecFlow with their own key by putting it in detection/.env (see .env.example); nothing has to be
exported by hand. Rules:
- only ANTHROPIC_* and SPECFLOW_* names are read, so a .env cannot change unrelated settings such as PATH;
- a variable already set in the environment wins over the file;
- the .env.example placeholder ("sk-ant-...") is ignored, so copying the example unchanged means offline mode;
- values are never printed or returned: callers get the variable names only.
"""
from __future__ import annotations

import os
from pathlib import Path

DEFAULT_ENV_FILE = Path(__file__).resolve().parent.parent / ".env"
ALLOWED_PREFIXES = ("ANTHROPIC_", "SPECFLOW_")


def _parse(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export "):].lstrip()
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if value[:1] in ("'", '"') and value[-1:] == value[:1] and len(value) >= 2:
            value = value[1:-1]                      # quoted: keep everything inside, including " #"
        else:
            value = value.split(" #", 1)[0].strip()  # unquoted: drop a trailing comment
        if key:
            out[key] = value
    return out


def _is_placeholder(value: str) -> bool:
    return not value or value.endswith("...") or value.endswith("…")


def load_env_file(path: Path | str | None = None) -> list[str]:
    """Sets allowed variables from the file that are not already set. Returns the names it set (never values)."""
    env_path = Path(path) if path else DEFAULT_ENV_FILE
    if not env_path.is_file():
        return []
    loaded = []
    for key, value in _parse(env_path.read_text(encoding="utf-8-sig")).items():
        if not key.startswith(ALLOWED_PREFIXES) or _is_placeholder(value) or os.environ.get(key):
            continue
        os.environ[key] = value
        loaded.append(key)
    return loaded


def describe_mode(env: dict | None = None) -> str:
    """One line for the console: which client the API will use, without revealing the key."""
    env = os.environ if env is None else env
    client = env.get("SPECFLOW_CLIENT") or ("anthropic" if env.get("ANTHROPIC_API_KEY") else "mock")
    if client == "anthropic":
        from .constants import DEFAULT_MODEL
        return f"live model ({env.get('SPECFLOW_MODEL') or DEFAULT_MODEL}); API key loaded, not shown"
    if env.get("ANTHROPIC_API_KEY"):
        return "offline mock (chosen with --mock or SPECFLOW_CLIENT=mock; the model is not called)"
    return ("offline mock (no ANTHROPIC_API_KEY found: copy detection/.env.example to detection/.env and add "
            "your key to use the model)")
