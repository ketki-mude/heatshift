"""Serve the API: `uv run python -m heatshift.api [--host 0.0.0.0] [--port 8000] [--reload]`.

Containers set HOST and PORT (Render and Cloud Run set PORT).
"""

from __future__ import annotations

import argparse
import os

import uvicorn


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="python -m heatshift.api", description=__doc__)
    ap.add_argument("--host", default=os.environ.get("HOST", "127.0.0.1"))
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8000")))
    ap.add_argument("--reload", action="store_true", help="restart on code changes (development)")
    args = ap.parse_args(argv)
    uvicorn.run(
        "heatshift.api.app:create_app",
        factory=True,
        host=args.host,
        port=args.port,
        reload=args.reload,
        proxy_headers=True,
    )


if __name__ == "__main__":
    main()
