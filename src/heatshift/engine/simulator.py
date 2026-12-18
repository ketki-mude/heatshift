"""Simulator: executes an hourly plan in 5-minute steps and records energy and service.

Rules per step (fluid model, no individual requests):

1. Interactive tokens (new arrivals plus any backlog) are served first, at the plan's cap mix
   for the hour. If they need more GPU-seconds than the fleet has, the rest waits for the next
   step. Interactive tokens count as latency-target misses in the share of the step's demand
   above the headroom limit (max interactive utilisation x capacity).
2. Batch work may use what is left after the interactive headroom reservation
   (capacity - interactive GPU-seconds / max interactive utilisation).
3. Batch work becomes eligible in the hour the plan puts it in (work planned for its own
   arrival hour is released as it arrives). Eligible work runs earliest-deadline-first, at its
   planned cap. Work the plan could not fit before the deadline ("late") becomes eligible at
   the deadline, at the highest cap. Work that does not fit stays eligible.
4. Energy: busy GPU-seconds x busy server watts for the mode and cap, plus idle GPU-seconds x
   idle server watts.

Accounting window (D15): metrics count the week's arrivals. `it_kwh_attributed` is all IT
energy in week steps, plus, in lookahead steps, only the extra energy (busy minus idle) of the
week's batch work. The lookahead's own interactive traffic uses capacity but is not counted.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from heatshift.engine.gpu import GpuModel
from heatshift.engine.planner import J_PER_KWH, Plan
from heatshift.engine.workload import Workload


@dataclass(frozen=True)
class SimResult:
    policy: str
    step_s: int
    n_gpus: int
    n_week_steps: int
    caps_w: np.ndarray
    interactive_gpu_s: np.ndarray  # (S, C)
    batch_gpu_s: np.ndarray  # (S, C)
    it_kwh: np.ndarray  # (S,) all IT energy in the step
    it_kwh_attributed: np.ndarray  # (S,) energy counted in the metrics
    interactive_arrived: np.ndarray  # (S,) tokens (prompt + output)
    interactive_served: np.ndarray  # (S,)
    interactive_missed: np.ndarray  # (S,) by arrival step
    batch_arrived: np.ndarray  # (S,)
    batch_served: np.ndarray  # (S,)
    batch_served_output: np.ndarray  # (S,)
    interactive_served_output: np.ndarray  # (S,)
    batch_late: np.ndarray  # (S,) tokens served after their deadline
    unserved_interactive: float
    unserved_batch: float

    @property
    def capacity_gpu_s(self) -> float:
        return float(self.n_gpus * self.step_s)

    @property
    def busy_gpu_s(self) -> np.ndarray:
        return self.interactive_gpu_s.sum(axis=1) + self.batch_gpu_s.sum(axis=1)


def _safe_rate(r: np.ndarray) -> np.ndarray:
    """Disallowed modes have NaN rates; they are never used (share 0), so give them inf."""
    return np.where(np.isnan(r), np.inf, r)


def simulate(w: Workload, gpu: GpuModel, plan: Plan, n_gpus: int, u_max: float) -> SimResult:
    S, H, A, C = w.n_steps, w.n_hours, w.n_week_hours, gpu.n_caps
    sph, D, top = w.steps_per_hour, w.deadline_h, gpu.max_cap_index
    if plan.interactive.shape != (H, C) or plan.batch.shape != (A, H, C):
        raise ValueError("plan shape does not match the workload and GPU model")
    cap_gs = n_gpus * w.step_s

    ri, rb = gpu.rates("interactive"), gpu.rates("batch")
    pre_i, dec_i = _safe_rate(ri["prefill_tps"]), _safe_rate(ri["decode_tps"])
    p_idle = gpu.idle_server_w
    p_int = np.nan_to_num(ri["busy_server_w"], nan=p_idle)
    p_bat = rb["busy_server_w"]
    cp_, co_ = w.cohorts()
    g_batch = gpu.gpu_seconds(cp_, co_, "batch")  # (A, C)
    cohort_tokens = cp_ + co_
    out_share = np.divide(co_, cohort_tokens, out=np.zeros(A), where=cohort_tokens > 0)
    step_batch = w.batch_prompt + w.batch_output
    with np.errstate(invalid="ignore", divide="ignore"):
        arrive_share = step_batch[: A * sph] / np.repeat(cohort_tokens, sph)
    arrive_share = np.nan_to_num(arrive_share)
    deadline_step = (np.arange(A) + D) * sph

    eligible = np.zeros((A, C))
    back_p = back_o = 0.0
    out = {
        k: np.zeros(S)
        for k in (
            "it",
            "attr",
            "i_arr",
            "i_srv",
            "i_srv_o",
            "i_miss",
            "b_arr",
            "b_srv",
            "b_srv_o",
            "b_late",
        )
    }
    int_gs = np.zeros((S, C))
    bat_gs = np.zeros((S, C))

    for s in range(S):
        h = s // sph
        if s % sph == 0:
            k = min(h, A)
            eligible[:k] += plan.batch[:k, h, :]
            a = h - D
            if 0 <= a < A:
                eligible[a, top] += plan.late[a]
        if h < A:
            eligible[h] += plan.batch[h, h, :] * arrive_share[s]

        # 1. interactive first
        new_p, new_o = w.interactive_prompt[s], w.interactive_output[s]
        tot_p, tot_o = new_p + back_p, new_o + back_o
        per_cap = plan.interactive[h] * (tot_p / pre_i + tot_o / dec_i)
        per_cap = np.where(plan.interactive[h] > 0, per_cap, 0.0)
        demand = per_cap.sum()
        served = min(1.0, cap_gs / demand) if demand > 0 else 1.0
        int_gs[s] = per_cap * served
        back_p, back_o = tot_p * (1 - served), tot_o * (1 - served)
        on_time = min(1.0, u_max * cap_gs / demand) if demand > 0 else 1.0
        out["i_arr"][s] = new_p + new_o
        out["i_miss"][s] = (new_p + new_o) * (1 - on_time)
        out["i_srv"][s] = (tot_p + tot_o) * served
        out["i_srv_o"][s] = tot_o * served

        # 2.-3. batch work in the room left after the interactive headroom
        room = max(0.0, cap_gs - demand / u_max)
        need = (eligible * g_batch).ravel()  # cohort-major: earliest deadline first
        before = np.cumsum(need) - need
        take = np.clip(room - before, 0.0, need).reshape(A, C)
        done = np.divide(take, g_batch, out=np.zeros_like(take), where=g_batch > 0)
        eligible = np.maximum(eligible - done, 0.0)
        bat_gs[s] = take.sum(axis=0)
        tokens = done.sum(axis=1) * cohort_tokens
        out["b_srv"][s] = tokens.sum()
        out["b_srv_o"][s] = (tokens * out_share).sum()
        out["b_late"][s] = tokens[s >= deadline_step].sum()
        out["b_arr"][s] = step_batch[s]

        # 4. energy
        busy_j = int_gs[s] @ p_int + bat_gs[s] @ p_bat
        idle_j = (cap_gs - int_gs[s].sum() - bat_gs[s].sum()) * p_idle
        out["it"][s] = (busy_j + idle_j) / J_PER_KWH
        if s < w.n_week_steps:
            out["attr"][s] = out["it"][s]
        else:
            out["attr"][s] = bat_gs[s] @ (p_bat - p_idle) / J_PER_KWH

    unserved_batch = float((eligible.sum(axis=1) * cohort_tokens).sum())
    return SimResult(
        policy=plan.policy,
        step_s=w.step_s,
        n_gpus=n_gpus,
        n_week_steps=w.n_week_steps,
        caps_w=gpu.caps_w,
        interactive_gpu_s=int_gs,
        batch_gpu_s=bat_gs,
        it_kwh=out["it"],
        it_kwh_attributed=out["attr"],
        interactive_arrived=out["i_arr"],
        interactive_served=out["i_srv"],
        interactive_missed=out["i_miss"],
        batch_arrived=out["b_arr"],
        batch_served=out["b_srv"],
        batch_served_output=out["b_srv_o"],
        interactive_served_output=out["i_srv_o"],
        batch_late=out["b_late"],
        unserved_interactive=float(back_p + back_o),
        unserved_batch=unserved_batch,
    )
