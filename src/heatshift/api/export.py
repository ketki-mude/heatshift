"""Static export of the API, so the dashboard can run without a backend (D66).

Writes every response the dashboard reads to `ui/public/data/` as a JSON file. Each file is the
API's own response body, requested in-process from `create_app` (httpx's ASGI transport, no
server or network) and saved byte for byte:
nothing is recomputed here, so the static site shows the same numbers and the same labels
(SIMULATED, PROVISIONAL, synthetic batch labels) as the API.

Run: `make ui-data`. `make benchmark`, `make forecast` and `make report` run it too.
`--check` exits non-zero if the files on disk differ from a fresh export of results/.

The file names mirror `ui/src/lib/api.ts` (`staticPath`); keep the two in step.
"""

from __future__ import annotations

import argparse
import asyncio
import filecmp
import json
import logging
import re
import shutil
import sys
import tempfile
from pathlib import Path

import httpx

from heatshift import paths
from heatshift.api.app import create_app

log = logging.getLogger(__name__)

DATA_REL = Path("ui/public/data")
DATA_DIR = paths.REPO_ROOT / DATA_REL
# The hourly series the dashboard draws: the baseline against HeatShift (joint).
HOURLY_POLICIES = ("baseline", "joint")


def num(x: float) -> str:
    """A number as JavaScript's String() writes it: 1.0 -> "1", 0.55 -> "0.55"."""
    x = float(x)
    return str(int(x)) if x.is_integer() else repr(x)


def safe(name: str) -> str:
    """A run id as a file name: anything but letters, digits, '.', '_' and '-' becomes '_'."""
    return re.sub(r"[^A-Za-z0-9._-]", "_", name)


def requests(meta: dict, sweep_run_ids: list[str]) -> dict[str, tuple[str, dict]]:
    """File path (relative to the data folder) -> (API path, query parameters)."""
    out: dict[str, tuple[str, dict]] = {
        "meta.json": ("/api/meta", {}),
        "carbon-sweep.json": ("/api/carbon-sweep", {}),
        "sensitivity.json": ("/api/sensitivity", {}),
    }
    if meta["forecast_available"]:
        out["forecast.json"] = ("/api/forecast", {})
    grid = meta["grid"]
    for site in grid["sites"]:
        if safe(site) != site:
            raise ValueError(f"site id {site!r} is not a safe file name")
        for load in grid["peak_loads"]:
            for share in grid["batch_shares"]:
                params = {
                    "run_group": "grid",
                    "site_id": site,
                    "load": load,
                    "batch_share": share,
                }
                out[f"grid/{site}_{num(load)}_{num(share)}.json"] = ("/api/summary", params)
    for run_id in sweep_run_ids:
        params = {"run_id": run_id, "policy": list(HOURLY_POLICIES)}
        out[f"hourly/{safe(run_id)}.json"] = ("/api/hourly", params)
    return out


async def _fetch_all(results_dir: Path) -> dict[str, bytes]:
    """File path (relative to the data folder) -> the API's response body."""
    app = create_app(results_dir, ui_dir=results_dir / "no-ui")
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://heatshift") as client:

        async def get(path: str, params: dict) -> bytes:
            r = await client.get(path, params=params)
            if r.status_code != 200:
                raise RuntimeError(f"{path} {params} returned {r.status_code}: {r.text[:200]}")
            json.loads(r.content)  # fail here, not in the browser, if a body is not JSON
            return r.content

        meta = json.loads(await get("/api/meta", {}))
        sweep = json.loads(await get("/api/carbon-sweep", {}))["rows"]
        run_ids = list(dict.fromkeys(r["run_id"] for r in sweep))
        if len({safe(r) for r in run_ids}) != len(run_ids):
            raise ValueError("two carbon-sweep run ids map to the same file name")
        return {
            rel: await get(path, params) for rel, (path, params) in requests(meta, run_ids).items()
        }


def export(results_dir: Path, out_dir: Path) -> list[Path]:
    """Write the static files to `out_dir` (replacing it) and return them."""
    for name in ("httpx", "httpcore"):  # never log request URLs (CLAUDE.md)
        logging.getLogger(name).setLevel(logging.WARNING)
    bodies = asyncio.run(_fetch_all(results_dir))
    if out_dir.exists():
        strays = [p for p in out_dir.rglob("*") if p.is_file() and p.suffix != ".json"]
        if strays:
            raise RuntimeError(f"{out_dir} holds files this export did not write: {strays[:3]}")
        shutil.rmtree(out_dir)
    written = []
    for rel, body in bodies.items():
        f = out_dir / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(body)
        written.append(f)
    return written


def differences(a: Path, b: Path) -> list[str]:
    """Relative paths that are missing from one folder or differ in content."""
    files_a = {p.relative_to(a).as_posix() for p in a.rglob("*") if p.is_file()}
    files_b = (
        {p.relative_to(b).as_posix() for p in b.rglob("*") if p.is_file()} if b.exists() else set()
    )
    diff = sorted(files_a ^ files_b)
    for rel in sorted(files_a & files_b):
        if not filecmp.cmp(a / rel, b / rel, shallow=False):
            diff.append(rel)
    return diff


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--results", type=Path, default=paths.results_dir())
    p.add_argument("--out", type=Path, default=DATA_DIR)
    p.add_argument("--check", action="store_true", help="compare with --out; write nothing")
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    if args.check:
        with tempfile.TemporaryDirectory() as tmp:
            export(args.results, Path(tmp) / "data")
            diff = differences(Path(tmp) / "data", args.out)
        if diff:
            print(
                f"{args.out} is out of date with {args.results} ({len(diff)} files differ, e.g."
                f" {', '.join(diff[:3])}). Run `make ui-data` and commit the result.",
                file=sys.stderr,
            )
            return 1
        log.info("%s matches %s", args.out, args.results)
        return 0

    files = export(args.results, args.out)
    size = sum(f.stat().st_size for f in files)
    log.info("Wrote %d files (%.1f MB) to %s", len(files), size / 1e6, args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
