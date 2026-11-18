"""One-command start (Week 12): detection/.env is read automatically and safely, and the launcher installs only
what is missing. Nothing here starts a server or touches the network."""
import importlib.util
import json
import socket
from pathlib import Path

import pytest

from specflow_detect.envfile import describe_mode, load_env_file

REPO = Path(__file__).resolve().parents[2]


@pytest.fixture
def clean_env(monkeypatch):
    # setenv first so monkeypatch records the original state and undoes whatever load_env_file sets
    for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_WORKSPACE_ID", "SPECFLOW_MODEL", "SPECFLOW_CLIENT", "PATH_HIJACK"):
        monkeypatch.setenv(k, "placeholder")
        monkeypatch.delenv(k)
    return monkeypatch


def write(tmp_path, text):
    p = tmp_path / ".env"
    p.write_text(text, encoding="utf-8")
    return p


def test_env_file_sets_allowed_names_and_never_returns_values(clean_env, tmp_path):
    import os
    p = write(tmp_path, "﻿# comment\nexport ANTHROPIC_API_KEY=sk-ant-real-123  # my key\n"
                        "SPECFLOW_MODEL='claude-x #1'\nPATH_HIJACK=/evil\nPATH=/evil\nnot a line\n")
    loaded = load_env_file(p)
    assert sorted(loaded) == ["ANTHROPIC_API_KEY", "SPECFLOW_MODEL"]
    assert os.environ["ANTHROPIC_API_KEY"] == "sk-ant-real-123"     # trailing comment dropped
    assert os.environ["SPECFLOW_MODEL"] == "claude-x #1"            # quoted value kept whole
    assert "PATH_HIJACK" not in os.environ and os.environ["PATH"] != "/evil"
    assert "sk-ant-real-123" not in " ".join(loaded) and "sk-ant" not in describe_mode()


def test_shell_wins_and_the_example_placeholder_is_ignored(clean_env, tmp_path):
    import os
    clean_env.setenv("SPECFLOW_MODEL", "from-shell")
    p = write(tmp_path, "ANTHROPIC_API_KEY=sk-ant-...\nSPECFLOW_MODEL=from-file\n")
    assert load_env_file(p) == []
    assert "ANTHROPIC_API_KEY" not in os.environ and os.environ["SPECFLOW_MODEL"] == "from-shell"
    assert load_env_file(tmp_path / "missing.env") == []


def test_the_shipped_example_means_offline_mode(clean_env):
    example = REPO / "detection" / ".env.example"
    if not example.exists():
        pytest.skip(".env.example not present")
    import os
    load_env_file(example)
    assert "ANTHROPIC_API_KEY" not in os.environ
    assert describe_mode().startswith("offline mock (no ANTHROPIC_API_KEY found")


def test_mode_line(clean_env):
    assert describe_mode({"ANTHROPIC_API_KEY": "x"}).startswith("live model (")
    assert "not shown" in describe_mode({"ANTHROPIC_API_KEY": "x"})
    assert describe_mode({"ANTHROPIC_API_KEY": "x", "SPECFLOW_CLIENT": "mock"}).startswith("offline mock (chosen")
    assert describe_mode({}).startswith("offline mock (no ANTHROPIC_API_KEY")


def launcher():
    path = REPO / "start_specflow.py"
    if not path.exists():
        pytest.skip("start_specflow.py not present")
    spec = importlib.util.spec_from_file_location("start_specflow", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_launcher_finds_missing_frontend_packages(tmp_path):
    mod = launcher()
    (tmp_path / "package.json").write_text(json.dumps(
        {"dependencies": {"next": "16", "pdfjs-dist": "6"}, "devDependencies": {"@playwright/test": "1"}}))
    assert mod.missing_node_packages(tmp_path) == ["@playwright/test", "next", "pdfjs-dist"]
    for name in ("next", "@playwright/test"):
        d = tmp_path / "node_modules" / name
        d.mkdir(parents=True)
        (d / "package.json").write_text("{}")
    assert mod.missing_node_packages(tmp_path) == ["pdfjs-dist"]   # e.g. after a pull that added PDF.js


def test_launcher_port_check_and_paths(tmp_path):
    mod = launcher()
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen(1)
        assert mod.port_in_use(s.getsockname()[1]) is True
    assert mod.venv_python(tmp_path).name in ("python", "python.exe")
    assert mod.running_in(tmp_path / "nowhere") is False
