#!/usr/bin/env python3
"""Week 12: the whole product, frontend and backend together, driven in a real browser and timed.

  python scripts/run_e2e_browser.py --client mock          # no API key; plumbing and UI evidence
  python scripts/run_e2e_browser.py --client anthropic     # live model; key + workspace ID from detection/.env

What it does
  1. starts the detection API (uvicorn, a fresh SQLite store) and Ahmed Kanaan's Next.js UI (npm run dev)
  2. opens the UI in a browser (installed Chrome, else Edge, else Playwright's Chromium) and, as a reviewer would:
       upload Ali's door-controller PDF -> requirements -> accept a finding -> approve a test -> reload and check
       the decisions persisted -> export the traceability matrix -> upload the revised spec as a revision ->
       open Live Runs -> ask the assistant (corner dock) two questions
  3. times every step as the reviewer experiences it, and collects the backend's own stage timings for each
     analysis (run_history: extraction, candidate pairs, detection, test generation, store, browser render)
  4. writes results/evidence_week12_e2e/<client>/e2e_report.json and a screenshot per step

Needs: pip install playwright   (and, only if neither Chrome nor Edge is installed: python -m playwright install chromium)
       frontend packages installed once: cd frontend && npm install
The API key is read from detection/.env and never printed.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

DETECTION = Path(__file__).resolve().parents[1]
REPO = DETECTION.parent
FRONTEND = REPO / "frontend"
sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_week11_comparison import load_key  # noqa: E402

DOC_V1 = REPO / "extraction" / "samples" / "door_controller_spec_v1.pdf"
DOC_V2 = DETECTION / "samples" / "door_controller_spec_v2.txt"
IS_WINDOWS = platform.system() == "Windows"


# --------------------------------------------------------------------------- servers
def wait_for(url: str, timeout: float, proc: subprocess.Popen | None = None) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if proc is not None and proc.poll() is not None:
            raise RuntimeError(f"server exited early (code {proc.returncode}) while waiting for {url}")
        try:
            with urllib.request.urlopen(url, timeout=3) as r:
                if r.status < 500:
                    return
        except Exception:
            time.sleep(0.5)
    raise TimeoutError(f"{url} did not come up within {timeout:.0f} s")


def start(cmd: list[str], cwd: Path, env: dict, log: Path) -> subprocess.Popen:
    fh = open(log, "w", encoding="utf-8")
    kwargs = dict(cwd=str(cwd), env=env, stdout=fh, stderr=subprocess.STDOUT)
    if IS_WINDOWS:
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True
    return subprocess.Popen(cmd, **kwargs)


def stop(proc: subprocess.Popen | None) -> None:
    if proc is None or proc.poll() is not None:
        return
    if IS_WINDOWS:   # npm starts child processes; take the whole tree down
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True)
    else:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()


def get_json(url: str):
    with urllib.request.urlopen(url, timeout=10) as r:
        return json.loads(r.read().decode("utf-8"))


# --------------------------------------------------------------------------- the browser walk
class Walk:
    def __init__(self, page, shots: Path):
        self.page, self.shots, self.steps = page, shots, []

    def step(self, name: str, module: str, fn, shot: str | None = None):
        t0 = time.perf_counter()
        ok, detail = True, None
        try:
            detail = fn()
        except Exception as exc:   # record the failure and keep walking, so one problem shows the rest
            ok, detail = False, f"{type(exc).__name__}: {str(exc).splitlines()[0][:300]}"
        seconds = round(time.perf_counter() - t0, 3)
        if shot:
            try:
                self.page.screenshot(path=str(self.shots / shot), full_page=True)
            except Exception:
                shot = None
        self.steps.append({"n": len(self.steps) + 1, "step": name, "module": module, "seconds": seconds,
                           "ok": ok, "detail": detail, "screenshot": shot})
        print(f"  {'PASS' if ok else 'FAIL'}  {seconds:7.2f} s  {name}" + ("" if ok else f"  -> {detail}"))
        return ok


def run_walk(page, base: str, analysis_timeout_ms: int, shots: Path) -> list[dict]:
    from playwright.sync_api import expect
    w = Walk(page, shots)
    tab = lambda name: page.get_by_role("button", name=name, exact=True).click()
    status = page.get_by_role("status").filter(has_text="requirement")

    def open_app():
        page.goto(base)
        # before any analysis the header reads "Detection API connected"; afterwards "Live API · ..."
        connected = page.get_by_text(re.compile(r"Live API|Detection API connected")).first
        expect(connected).to_be_visible(timeout=180000)   # the dev server compiles the page on first load
        return connected.inner_text()

    def upload(path: Path, revision: bool):
        def go():
            tab("Upload Document")
            if revision:
                page.get_by_label("Upload as a revision of the current document").check()
            page.locator('input[type="file"]').set_input_files(str(path))
            want = "Revision applied" if revision else "Analysed"
            expect(page.get_by_role("status").filter(has_text=want)).to_be_visible(timeout=analysis_timeout_ms)
            return page.get_by_role("status").filter(has_text=want).first.inner_text()[:240]
        return go

    def requirements():
        tab("Requirements")
        expect(page.get_by_text("View extracted source").first).to_be_visible(timeout=15000)
        return f"{page.get_by_text('View extracted source').count()} requirements listed"

    def accept_finding():
        tab("Findings & Review")
        card = page.locator("[data-finding-id]").first
        expect(card).to_be_visible(timeout=15000)
        fid = card.get_attribute("data-finding-id")
        card.get_by_role("button", name="Accept", exact=True).click()
        expect(card.get_by_text("Decision saved: Accepted", exact=True)).to_be_visible(timeout=15000)
        return fid

    def approve_test():
        card = page.locator("[data-test-id]").first
        expect(card).to_be_visible(timeout=15000)
        tid = card.get_attribute("data-test-id")
        card.get_by_role("button", name="Approve test", exact=True).click()
        expect(card.get_by_text("Test review: approved", exact=True)).to_be_visible(timeout=15000)
        return tid

    def reload_persists():
        page.reload()
        expect(page.get_by_text("Live API").first).to_be_visible(timeout=30000)
        tab("Findings & Review")
        expect(page.get_by_text("Decision saved: Accepted", exact=True).first).to_be_visible(timeout=15000)
        expect(page.get_by_text("Test review: approved", exact=True).first).to_be_visible(timeout=15000)
        return "accepted finding and approved test still shown after reload"

    def export():
        tab("Traceability")
        expect(page.get_by_test_id("traceability-row").first).to_be_visible(timeout=15000)
        with page.expect_download() as info:
            page.get_by_role("button", name="Export JSON", exact=True).click()
        report = json.loads(Path(info.value.path()).read_text(encoding="utf-8"))
        info.value.save_as(str(shots.parent / "traceability_export.json"))
        return (f"{len(report['requirements'])} requirements, {len(report['findings'])} findings, "
                f"{len(report['test_cases'])} tests exported ({report['provenance']['validation_mode']})")

    def live_runs():
        tab("Live Runs")
        expect(page.get_by_text("Run #2").first).to_be_visible(timeout=15000)
        expect(page.get_by_text("End to end").first).to_be_visible(timeout=15000)
        return f"{page.get_by_text('Run #').count()} runs listed with stage bars"

    def ask(question: str):
        def go():
            # Week 12: the assistant is the "Ask SpecFlow" dock in the bottom-right corner, on every tab.
            dock = page.get_by_test_id("assistant-dock")
            if not dock.is_visible():
                page.get_by_role("button", name="Ask SpecFlow", exact=True).click()
            dock.get_by_role("tab", name="Chat", exact=True).click()
            before = dock.get_by_test_id("assistant-exchange").count()
            dock.get_by_role("button", name=question, exact=True).click()
            latest = dock.get_by_test_id("assistant-exchange").nth(before)
            expect(latest.get_by_text(re.compile(r"^Answered (offline|by the model)$"))).to_be_visible(timeout=120000)
            return latest.inner_text()[:400]
        return go

    w.step("Open the reviewer UI and connect to the API", "D + C", open_app, "01_open.png")
    w.step("Upload the door-controller PDF (full analysis)", "A, B, C, D", upload(DOC_V1, False), "02_upload_pdf.png")
    w.step("Requirements tab lists the extracted requirements", "A + D", requirements, "03_requirements.png")
    w.step("Accept a finding", "C + D", accept_finding, "04_accept_finding.png")
    w.step("Approve a generated test case", "C + D", approve_test, "05_approve_test.png")
    w.step("Reload: decisions persisted in the backend", "C + D", reload_persists, "06_after_reload.png")
    w.step("Export the traceability matrix", "D", export, "07_traceability.png")
    w.step("Upload the revised spec as a revision", "A, B, C, D", upload(DOC_V2, True), "08_revision.png")
    w.step("Live Runs shows both analyses, stage by stage", "all", live_runs, "09_live_runs.png")
    w.step("Assistant: how long did the last run take?", "C", ask("How long did the last run take?"), "10_assistant_run.png")
    w.step("Assistant: how do I upload a revised version?", "C", ask("How do I upload a revised version?"), "11_assistant_guide.png")
    return w.steps


# --------------------------------------------------------------------------- main
def launch_browser(p, headed: bool):
    for channel in ("chrome", "msedge", None):
        try:
            kw = {"headless": not headed}
            if channel:
                kw["channel"] = channel
            return p.chromium.launch(**kw), channel or "chromium (playwright)"
        except Exception:
            continue
    raise RuntimeError("no browser: install Chrome or Edge, or run  python -m playwright install chromium")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--client", choices=["mock", "anthropic"], required=True)
    ap.add_argument("--api-port", type=int, default=8000)
    ap.add_argument("--ui-port", type=int, default=3000)
    ap.add_argument("--headed", action="store_true", help="show the browser window")
    ap.add_argument("--assistant-model", action="store_true",
                    help="also switch the assistant's model mode on (needs requirements-assistant.txt)")
    ap.add_argument("--out", help="output folder (default results/evidence_week12_e2e/<client>)")
    args = ap.parse_args()

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("playwright is not installed:  pip install playwright")
        return 1
    npm = shutil.which("npm.cmd" if IS_WINDOWS else "npm") or shutil.which("npm")
    if not npm:
        print("npm not found; install Node.js")
        return 1
    if not (FRONTEND / "node_modules").exists():
        print("frontend packages missing:  cd frontend && npm install")
        return 1
    if args.client == "anthropic":
        load_key()
        if not os.environ.get("ANTHROPIC_API_KEY"):
            print("ANTHROPIC_API_KEY not found (environment or detection/.env)")
            return 1

    out = Path(args.out) if args.out else DETECTION / "results" / "evidence_week12_e2e" / args.client
    shots = out / "screenshots"
    shots.mkdir(parents=True, exist_ok=True)
    state = Path(tempfile.mkdtemp(prefix="specflow_e2e_"))   # local disk: SQLite fails on shared mounts
    api_url, ui_url = f"http://127.0.0.1:{args.api_port}", f"http://localhost:{args.ui_port}"

    env = dict(os.environ)
    env.update(SPECFLOW_CLIENT=args.client, SPECFLOW_DB=str(state / "e2e.db"),
               SPECFLOW_OUTPUT_DIR=str(state / "exports"), SPECFLOW_CALL_LOG=str(out / "call_log.jsonl"),
               PYTHONPATH=os.pathsep.join([str(REPO / "extraction"), env.get("PYTHONPATH", "")]),
               NEXT_PUBLIC_SPECFLOW_API_URL=api_url, NEXT_TELEMETRY_DISABLED="1")
    if args.assistant_model:
        env["SPECFLOW_ASSISTANT"] = "on"
    else:
        env.pop("SPECFLOW_ASSISTANT", None)

    api = ui = None
    steps: list[dict] = []
    errors: list[str] = []
    runs: list[dict] = []
    assistant: dict = {}
    browser_name = None
    t_all = time.perf_counter()
    try:
        print(f"starting API ({args.client}) and UI ...")
        api = start([sys.executable, "-m", "uvicorn", "specflow_detect.api:app", "--app-dir", str(DETECTION),
                     "--host", "127.0.0.1", "--port", str(args.api_port)], DETECTION, env, out / "api.log")
        wait_for(f"{api_url}/api/health", 60, api)
        ui = start([npm, "run", "dev", "--", "--port", str(args.ui_port)], FRONTEND, env, out / "ui.log")
        wait_for(ui_url, 180, ui)
        print("walking the product in the browser:")
        with sync_playwright() as p:
            browser, browser_name = launch_browser(p, args.headed)
            page = browser.new_page(viewport={"width": 1440, "height": 1000}, accept_downloads=True)
            page.on("pageerror", lambda e: errors.append(str(e)[:300]))
            steps = run_walk(page, ui_url, 600_000 if args.client == "anthropic" else 120_000, shots)
            time.sleep(1.0)   # let the UI's last timing report land
            browser.close()
        runs = get_json(f"{api_url}/api/runs?limit=10")["history"]
        assistant = get_json(f"{api_url}/api/assistant")
    finally:
        stop(ui)
        stop(api)

    analyses = sorted(runs, key=lambda r: r["history_id"])
    report = {
        "generated_by": "detection/scripts/run_e2e_browser.py",
        "client": args.client,
        "is_mock": all(r.get("is_mock") for r in analyses) if analyses else args.client == "mock",
        "model": next((r.get("model") for r in analyses if r.get("model")), None),
        "browser": browser_name,
        "documents": {"v1": DOC_V1.name, "v2_revision": DOC_V2.name},
        "assistant_mode": assistant.get("mode"),
        "steps": steps,
        "steps_passed": sum(s["ok"] for s in steps),
        "steps_total": len(steps),
        "walk_total_s": round(sum(s["seconds"] for s in steps), 2),
        "wall_clock_s": round(time.perf_counter() - t_all, 1),
        "browser_errors": errors,
        "analyses": analyses,
        "note": ("Mock run: the offline keyword detector stands in for the model. Timings show the system working "
                 "end to end; model latency is not represented." if args.client == "mock" else
                 "Live run with the model named above."),
    }
    (out / "e2e_report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"\n{report['steps_passed']}/{report['steps_total']} steps passed in {report['walk_total_s']} s "
          f"({report['browser']}, {'mock' if report['is_mock'] else 'live'})")
    for r in analyses:
        stages = ", ".join(f"{s['key']} {s['seconds']}" for s in r["stages"] if s["seconds"] is not None)
        print(f"  run #{r['history_id']} {r['label']}: backend {r['backend_s']} s, "
              f"end to end {r.get('end_to_end_s')} s  [{stages}]")
    if errors:
        print(f"browser errors: {len(errors)} (see e2e_report.json)")
    print(f"wrote {out / 'e2e_report.json'} and {len(list(shots.glob('*.png')))} screenshots")
    return 0 if report["steps_passed"] == report["steps_total"] and not errors else 2


if __name__ == "__main__":
    raise SystemExit(main())
