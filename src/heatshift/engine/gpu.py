"""GPU and server model: throughput, latency and power per power cap, from `gpu_profile`.

For every power cap the engine uses two operating modes:

- interactive: the largest batch size whose TPOT and TTFT meet the latency targets at that
  cap. A cap where no batch size meets both targets is not allowed for interactive traffic.
- batch work: the batch size with the highest decode throughput at that cap (deadlines, no
  latency target).

Time on a GPU for a piece of work = prompt tokens / prefill tokens per s + output tokens /
decode tokens per s (prefill and decode are counted one after the other, which is
conservative). Server power per GPU: busy = GPU watts in that mode + busy host share; idle =
GPU idle watts + idle host share. Every watt becomes heat.

`source` and `is_synthetic` come from the profile, so results can say when they rest on the
PLACEHOLDER profile.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class Mode:
    cap_w: float
    batch_size: int
    prefill_tps: float
    decode_tps: float
    gpu_power_w: float
    ttft_s: float
    tpot_s: float


@dataclass(frozen=True)
class GpuModel:
    profile_id: str
    model: str
    gpu: str
    source: str
    is_synthetic: bool
    caps_w: np.ndarray  # ascending
    interactive: tuple[Mode | None, ...]  # per cap; None = not allowed for interactive
    batch: tuple[Mode, ...]  # per cap
    idle_gpu_w: float
    host_busy_w: float
    host_idle_w: float
    ttft_target_s: float
    tpot_target_s: float

    @property
    def n_caps(self) -> int:
        return len(self.caps_w)

    @property
    def max_cap_index(self) -> int:
        return self.n_caps - 1

    @property
    def interactive_allowed(self) -> np.ndarray:
        return np.array([m is not None for m in self.interactive])

    @property
    def idle_server_w(self) -> float:
        return self.idle_gpu_w + self.host_idle_w

    def _arrays(self, modes, attr: str) -> np.ndarray:
        return np.array([getattr(m, attr) if m is not None else np.nan for m in modes])

    def rates(self, kind: str) -> dict[str, np.ndarray]:
        """Per-cap prefill and decode tokens/s and busy server watts for one kind of work."""
        modes = self.interactive if kind == "interactive" else self.batch
        return {
            "prefill_tps": self._arrays(modes, "prefill_tps"),
            "decode_tps": self._arrays(modes, "decode_tps"),
            "busy_server_w": self._arrays(modes, "gpu_power_w") + self.host_busy_w,
            "batch_size": self._arrays(modes, "batch_size"),
        }

    def gpu_seconds(self, prompt, output, kind: str) -> np.ndarray:
        """GPU-seconds per cap (last axis) for the given token counts."""
        r = self.rates(kind)
        p = np.asarray(prompt, dtype=float)[..., None]
        o = np.asarray(output, dtype=float)[..., None]
        return p / r["prefill_tps"] + o / r["decode_tps"]


def select_profile(profile: pd.DataFrame, profile_id: str | None, model: str | None):
    df = profile
    if model is not None:
        df = df[df["model"] == model]
    if profile_id is None:
        df = df[df["is_default"].astype(bool)]
    else:
        df = df[df["profile_id"] == profile_id]
    if df.empty or df["profile_id"].nunique() != 1:
        raise ValueError(f"need exactly one profile; got {sorted(df['profile_id'].unique())}")
    return df


def build_gpu_model(
    profile: pd.DataFrame,
    *,
    ttft_target_s: float,
    tpot_target_s: float,
    host_busy_w: float,
    host_idle_w: float,
    profile_id: str | None = None,
    model: str | None = None,
) -> GpuModel:
    df = select_profile(profile, profile_id, model)
    caps = np.sort(df["power_cap_w"].unique())
    interactive: list[Mode | None] = []
    batch: list[Mode] = []
    for cap in caps:
        rows = df[df["power_cap_w"] == cap].sort_values("batch_size")
        modes = [
            Mode(
                cap_w=float(cap),
                batch_size=int(r.batch_size),
                prefill_tps=float(r.prefill_tokens_per_s),
                decode_tps=float(r.decode_tokens_per_s),
                gpu_power_w=float(r.avg_power_w),
                ttft_s=float(r.ttft_s),
                tpot_s=float(r.tpot_s),
            )
            for r in rows.itertuples()
        ]
        ok = [m for m in modes if m.tpot_s <= tpot_target_s and m.ttft_s <= ttft_target_s]
        interactive.append(ok[-1] if ok else None)
        batch.append(max(modes, key=lambda m: m.decode_tps))
    if interactive[-1] is None:
        raise ValueError("no batch size meets the latency targets even at the highest cap")
    first = df.iloc[0]
    return GpuModel(
        profile_id=str(first["profile_id"]),
        model=str(first["model"]),
        gpu=str(first["gpu"]),
        source=str(first["source"]),
        is_synthetic=bool(df["is_synthetic"].any()),
        caps_w=caps.astype(float),
        interactive=tuple(interactive),
        batch=tuple(batch),
        idle_gpu_w=float(first["idle_power_w"]),
        host_busy_w=float(host_busy_w),
        host_idle_w=float(host_idle_w),
        ttft_target_s=float(ttft_target_s),
        tpot_target_s=float(tpot_target_s),
    )
