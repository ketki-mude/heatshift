"""Policy benchmark (Phase 4): the grid, the sensitivity runs and the carbon-price sweep.

`python -m heatshift.experiments.benchmark` (or `make benchmark`) runs every scenario in
config/benchmark.toml and writes, under results/ (committed, D54):

- summary.parquet: one row per run and policy, with every metric of engine.metrics, the
  scenario's settings, the labels (`simulated`, `gpu_profile_is_synthetic`,
  `cap_results_provisional`, `batch_labels_are_synthetic`) and each metric's change against the
  baseline policy of the same run (`*_vs_baseline_pct`);
- hourly.parquet: one row per run, policy and hour, for the grid and the carbon sweep;
- meta.json: the window, sites, sensitivity labels and data sources the results rest on.

It then writes the report (figures, RESULTS.md, the README results block) from those files, see
heatshift.experiments.report. Results are simulations, never measurements.
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

from heatshift import config
from heatshift.engine import scenario as scenario_mod
from heatshift.engine.policies import POLICIES
from heatshift.engine.scenario import Scenario
from heatshift.paths import REPO_ROOT, db_path

log = logging.getLogger(__name__)

RESULTS_DIR = REPO_ROOT / "results"
GROUPS = ("grid", "sensitivity", "carbon_sweep")
SCENARIO_KEYS = {
    "max_dew_point_c",
    "air_path",
    "host_idle_share",
    "water_stress_score",
    "carbon_price_usd_per_t",
    "facility",
    "labelling",
    "load_basis",
    "load",
}
CHANGE_METRICS = (
    "facility_kwh",
    "it_kwh",
    "cooling_kwh",
    "water_l",
    "bill_usd",
    "weighted_cost_usd",
    "carbon_low_kg",
    "carbon_high_kg",
    "peak_facility_kw",
)


@dataclass(frozen=True)
class Run:
    group: str  # one of GROUPS
    name: str  # "grid", a sensitivity key, or "carbon_<price>"
    label: str
    scenario: Scenario
    keep_hourly: bool

    @property
    def run_id(self) -> str:
        sc = self.scenario
        return (
            f"{self.group}:{self.name}:{sc.site_id}:{sc.load_basis}{sc.load:g}:"
            f"b{sc.batch_share:g}:{sc.profile_id}"
        )


def build_runs(cfg: dict | None = None) -> list[Run]:
    """Every run of the benchmark, in a fixed order, from config/benchmark.toml."""
    cfg = cfg if cfg is not None else config.load("benchmark")
    g, d = cfg["grid"], cfg["default"]
    runs: list[Run] = []
    for site in g["sites"]:
        for profile in g["profiles"]:
            for load in g["peak_loads"]:
                for share in g["batch_shares"]:
                    sc = Scenario(site, load, share, profile_id=profile, policies=POLICIES)
                    runs.append(Run("grid", "grid", "Standard grid", sc, keep_hourly=True))

    def default(site: str) -> Scenario:
        return Scenario(
            site, d["peak_load"], d["batch_share"], profile_id=d["profile"], policies=POLICIES
        )

    for name, s in cfg["sensitivity"].items():
        unknown = set(s) - SCENARIO_KEYS - {"label", "decision", "sites"}
        if unknown:
            raise ValueError(f"config/benchmark.toml [sensitivity.{name}]: unknown keys {unknown}")
        overrides = {k: v for k, v in s.items() if k in SCENARIO_KEYS}
        for site in s.get("sites", g["sites"]):
            sc = replace(default(site), **overrides)
            runs.append(Run("sensitivity", name, s["label"], sc, keep_hourly=False))
    for price in cfg["carbon_sweep"]["prices"]:
        for site in g["sites"]:
            sc = replace(default(site), carbon_price_usd_per_t=float(price))
            label = f"Carbon price ${price:g}/t"
            runs.append(Run("carbon_sweep", f"carbon_{price:g}", label, sc, keep_hourly=True))
    ids = [r.run_id for r in runs]
    if len(ids) != len(set(ids)):
        raise ValueError("config/benchmark.toml produces duplicate runs")
    return runs


def power_exponent(profile_id: str) -> float:
    """The placeholder's throughput exponent from its id (placeholder_p0.4 -> 0.4), else NaN."""
    m = re.fullmatch(r"placeholder_p(\d+(?:\.\d+)?)", profile_id or "")
    return float(m.group(1)) if m else float("nan")


def planner_ok(status: str) -> bool:
    """True if every LP behind a plan solved (stacked plans compose two: "composed(a, b)")."""
    parts = re.findall(r"[a-z_]+", status.removeprefix("composed"))
    return bool(parts) and all(x in ("optimal", "optimal_inaccurate") for x in parts)


def add_changes(summary: pd.DataFrame) -> pd.DataFrame:
    """Add `<metric>_vs_baseline_pct`: change against the baseline policy of the same run."""
    base = summary[summary["policy"] == "baseline"].set_index("run_id")
    out = summary.copy()
    for m in CHANGE_METRICS:
        b = out["run_id"].map(base[m])
        out[f"{m}_vs_baseline_pct"] = np.where(b != 0, 100.0 * (out[m] - b) / b, np.nan)
    return out


def run_all(
    runs: Iterable[Run], progress: Callable[[str], None] | None = None
) -> tuple[pd.DataFrame, pd.DataFrame]:
    runs = list(runs)
    summaries, hourlies = [], []
    t0 = time.perf_counter()
    for i, r in enumerate(runs, 1):
        res = scenario_mod.run(r.scenario)
        tags = {
            "run_id": r.run_id,
            "run_group": r.group,
            "run_name": r.name,
            "run_label": r.label,
            "profile_id": r.scenario.profile_id,
            "power_exponent": power_exponent(r.scenario.profile_id or ""),
        }
        summaries.append(res.summary.assign(**tags))
        if r.keep_hourly:
            h = res.hourly.assign(**{k: tags[k] for k in ("run_id", "run_group", "run_name")})
            hourlies.append(h.assign(site_id=r.scenario.site_id))
        if progress:
            progress(f"[{i}/{len(runs)}] {r.run_id} ({time.perf_counter() - t0:.0f} s)")
    summary = add_changes(pd.concat(summaries, ignore_index=True))
    hourly = pd.concat(hourlies, ignore_index=True)
    return summary, hourly


def meta(cfg: dict, summary: pd.DataFrame) -> dict:
    """What the results rest on, for the report, the API and the dashboard."""
    window = config.load_window()
    with duckdb.connect(str(db_path()), read_only=True) as con:
        sites = con.execute(
            "SELECT site_id, name, climate, timezone, water_price_usd_per_m3, water_stress_score,"
            " water_stress_label FROM sites ORDER BY site_id"
        ).df()
        sources = con.execute(
            "SELECT dataset, source, title, url, licence, citation, is_synthetic FROM sources"
            " ORDER BY dataset"
        ).df()
        profiles = con.execute(
            "SELECT DISTINCT profile_id, source, is_synthetic, is_default FROM gpu_profile"
            " ORDER BY profile_id"
        ).df()
    # Request URLs never reach results: keep only the URL's scheme, host and path.
    sources["url"] = sources["url"].map(lambda u: u.split("?")[0] if isinstance(u, str) else u)
    return {
        "simulated": True,
        "analysis_week": {
            "start": str(window.analysis_start),
            "days": window.analysis_days,
            "lookahead_hours": window.lookahead_hours,
        },
        "policies": list(POLICIES),
        "default": cfg["default"],
        "grid": cfg["grid"],
        "sensitivity": {
            k: {"label": v["label"], "decision": v["decision"]}
            for k, v in cfg["sensitivity"].items()
        },
        "carbon_sweep_prices": cfg["carbon_sweep"]["prices"],
        "cap_results_provisional": bool(summary["cap_results_provisional"].any()),
        "gpu_profiles": profiles.to_dict(orient="records"),
        "sites": sites.to_dict(orient="records"),
        "sources": sources.to_dict(orient="records"),
    }


def write(summary: pd.DataFrame, hourly: pd.DataFrame, info: dict, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    summary.to_parquet(out / "summary.parquet", index=False, compression="zstd")
    hourly.to_parquet(out / "hourly.parquet", index=False, compression="zstd")
    (out / "meta.json").write_text(json.dumps(info, indent=2, default=str) + "\n")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--out", type=Path, default=RESULTS_DIR)
    p.add_argument("--report-only", action="store_true", help="rebuild the report from results/")
    p.add_argument("--no-report", action="store_true")
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    if not args.report_only:
        cfg = config.load("benchmark")
        runs = build_runs(cfg)
        log.info("Running %d scenarios x %d policies (simulated)", len(runs), len(POLICIES))
        summary, hourly = run_all(runs, progress=log.info)
        bad = summary[~summary["planner_status"].map(planner_ok)]
        if len(bad):
            raise RuntimeError(f"planner not optimal in {len(bad)} rows: {bad['run_id'].unique()}")
        write(summary, hourly, meta(cfg, summary), args.out)
        log.info("Wrote %s (%d summary rows, %d hourly rows)", args.out, len(summary), len(hourly))
    if not args.no_report:
        from heatshift.experiments import report

        report.build(args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
