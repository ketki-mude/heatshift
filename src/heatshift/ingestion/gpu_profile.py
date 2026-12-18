"""The `gpu_profile` table: per (model, power cap, batch size) throughput, latency and power.

Until real profiling exists (Phase 2), this builds a PLACEHOLDER profile from
config/gpu_placeholder.toml. Every row has is_synthetic = True and a source starting with
"PLACEHOLDER", and anything that uses it must say so.

Placeholder model (all assumptions, none measured):
- throughput scales with the power cap as (cap / max_cap) ** power_exponent      (brief: 0.4)
- decode: TPOT at the max cap grows linearly with batch size,
          tpot(b) = tpot_batch1 * (1 + tpot_growth_per_extra_seq * (b - 1));
          decode tokens/s = b / tpot(b)
- prefill tokens/s at the max cap is a constant; TTFT = ref_prompt_tokens / prefill tokens/s
  (no queueing)
- average power while busy = the power cap (GPU assumed to run at its limit under load)
- max temperature is not modelled (NaN)
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from heatshift.ingestion.common import Context, SourceRecord

PROFILE_COLUMNS = [
    "model",
    "gpu",
    "precision",
    "power_cap_w",
    "batch_size",
    "prefill_tokens_per_s",
    "decode_tokens_per_s",
    "ttft_s",
    "tpot_s",
    "avg_power_w",
    "max_temp_c",
    "idle_power_w",
    "ref_prompt_tokens",
    "vllm_version",
    "source",
    "is_synthetic",
]


def placeholder_profile(cfg: dict) -> pd.DataFrame:
    g, m, p = cfg["gpu"], cfg["model"], cfg["placeholder"]
    caps = np.asarray(p["caps_w"], dtype=float)
    if caps.min() < g["min_power_limit_w"] or caps.max() > g["max_power_limit_w"]:
        raise ValueError("placeholder caps must lie within the GPU's power-limit range")
    max_cap = float(g["max_power_limit_w"])
    rows = []
    for cap in caps:
        scale = (cap / max_cap) ** p["power_exponent"]
        prefill = p["prefill_tokens_per_s_at_max"] * scale
        for b in p["batch_sizes"]:
            tpot_at_max = p["tpot_batch1_s_at_max"] * (1 + p["tpot_growth_per_extra_seq"] * (b - 1))
            decode = b / tpot_at_max * scale
            rows.append(
                {
                    "model": m["name"],
                    "gpu": g["name"],
                    "precision": m["precision"],
                    "power_cap_w": cap,
                    "batch_size": int(b),
                    "prefill_tokens_per_s": prefill,
                    "decode_tokens_per_s": decode,
                    "ttft_s": p["ref_prompt_tokens"] / prefill,
                    "tpot_s": b / decode,
                    "avg_power_w": cap,
                    "max_temp_c": np.nan,
                    "idle_power_w": float(g["idle_power_w"]),
                    "ref_prompt_tokens": int(p["ref_prompt_tokens"]),
                    "vllm_version": None,
                    "source": p["source"],
                    "is_synthetic": True,
                }
            )
    return pd.DataFrame(rows, columns=PROFILE_COLUMNS)


def build_gpu_profile(ctx: Context, cfg: dict) -> pd.DataFrame:
    p = cfg["placeholder"]
    if not p["source"].startswith("PLACEHOLDER"):
        raise ValueError("placeholder profile source must start with 'PLACEHOLDER'")
    ctx.add_source(
        SourceRecord(
            dataset="gpu_profile",
            source=p["source"],
            title="Placeholder GPU profile (not measured)",
            url="config/gpu_placeholder.toml",
            licence="n/a",
            citation=cfg["gpu"]["citation"],
            is_synthetic=True,
            note=p["note"],
        )
    )
    return placeholder_profile(cfg)
