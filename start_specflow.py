#!/usr/bin/env python3
"""Start SpecFlow with one command: the detection API and the reviewer UI, then open the browser.

    python3 start_specflow.py            (Windows: python start_specflow.py)

Put your Anthropic key in detection/.env first (copy detection/.env.example) to use the model; without a key it runs
in offline mock mode. Everything else is automatic:
- first run: creates detection/.venv and installs the Python packages, and runs `npm install` in frontend/;
- later runs: installs only what is missing (for example after a pull adds a package);
- reads detection/.env (the key is never printed), starts both servers, waits until both answer, opens the browser;
- Ctrl-C stops both.

Options: --mock (never call the model), --no-browser, --api-port 8000, --ui-port 3000.
Needs Python 3.10+ and Node.js 20+.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import platform
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

REPO = Path(__file__).resolve().parent
DETECTION = REPO / "detection"
FRONTEND = REPO / "frontend"
VENV = DETECTION / ".venv"
IS_WINDOWS = platform.system() == "Windows"
PY_MODULES = ("fastapi", "uvicorn", "anthropic", "jsonschema", "pypdf", "docx", "specflow_extract")


def say(msg: str) -> None:
    print(f"==> {msg}", flush=True)


def die(msg: str) -> None:
    print(f"\nSpecFlow could not start: {msg}", file=sys.stderr, flush=True)
    raise SystemExit(1)


# ------------------------------------------------------------------ Python environment
def venv_python(venv: Path = VENV) -> Path:
    return venv / ("Scripts/python.exe" if IS_WINDOWS else "bin/python")


def running_in(venv: Path = VENV) -> bool:
    try:
        return Path(sys.prefix).resolve() == venv.resolve()
    except OSError:
        return False


def python_310() -> str | None:
    if sys.version_info >= (3, 10):
        return sys.executable
    for name in ("python3.13", "python3.12", "python3.11", "python3.10"):
        found = shutil.which(name)
        if found:
            return found
    return None


def ensure_venv() -> None:
    """Re-run this script inside detection/.venv, creating it on the first run."""
    if running_in(VENV) or os.environ.get("SPECFLOW_NO_VENV"):
        return
    py = venv_python()
    if not py.exists():
        base = python_310()
        if not base:
            die("Python 3.10 or newer is needed. Install it from https://www.python.org/downloads/ and run this again.")
        say("First run: creating the Python environment in detection/.venv")
        subprocess.run([base, "-m", "venv", str(VENV)], check=True)
    argv = [str(py), str(Path(__file__).resolve()), *sys.argv[1:]]
    if not IS_WINDOWS:
        os.execv(argv[0], argv)      # become the venv's Python, so Ctrl-C goes straight to it
    child = subprocess.Popen(argv)
    while True:
        try:
            raise SystemExit(child.wait())
        except KeyboardInterrupt:    # the child gets Ctrl-C too and shuts the servers down; wait for it
            continue


def missing_python_modules() -> list[str]:
    importlib.invalidate_caches()
    missing = [m for m in PY_MODULES if importlib.util.find_spec(m) is None]
    if importlib.util.find_spec("multipart") is None and importlib.util.find_spec("python_multipart") is None:
        missing.append("python-multipart")
    return missing


def ensure_python_packages() -> None:
    missing = missing_python_modules()
    if not missing:
        return
    say(f"Installing Python packages ({', '.join(missing)} missing; first run takes a minute)")
    subprocess.run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "-r",
                    "requirements.txt"], cwd=DETECTION, check=True)
    # Check in a new interpreter: an editable install (Ali's extraction package) is only visible to new processes,
    # and the API runs in one.
    probe = ("import importlib.util as u, json; m = %r; "
             "print(json.dumps([x for x in m if u.find_spec(x) is None]))" % (PY_MODULES,))
    still = json.loads(subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True,
                                      check=True).stdout or "[]")
    if still:
        die(f"still missing after install: {', '.join(still)}")


# ------------------------------------------------------------------ frontend packages
def npm() -> str:
    found = shutil.which("npm.cmd" if IS_WINDOWS else "npm") or shutil.which("npm")
    if not found:
        die("Node.js (npm) was not found. Install Node.js 20 or newer from https://nodejs.org and run this again.")
    return found


def missing_node_packages(frontend: Path = FRONTEND) -> list[str]:
    """Packages in package.json with no folder in node_modules (a fresh clone, or a pull that added one)."""
    manifest = json.loads((frontend / "package.json").read_text(encoding="utf-8"))
    wanted = {**manifest.get("dependencies", {}), **manifest.get("devDependencies", {})}
    return sorted(name for name in wanted if not (frontend / "node_modules" / name / "package.json").is_file())


def ensure_node_packages(npm_path: str) -> None:
    missing = missing_node_packages()
    if not missing:
        return
    shown = ", ".join(missing[:4]) + (f" and {len(missing) - 4} more" if len(missing) > 4 else "")
    say(f"Installing frontend packages with npm install ({shown} missing)")
    subprocess.run([npm_path, "install", "--no-audit", "--no-fund"], cwd=FRONTEND, check=True)


# ------------------------------------------------------------------ servers
def port_in_use(port: int, host: str = "127.0.0.1") -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex((host, port)) == 0


def launch(name: str, cmd: list[str], cwd: Path, env: dict) -> subprocess.Popen:
    kwargs: dict = dict(cwd=str(cwd), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                        encoding="utf-8", errors="replace", bufsize=1)
    if IS_WINDOWS:
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True
    proc = subprocess.Popen(cmd, **kwargs)

    def relay() -> None:
        for line in proc.stdout:  # type: ignore[union-attr]
            print(f"[{name}] {line.rstrip()}", flush=True)
    threading.Thread(target=relay, daemon=True).start()
    return proc


def stop(proc: subprocess.Popen | None) -> None:
    if proc is None or proc.poll() is not None:
        return
    try:
        if IS_WINDOWS:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True)
        else:
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
        proc.wait(timeout=10)
    except Exception:
        try:
            if not IS_WINDOWS:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            else:
                proc.kill()
        except Exception:
            pass


def wait_until_up(url: str, proc: subprocess.Popen, timeout_s: float, what: str) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        if proc.poll() is not None:
            die(f"the {what} stopped while starting (see the [{what}] lines above).")
        try:
            with urllib.request.urlopen(url, timeout=5) as r:
                if r.status < 500:
                    return
        except Exception:
            pass
        time.sleep(1)
    die(f"the {what} did not answer at {url} within {int(timeout_s)} s.")


def _interrupt(signum, frame) -> None:
    raise KeyboardInterrupt


def main() -> int:
    ap = argparse.ArgumentParser(description="Start the SpecFlow API and reviewer UI with one command.")
    ap.add_argument("--mock", action="store_true", help="offline mock mode: never call the model")
    ap.add_argument("--no-browser", action="store_true", help="do not open the browser")
    ap.add_argument("--api-port", type=int, default=8000)
    ap.add_argument("--ui-port", type=int, default=3000)
    args = ap.parse_args()

    # Ctrl-C, closing the terminal window or `kill` all shut both servers down (never leave them running).
    signal.signal(signal.SIGINT, signal.default_int_handler)
    for name in ("SIGTERM", "SIGHUP"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), _interrupt)
    ensure_venv()                    # from here on we run inside detection/.venv
    ensure_python_packages()
    npm_path = npm()
    ensure_node_packages(npm_path)

    sys.path.insert(0, str(DETECTION))
    from specflow_detect.envfile import describe_mode, load_env_file
    load_env_file()                  # detection/.env; values are never printed
    if args.mock:
        os.environ["SPECFLOW_CLIENT"] = "mock"
    mode = describe_mode()

    for port, what in ((args.api_port, "API"), (args.ui_port, "UI")):
        if port_in_use(port):
            die(f"port {port} ({what}) is already in use. Is SpecFlow already running in another window? "
                f"Stop it, or pick another port with --{what.lower()}-port.")

    env = dict(os.environ)
    env["SPECFLOW_CORS_ORIGINS"] = f"http://localhost:{args.ui_port},http://127.0.0.1:{args.ui_port}"
    env["NEXT_PUBLIC_SPECFLOW_API_URL"] = f"http://localhost:{args.api_port}"
    api = ui = None
    try:
        say(f"Starting the API on port {args.api_port}")
        api = launch("api", [sys.executable, "scripts/serve_api.py", "--port", str(args.api_port)], DETECTION, env)
        wait_until_up(f"http://127.0.0.1:{args.api_port}/api/health", api, 90, "api")
        say(f"Starting the reviewer UI on port {args.ui_port} (the first page load compiles; give it a moment)")
        ui = launch("ui", [npm_path, "run", "dev", "--", "--port", str(args.ui_port)], FRONTEND, env)
        url = f"http://localhost:{args.ui_port}"
        wait_until_up(url, ui, 240, "ui")
        print(f"\n  SpecFlow is running: {url}\n  Mode: {mode}\n  Press Ctrl-C to stop.\n", flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        while api.poll() is None and ui.poll() is None:
            time.sleep(1)
        die("one of the servers stopped (see the lines above).")
    except KeyboardInterrupt:
        print("\nStopping SpecFlow…", flush=True)
    finally:
        stop(ui)
        stop(api)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
