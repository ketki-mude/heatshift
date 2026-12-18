"""Workload: BurstGPT requests for the analysis week, split into interactive and batch work.

Steps (decisions in docs/decisions.md):

1. Requests: BurstGPT, not failed, arriving in the horizon = analysis week + lookahead, on the
   trace's aligned calendar (treated as site-local time).
2. Batch labels (synthetic), API requests first, until the batch share of tokens
   (prompt + output) is reached:
   - "burst_aware" (default, D42): in each 5-minute step, API requests are taken in random
     order and those beyond a running total common to all steps are batch, so API bursts
     become batch work first. Bursts of API calls look like scripted bulk jobs; BurstGPT
     itself does not say which requests could wait.
   - "random" (the original D12 rule): API requests drawn in random order.
   Conversation requests are used only if API requests cannot reach the share. The week and
   the lookahead are labelled separately. Batch requests arriving in the lookahead belong to
   the next planning window and are dropped; the lookahead keeps its interactive traffic,
   which still uses capacity.
3. Tokens are summed per 5-minute step: interactive prompt/output, batch prompt/output.
4. Scaling, one factor for all token counts:
   - "peak" (default, D43): the week's busiest 5-minute step of interactive demand at full
     power uses `load` x the latency headroom (max interactive utilisation x capacity);
   - "average" (the brief's D14 definition): the week's average utilisation at full power
     equals `load`.

Work is treated as a fluid (token flows), not as individual requests.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

import duckdb
import numpy as np
import pandas as pd

from heatshift.engine.gpu import GpuModel
from heatshift.paths import db_path

SOURCE = "burstgpt_v2.0"
API, CONVERSATION = "API log", "Conversation log"


@dataclass(frozen=True)
class Workload:
    start: pd.Timestamp  # local wall-clock time of step 0
    step_s: int
    n_steps: int
    n_week_steps: int
    interactive_prompt: np.ndarray  # tokens per step
    interactive_output: np.ndarray
    batch_prompt: np.ndarray  # batch arrivals per step (zero in the lookahead)
    batch_output: np.ndarray
    deadline_h: int
    batch_share_target: float
    batch_share: float  # achieved, by tokens, in the week
    labelling: str = "burst_aware"
    scale: float = 1.0
    load_basis: str | None = None  # "peak" or "average" once scaled
    load: float | None = None
    source: str = SOURCE
    labels_are_synthetic: bool = True

    def __post_init__(self) -> None:
        if 3600 % self.step_s:
            raise ValueError("step length must divide one hour")
        if self.n_steps % self.steps_per_hour or self.n_week_steps % self.steps_per_hour:
            raise ValueError("the horizon and the week must be whole hours")
        arrays = (self.interactive_prompt, self.interactive_output)
        arrays += (self.batch_prompt, self.batch_output)
        if any(len(a) != self.n_steps for a in arrays):
            raise ValueError("token arrays must have one value per step")
        if (
            self.batch_prompt[self.n_week_steps :].any()
            or self.batch_output[self.n_week_steps :].any()
        ):
            raise ValueError("batch work may arrive only during the week")

    @property
    def steps_per_hour(self) -> int:
        return 3600 // self.step_s

    @property
    def n_hours(self) -> int:
        return self.n_steps // self.steps_per_hour

    @property
    def n_week_hours(self) -> int:
        return self.n_week_steps // self.steps_per_hour

    @property
    def step_times(self) -> pd.DatetimeIndex:
        return pd.date_range(self.start, periods=self.n_steps, freq=f"{self.step_s}s")

    @property
    def hours(self) -> pd.DatetimeIndex:
        return pd.date_range(self.start, periods=self.n_hours, freq="h")

    def per_hour(self, values: np.ndarray) -> np.ndarray:
        """Sum a per-step array into hours."""
        return np.asarray(values).reshape(self.n_hours, self.steps_per_hour).sum(axis=1)

    def cohorts(self) -> tuple[np.ndarray, np.ndarray]:
        """Batch prompt and output tokens per arrival hour of the week."""
        p = self.per_hour(self.batch_prompt)[: self.n_week_hours]
        o = self.per_hour(self.batch_output)[: self.n_week_hours]
        return p, o

    def totals(self) -> dict[str, float]:
        w = slice(0, self.n_week_steps)
        return {
            "interactive_prompt": float(self.interactive_prompt[w].sum()),
            "interactive_output": float(self.interactive_output[w].sum()),
            "batch_prompt": float(self.batch_prompt.sum()),
            "batch_output": float(self.batch_output.sum()),
        }


# ------------------------------------------------------------------------------ labelling


LABELLING_RULES = ("burst_aware", "random")
LOAD_BASES = ("peak", "average")


def _take(order: np.ndarray, tokens: np.ndarray, budget: float) -> np.ndarray:
    """The leading requests of `order` whose running token total stays within `budget`."""
    n = int(np.searchsorted(np.cumsum(tokens[order]), budget, side="right"))
    return order[:n]


def _running_within_step(step: np.ndarray, values: np.ndarray) -> np.ndarray:
    """Running total of `values` within each step (inputs already grouped by step)."""
    total = np.cumsum(values)
    first = np.r_[True, step[1:] != step[:-1]]
    group_start = np.maximum.accumulate(np.where(first, np.arange(len(step)), 0))
    return total - total[group_start] + values[group_start]


def label_batch(
    log_type: np.ndarray,
    tokens: np.ndarray,
    share: float,
    seed,
    step: np.ndarray | None = None,
    rule: str = "burst_aware",
) -> np.ndarray:
    """True for requests labelled batch, up to `share` of all tokens (never above it).

    API requests first; conversation requests only if API requests cannot reach the share.
    """
    if not 0 <= share < 1:
        raise ValueError("batch share must lie in [0, 1)")
    if rule not in LABELLING_RULES:
        raise ValueError(f"labelling rule must be one of {LABELLING_RULES}")
    rng = np.random.default_rng(seed)
    idx = np.arange(len(tokens))
    is_api = log_type == API
    budget = share * tokens.sum()
    if rule == "random":
        api_order = rng.permutation(idx[is_api])
    else:
        if step is None:
            raise ValueError("burst-aware labelling needs each request's step")
        order = rng.permutation(len(tokens))
        order = order[np.argsort(step[order], kind="stable")]  # by step, random within
        api_tokens = np.where(is_api[order], tokens[order], 0.0)
        running = _running_within_step(step[order], api_tokens)
        api = order[is_api[order]]
        # largest running totals first = everything above a common per-step threshold
        api_order = api[np.argsort(-running[is_api[order]], kind="stable")]
    chosen = _take(api_order, tokens, budget)
    if len(chosen) == is_api.sum():  # every API request is batch; top up from the rest
        rest = rng.permutation(idx[~is_api])
        chosen = np.concatenate([chosen, _take(rest, tokens, budget - tokens[chosen].sum())])
    labels = np.zeros(len(tokens), dtype=bool)
    labels[chosen] = True
    return labels


def build_workload(
    requests: pd.DataFrame,
    *,
    start: pd.Timestamp,
    week_hours: int,
    lookahead_hours: int,
    step_s: int,
    batch_share: float,
    deadline_h: int,
    seed: int,
    labelling: str = "burst_aware",
) -> Workload:
    """Unscaled workload from request rows (aligned_local_time, log_type, token counts)."""
    if deadline_h > lookahead_hours:
        raise ValueError("the lookahead must cover the batch deadline (D15)")
    start = pd.Timestamp(start)
    week_end = start + pd.Timedelta(hours=week_hours)
    end = week_end + pd.Timedelta(hours=lookahead_hours)
    t = pd.to_datetime(requests["aligned_local_time"])
    df = requests[(t >= start) & (t < end)]
    t = pd.to_datetime(df["aligned_local_time"])
    prompt = df["request_tokens"].to_numpy(dtype=float)
    output = df["response_tokens"].to_numpy(dtype=float)
    tokens = prompt + output
    log_type = df["log_type"].to_numpy()
    in_week = (t < week_end).to_numpy()
    n_steps = (week_hours + lookahead_hours) * 3600 // step_s
    step = ((t - start).dt.total_seconds().to_numpy() // step_s).astype(int)

    batch = np.zeros(len(df), dtype=bool)
    for k, part in enumerate((in_week, ~in_week)):
        batch[part] = label_batch(
            log_type[part], tokens[part], batch_share, [seed, k], step[part], labelling
        )
    keep = in_week | ~batch  # batch arriving in the lookahead belongs to the next window

    def per_step(mask: np.ndarray, values: np.ndarray) -> np.ndarray:
        return np.bincount(step[mask], weights=values[mask], minlength=n_steps)

    interactive = keep & ~batch
    week_tokens = tokens[in_week].sum()
    return Workload(
        start=start,
        step_s=step_s,
        n_steps=n_steps,
        n_week_steps=week_hours * 3600 // step_s,
        interactive_prompt=per_step(interactive, prompt),
        interactive_output=per_step(interactive, output),
        batch_prompt=per_step(batch & in_week, prompt),
        batch_output=per_step(batch & in_week, output),
        deadline_h=deadline_h,
        batch_share_target=batch_share,
        batch_share=float(tokens[batch & in_week].sum() / week_tokens) if week_tokens else 0.0,
        labelling=labelling,
    )


def full_power_utilisation(w: Workload, gpu: GpuModel, n_gpus: int) -> float:
    """Average busy share of the fleet over the week with every GPU at its highest cap."""
    week = slice(0, w.n_week_steps)
    top = gpu.max_cap_index
    gs = gpu.gpu_seconds(w.interactive_prompt[week], w.interactive_output[week], "interactive")
    gs_b = gpu.gpu_seconds(w.batch_prompt[week], w.batch_output[week], "batch")
    busy = gs[:, top].sum() + gs_b[:, top].sum()
    return float(busy / (n_gpus * w.n_week_steps * w.step_s))


def peak_interactive_utilisation(w: Workload, gpu: GpuModel, n_gpus: int) -> float:
    """Busiest 5-minute step of the week: interactive GPU-seconds at full power / capacity."""
    week = slice(0, w.n_week_steps)
    gs = gpu.gpu_seconds(w.interactive_prompt[week], w.interactive_output[week], "interactive")
    return float(gs[:, gpu.max_cap_index].max() / (n_gpus * w.step_s))


def interactive_headroom_load(w: Workload, gpu: GpuModel, n_gpus: int, u_max: float) -> np.ndarray:
    """Per 5-minute step of the week: interactive GPU-seconds at full power as a share of the
    latency headroom (u_max x capacity). Above 1, no cap or timing serves that step on time."""
    week = slice(0, w.n_week_steps)
    gs = gpu.gpu_seconds(w.interactive_prompt[week], w.interactive_output[week], "interactive")
    return gs[:, gpu.max_cap_index] / (u_max * n_gpus * w.step_s)


def scale_load(
    w: Workload, gpu: GpuModel, n_gpus: int, load: float, basis: str, u_max: float
) -> Workload:
    """Multiply all token counts by one factor (module docstring, step 4)."""
    if basis not in LOAD_BASES:
        raise ValueError(f"load basis must be one of {LOAD_BASES}")
    if basis == "average":
        if not 0 < load < 1:
            raise ValueError("average utilisation must lie in (0, 1)")
        raw, target = full_power_utilisation(w, gpu, n_gpus), load
    else:
        if not 0 < load <= 1:
            raise ValueError("peak load must lie in (0, 1] of the headroom")
        raw, target = peak_interactive_utilisation(w, gpu, n_gpus), load * u_max
    if raw <= 0:
        raise ValueError("the workload has no tokens")
    k = target / raw
    return replace(
        w,
        interactive_prompt=w.interactive_prompt * k,
        interactive_output=w.interactive_output * k,
        batch_prompt=w.batch_prompt * k,
        batch_output=w.batch_output * k,
        scale=w.scale * k,
        load_basis=basis,
        load=load,
    )


def load_requests(start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
    """BurstGPT requests that did not fail, aligned to [start, end) local time."""
    query = """
        SELECT aligned_local_time, log_type, request_tokens, response_tokens
        FROM requests
        WHERE trace = 'burstgpt' AND NOT failed
          AND aligned_local_time >= ? AND aligned_local_time < ?
        ORDER BY aligned_local_time
    """
    with duckdb.connect(str(db_path()), read_only=True) as con:
        return con.execute(query, [start.to_pydatetime(), end.to_pydatetime()]).df()
