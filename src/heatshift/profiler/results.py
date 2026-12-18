"""Turning one measured point into numbers, writing run files, and converting to `gpu_profile`.

A run directory (profiler_runs/<run_id>/) holds:
- summary.parquet         one row per (power cap, batch size, kind) point
- samples.parquet         NVML samples every ~100 ms, labelled with their point
- requests.parquet        one row per request (timings and token counts)
- server_metrics.parquet  vLLM /metrics samples, labelled with their point
- gpu_profile.parquet     the run converted to the columns of the `gpu_profile` table
- metadata.json           what was measured, on what, with which software and settings

Every Parquet file also carries the metadata JSON under the schema key "heatshift".

Definitions (docs/profiling.md has the full list):
- avg_power_w: energy-counter difference over the window / window length (not sampled power);
- output_tokens_per_s: generated tokens received in the window / window length;
- prompt_tokens_per_s: prompt tokens of requests whose prefill finished in the window / length;
- ttft / tpot: medians (p50) and p90 over requests in the window.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from heatshift.profiler import loadgen

SOURCE_PREFIX = "heatshift_profiler:"
KINDS = ("prefill", "mixed")


def _window(df: pd.DataFrame, t0: float, t1: float) -> pd.DataFrame:
    return df[(df["t"] >= t0) & (df["t"] <= t1)]


def interpolate_at(df: pd.DataFrame, column: str, t: float) -> float:
    """Linear interpolation of a monotonic counter at time t (NaN if t is outside the samples)."""
    d = df[["t", column]].dropna()
    if d.empty or t < d["t"].iloc[0] or t > d["t"].iloc[-1]:
        return float("nan")
    return float(np.interp(t, d["t"].to_numpy(), d[column].to_numpy()))


def gpu_window_metrics(samples: pd.DataFrame, t0: float, t1: float) -> dict:
    energy = interpolate_at(samples, "energy_j", t1) - interpolate_at(samples, "energy_j", t0)
    w = _window(samples, t0, t1)
    return {
        "energy_j": energy,
        "avg_power_w": energy / (t1 - t0),
        "mean_sampled_power_w": float(w["power_w"].mean()),
        "max_temp_c": float(w["temp_c"].max()),
        "mean_temp_c": float(w["temp_c"].mean()),
        "mean_sm_clock_mhz": float(w["sm_clock_mhz"].mean()),
        "mean_gpu_util_pct": float(w["gpu_util_pct"].mean()),
        "enforced_limit_w": float(w["enforced_limit_w"].median()),
        "share_sw_power_cap": float(w["sw_power_cap"].mean()),
        "share_thermal_slowdown": float(w["thermal_slowdown"].mean()),
        "share_hw_slowdown": float(w["hw_slowdown"].mean()),
        "n_gpu_samples": len(w),
    }


def server_window_metrics(metrics: pd.DataFrame, t0: float, t1: float) -> dict:
    """Server-side cross-checks; NaN when the metric was not available."""
    out = {}
    w = _window(metrics, t0, t1) if not metrics.empty else metrics
    for key in ("running", "waiting"):
        has = key in w and w[key].notna().any()
        out[f"server_{key}_mean"] = float(w[key].mean()) if has else float("nan")
    for key, name in (("generation_tokens", "output"), ("prompt_tokens", "prompt")):
        if key in metrics and metrics[key].notna().any():
            delta = interpolate_at(metrics, key, t1) - interpolate_at(metrics, key, t0)
            out[f"server_{name}_tokens_per_s"] = delta / (t1 - t0)
        else:
            out[f"server_{name}_tokens_per_s"] = float("nan")
    return out


def request_window_metrics(
    records: list[loadgen.RequestRecord], t0: float, t1: float, run_end: float
) -> dict:
    span = t1 - t0
    ttft = loadgen.ttfts(records, t0, t1)
    tpot = loadgen.tpots(records, t0, t1)
    output = loadgen.output_tokens_in_window(records, t0, t1)
    return {
        "window_s": span,
        "n_requests_started": sum(t0 <= r.t_start < t1 for r in records),
        "n_requests_completed": sum(r.t_end is not None and t0 <= r.t_end < t1 for r in records),
        "output_tokens": output,
        "output_tokens_per_s": output / span,
        "prompt_tokens_per_s": loadgen.prompt_tokens_in_window(records, t0, t1) / span,
        "ttft_p50_s": loadgen.median(ttft),
        "ttft_p90_s": loadgen.quantile(ttft, 0.9),
        "tpot_p50_s": loadgen.median(tpot),
        "tpot_p90_s": loadgen.quantile(tpot, 0.9),
        "mean_in_flight": loadgen.mean_in_flight(records, t0, t1, run_end),
    }


def point_row(
    *,
    kind: str,
    power_cap_w: float,
    batch_size: int,
    records: list[loadgen.RequestRecord],
    samples: pd.DataFrame,
    metrics: pd.DataFrame,
    t0: float,
    t1: float,
    run_end: float,
) -> dict:
    row = {"kind": kind, "power_cap_w": float(power_cap_w), "batch_size": int(batch_size)}
    row |= request_window_metrics(records, t0, t1, run_end)
    row |= gpu_window_metrics(samples, t0, t1)
    row |= server_window_metrics(metrics, t0, t1)
    if kind == "mixed":
        tokens = row["output_tokens"]
    else:
        tokens = row["prompt_tokens_per_s"] * row["window_s"]
    row["joules_per_token"] = row["energy_j"] / tokens if tokens else float("nan")
    row["t0"], row["t1"] = t0, t1
    return row


# ------------------------------------------------------------------------------ files


def write_table(df: pd.DataFrame, path: Path, metadata: dict) -> None:
    table = pa.Table.from_pandas(df, preserve_index=False)
    meta = dict(table.schema.metadata or {})
    meta[b"heatshift"] = json.dumps(metadata, default=str).encode()
    pq.write_table(table.replace_schema_metadata(meta), path)


def read_metadata(path: Path) -> dict:
    raw = pq.read_schema(path).metadata or {}
    return json.loads(raw[b"heatshift"]) if b"heatshift" in raw else {}


def write_run(run_dir: Path, metadata: dict, frames: dict[str, pd.DataFrame]) -> None:
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "metadata.json").write_text(json.dumps(metadata, indent=1, default=str))
    for name, df in frames.items():
        write_table(df, run_dir / f"{name}.parquet", metadata)


# ----------------------------------------------------------------- conversion to gpu_profile


def to_gpu_profile(summary: pd.DataFrame, metadata: dict) -> pd.DataFrame:
    """One `gpu_profile` row per (cap, batch) from a run's prefill and mixed points.

    Measured rows: is_synthetic = False, source = "heatshift_profiler:<run_id>". Throughput and
    latency come from the mixed run (prefill and decode interleaved, as in serving); prefill
    throughput from the prefill-only run.
    """
    from heatshift.ingestion.gpu_profile import PROFILE_COLUMNS

    keys = ["power_cap_w", "batch_size"]
    mixed = summary[summary["kind"] == "mixed"].set_index(keys)
    prefill = summary[summary["kind"] == "prefill"].set_index(keys)
    run_id = metadata["run_id"]
    df = pd.DataFrame(
        {
            "decode_tokens_per_s": mixed["output_tokens_per_s"],
            "ttft_s": mixed["ttft_p50_s"],
            "tpot_s": mixed["tpot_p50_s"],
            "avg_power_w": mixed["avg_power_w"],
            "max_temp_c": mixed["max_temp_c"],
        }
    ).join(prefill["prompt_tokens_per_s"].rename("prefill_tokens_per_s"), how="inner")
    df = df.reset_index().assign(
        profile_id=f"measured_{run_id}",
        is_default=False,
        power_exponent=np.nan,
        model=metadata["model"],
        gpu=metadata["gpu"]["name"],
        precision=metadata["precision"],
        idle_power_w=metadata["idle"]["idle_power_w"],
        ref_prompt_tokens=int(metadata["workload"]["prompt_tokens"]),
        vllm_version=metadata["server"]["vllm_version"],
        source=f"{SOURCE_PREFIX}{run_id}",
        is_synthetic=False,
    )
    return df[PROFILE_COLUMNS]


def load_run(run_dir: Path) -> tuple[dict, dict[str, pd.DataFrame]]:
    metadata = json.loads((run_dir / "metadata.json").read_text())
    frames = {p.stem: pd.read_parquet(p) for p in sorted(run_dir.glob("*.parquet"))}
    return metadata, frames
