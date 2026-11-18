#!/usr/bin/env python3
"""Start the detection API for Ahmed Kanaan's UI:  python scripts/serve_api.py [--port 8000] [--client mock]

Reads detection/.env first (ANTHROPIC_API_KEY etc.; see .env.example), so nothing has to be exported by hand: with
a key the API uses the model, without one it runs in offline mock mode. To start the API and the UI together, run
`python3 start_specflow.py` from the repository root instead."""
import _bootstrap  # noqa: F401  (must come first)

import argparse
import os
import sys

import uvicorn

from specflow_detect.envfile import describe_mode, load_env_file

EXTRACTION = _bootstrap.ROOT.parent / "extraction"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--client", choices=["mock", "anthropic"], help="overrides SPECFLOW_CLIENT")
    ap.add_argument("--reload", action="store_true")
    args = ap.parse_args()
    loaded = load_env_file()
    if args.client:
        os.environ["SPECFLOW_CLIENT"] = args.client
    # Ali's extraction package: installed by requirements.txt (-e ../extraction); fall back to the folder.
    try:
        import specflow_extract  # noqa: F401
    except ImportError:
        sys.path.insert(0, str(EXTRACTION))
        os.environ["PYTHONPATH"] = os.pathsep.join(p for p in (str(EXTRACTION), os.environ.get("PYTHONPATH")) if p)
    print(f"SpecFlow API on http://{args.host}:{args.port} · {describe_mode()}"
          + (f" · from detection/.env: {', '.join(loaded)}" if loaded else ""), flush=True)
    uvicorn.run("specflow_detect.api:app", host=args.host, port=args.port, reload=args.reload,
                app_dir=str(_bootstrap.ROOT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
