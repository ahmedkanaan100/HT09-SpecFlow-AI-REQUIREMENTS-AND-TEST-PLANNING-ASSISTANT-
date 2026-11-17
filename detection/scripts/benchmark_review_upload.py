#!/usr/bin/env python3
"""Measure localhost HTTP upload-to-results with the offline mock, using isolated SQLite stores."""
import _bootstrap  # noqa: F401
import argparse
import json
import os
import socket
import statistics
import tempfile
import threading
import time
from pathlib import Path

import httpx
import uvicorn


def main() -> None:
    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("documents", nargs="*", type=Path, default=[
        root / "detection/samples/week8_review_v1.txt",
        root / "extraction/samples/door_controller_spec_v1.pdf",
        root / "extraction/samples/door_controller_spec_v1.docx",
    ])
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.runs < 1:
        parser.error("--runs must be at least one")

    results = []
    with tempfile.TemporaryDirectory(prefix="specflow-benchmark-") as tmp:
        state = Path(tmp)
        os.environ.update(SPECFLOW_CLIENT="mock", SPECFLOW_DB=str(state / "startup.db"),
                          SPECFLOW_OUTPUT_DIR=str(state / "exports"), SPECFLOW_CALL_LOG=str(state / "calls.jsonl"))
        from specflow_detect.api import app

        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
            thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
            thread.start()
            try:
                for _ in range(200):
                    if server.started:
                        break
                    time.sleep(0.025)
                if not server.started:
                    raise RuntimeError("Local benchmark API failed to start")
                with httpx.Client(base_url=f"http://127.0.0.1:{listener.getsockname()[1]}",
                                  timeout=60, trust_env=False) as client:
                    for doc_index, path in enumerate(args.documents):
                        raw = path.read_bytes()
                        elapsed = []
                        counts = set()
                        for i in range(args.runs + 1):
                            os.environ["SPECFLOW_DB"] = str(state / f"{doc_index}-{i}.db")
                            started = time.perf_counter()
                            response = client.post("/api/analyze", files={"file": (path.name, raw)})
                            response.raise_for_status()
                            data = response.json()
                            ms = 1000 * (time.perf_counter() - started)
                            ws = data["workspace"]
                            if not data["summary"]["detection"]["is_mock"]:
                                raise RuntimeError("Benchmark requires the offline mock")
                            if any(c["status"] == "error" for c in ws["checks"]) or any(
                                c["status"] in ("partial", "error") for c in ws["testgen_checks"]
                            ):
                                raise RuntimeError(f"Incomplete analysis for {path.name}")
                            if i:  # first request for each input warms the process
                                elapsed.append(ms)
                                counts.add(tuple(len(ws[k]) for k in ("requirements", "findings", "test_cases")))
                        if len(counts) != 1:
                            raise RuntimeError(f"Unexpected result-count variation for {path.name}")
                        requirements, findings, tests = counts.pop()
                        result = {
                            "document": path.name, "bytes": len(raw), "requirements": requirements,
                            "findings": findings, "tests": tests, "samples_ms": [round(v, 2) for v in elapsed],
                            "min_ms": round(min(elapsed), 2), "median_ms": round(statistics.median(elapsed), 2),
                            "max_ms": round(max(elapsed), 2),
                        }
                        results.append(result)
                        print(f"{path.name}: {requirements} requirements, {findings} findings, {tests} tests", flush=True)
                        print(f"  {args.runs} runs: median {result['median_ms']:.2f} ms "
                              f"(min {result['min_ms']:.2f}, max {result['max_ms']:.2f})", flush=True)
            finally:
                server.should_exit = True
                thread.join(timeout=5)
    if args.out:
        args.out.write_text(json.dumps({
            "mode": "offline_mock", "runs_per_document": args.runs,
            "measurement": "localhost multipart HTTP request through parsed JSON response; one unmeasured warmup per format; fresh SQLite store each run; excludes browser rendering and live-model latency",
            "documents": results,
        }, indent=2) + "\n")


if __name__ == "__main__":
    main()
