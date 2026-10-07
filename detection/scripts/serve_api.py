#!/usr/bin/env python3
"""Start the detection API for Ahmed Kanaan's UI:  python scripts/serve_api.py [--port 8000] [--client mock]"""
import _bootstrap  # noqa: F401  (must come first)

import argparse
import os

import uvicorn


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--client", choices=["mock", "anthropic"], help="overrides SPECFLOW_CLIENT")
    ap.add_argument("--reload", action="store_true")
    args = ap.parse_args()
    if args.client:
        os.environ["SPECFLOW_CLIENT"] = args.client
    uvicorn.run("specflow_detect.api:app", host=args.host, port=args.port, reload=args.reload,
                app_dir=str(_bootstrap.ROOT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
