"""The committed results the API serves (D54, D57), loaded once into memory.

Read-only: the API never runs a simulation, so it needs neither the data pipeline nor any API
key. Every number it returns comes from results/*.parquet, written by `make benchmark` and
`make forecast`.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

ID_COLUMNS = [
    "run_id",
    "run_group",
    "run_name",
    "run_label",
    "site_id",
    "policy",
    "load_basis",
    "load",
    "batch_share",
    "profile_id",
    "power_exponent",
    "carbon_price_usd_per_t",
    "labelling",
    "facility",
    "air_path",
    "max_dew_point_c",
    "host_idle_w_per_gpu",
    "water_stress_score",
]
FLAG_COLUMNS = [
    "simulated",
    "cap_results_provisional",
    "gpu_profile_is_synthetic",
    "gpu_profile_source",
    "batch_labels_are_synthetic",
    "planner_status",
]
METRIC_COLUMNS = [
    "it_kwh",
    "cooling_kwh",
    "facility_kwh",
    "water_l",
    "bill_usd",
    "weighted_cost_usd",
    "carbon_low_kg",
    "carbon_high_kg",
    "peak_facility_kw",
    "avg_pue",
    "interactive_miss_pct",
    "batch_late_pct",
    "utilisation_pct",
    "full_power_utilisation_pct",
    "mean_busy_cap_w",
    "busy_share_at_max_cap_pct",
    "output_tokens",
    "total_tokens",
    "facility_kwh_per_m_output",
]
FORECAST_COLUMNS = [
    "mode",
    "forecast_traffic",
    "forecast_weather",
    "forecast_carbon",
    "window_hours",
    "peak_margin",
]
HOURLY_COLUMNS = [
    "policy",
    "hour",
    "in_week",
    "temp_c",
    "rh_pct",
    "cooling_mode",
    "pue",
    "price_usd_per_kwh",
    "carbon_high_kg_per_kwh",
    "it_kwh",
    "cooling_kwh",
    "facility_kwh",
    "water_l",
    "mean_busy_cap_w",
    "interactive_gpu_s",
    "batch_gpu_s",
]


def _summary_columns(df: pd.DataFrame, extra: list[str] | None = None) -> list[str]:
    change = [c for c in df.columns if c.endswith("_vs_baseline_pct")]
    wanted = ID_COLUMNS + (extra or []) + METRIC_COLUMNS + change + FLAG_COLUMNS
    return [c for c in wanted if c in df.columns]


def records(df: pd.DataFrame) -> list[dict]:
    """JSON-safe rows: NaN becomes null, numpy types become Python types."""
    return json.loads(df.to_json(orient="records", double_precision=10, date_format="iso"))


def _hour_index(hourly: pd.DataFrame) -> pd.DataFrame:
    """`hour` in the results is the site-local timestamp; serve it as `ts_local` (text) and
    `hour` as the index from the start of the analysis week (0, 1, ...)."""
    h = hourly.sort_values(["run_id", "policy", "hour"], kind="stable").copy()
    h["ts_local"] = h["hour"].dt.strftime("%Y-%m-%dT%H:%M")
    h["hour"] = h.groupby(["run_id", "policy"]).cumcount()
    return h


@dataclass(frozen=True)
class ResultsStore:
    meta: dict
    summary: pd.DataFrame
    hourly: pd.DataFrame
    forecast_summary: pd.DataFrame | None
    forecast_accuracy: pd.DataFrame | None
    forecast_hourly: pd.DataFrame | None

    @classmethod
    def load(cls, results_dir: Path) -> ResultsStore:
        def opt(name: str) -> pd.DataFrame | None:
            path = results_dir / name
            return pd.read_parquet(path) if path.exists() else None

        missing = [
            n
            for n in ("meta.json", "summary.parquet", "hourly.parquet")
            if not (results_dir / n).exists()
        ]
        if missing:
            raise FileNotFoundError(
                f"{results_dir} lacks {', '.join(missing)}: run `make benchmark` or check out"
                " the committed results/"
            )
        summary = pd.read_parquet(results_dir / "summary.parquet")
        hourly = _hour_index(pd.read_parquet(results_dir / "hourly.parquet"))
        fs = opt("forecast_summary.parquet")
        return cls(
            meta=json.loads((results_dir / "meta.json").read_text()),
            summary=summary[_summary_columns(summary)],
            hourly=hourly[[*HOURLY_COLUMNS, "ts_local", "run_id"]],
            forecast_summary=None if fs is None else fs[_summary_columns(fs, FORECAST_COLUMNS)],
            forecast_accuracy=opt("forecast_accuracy.parquet"),
            forecast_hourly=opt("forecast_hourly.parquet"),
        )
