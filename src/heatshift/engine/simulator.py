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


class Stepper:
    """The simulator's state, advanced one hour at a time (used by `simulate` and by the rolling
    planner, which decides each hour only when it comes)."""

    OUT_KEYS = ("it", "attr", "i_arr", "i_srv", "i_srv_o", "i_miss", "b_arr", "b_srv", "b_srv_o")

    def __init__(self, w: Workload, gpu: GpuModel, n_gpus: int, u_max: float) -> None:
        self.w, self.gpu, self.n_gpus, self.u_max = w, gpu, n_gpus, u_max
        A, C, S = w.n_week_hours, gpu.n_caps, w.n_steps
        self.cap_gs = n_gpus * w.step_s
        ri, rb = gpu.rates("interactive"), gpu.rates("batch")
        self.pre_i, self.dec_i = _safe_rate(ri["prefill_tps"]), _safe_rate(ri["decode_tps"])
        self.p_idle = gpu.idle_server_w
        self.p_int = np.nan_to_num(ri["busy_server_w"], nan=self.p_idle)
        self.p_bat = rb["busy_server_w"]
        cp_, co_ = w.cohorts()
        self.g_batch = gpu.gpu_seconds(cp_, co_, "batch")  # (A, C)
        self.cohort_tokens = cp_ + co_
        ct = self.cohort_tokens
        self.out_share = np.divide(co_, ct, out=np.zeros(A), where=ct > 0)
        self.step_batch = w.batch_prompt + w.batch_output
        with np.errstate(invalid="ignore", divide="ignore"):
            arrive = self.step_batch[: A * w.steps_per_hour] / np.repeat(ct, w.steps_per_hour)
        self.arrive_share = np.nan_to_num(arrive)
        self.deadline_step = (np.arange(A) + w.deadline_h) * w.steps_per_hour
        self.eligible = np.zeros((A, C))
        self.back_p = self.back_o = 0.0
        self.out = {k: np.zeros(S) for k in (*self.OUT_KEYS, "b_late")}
        self.int_gs = np.zeros((S, C))
        self.bat_gs = np.zeros((S, C))
        self.next_hour = 0

    @property
    def backlog_gpu_s(self) -> float:
        """GPU-seconds of released batch work not yet served, at its caps."""
        return float((self.eligible * self.g_batch).sum())

    def hour(
        self,
        h: int,
        interactive_share: np.ndarray,
        release: np.ndarray,
        own: np.ndarray | None = None,
        late: np.ndarray | None = None,
    ) -> None:
        """Run hour h.

        interactive_share (C,): cap mix for interactive traffic. release (A, C): fractions of
        earlier cohorts released at the start of the hour, per cap. own (C,): fraction of cohort
        h released as it arrives during the hour. late (A,): fractions released at the start of
        the hour at the highest cap (work past its deadline).
        """
        if h != self.next_hour:
            raise ValueError(f"hours must run in order: expected {self.next_hour}, got {h}")
        w, A, sph, top = self.w, self.w.n_week_hours, self.w.steps_per_hour, self.gpu.max_cap_index
        self.eligible += release
        if late is not None:
            self.eligible[:, top] += late
        cap_gs, u_max, out = self.cap_gs, self.u_max, self.out
        for s in range(h * sph, (h + 1) * sph):
            if h < A and own is not None:
                self.eligible[h] += own * self.arrive_share[s]

            # 1. interactive first
            new_p, new_o = w.interactive_prompt[s], w.interactive_output[s]
            tot_p, tot_o = new_p + self.back_p, new_o + self.back_o
            per_cap = interactive_share * (tot_p / self.pre_i + tot_o / self.dec_i)
            per_cap = np.where(interactive_share > 0, per_cap, 0.0)
            demand = per_cap.sum()
            served = min(1.0, cap_gs / demand) if demand > 0 else 1.0
            self.int_gs[s] = per_cap * served
            self.back_p, self.back_o = tot_p * (1 - served), tot_o * (1 - served)
            on_time = min(1.0, u_max * cap_gs / demand) if demand > 0 else 1.0
            out["i_arr"][s] = new_p + new_o
            out["i_miss"][s] = (new_p + new_o) * (1 - on_time)
            out["i_srv"][s] = (tot_p + tot_o) * served
            out["i_srv_o"][s] = tot_o * served

            # 2.-3. batch work in the room left after the interactive headroom
            room = max(0.0, cap_gs - demand / u_max)
            need = (self.eligible * self.g_batch).ravel()  # cohort-major: earliest deadline first
            before = np.cumsum(need) - need
            take = np.clip(room - before, 0.0, need).reshape(self.eligible.shape)
            done = np.divide(take, self.g_batch, out=np.zeros_like(take), where=self.g_batch > 0)
            self.eligible = np.maximum(self.eligible - done, 0.0)
            self.bat_gs[s] = take.sum(axis=0)
            tokens = done.sum(axis=1) * self.cohort_tokens
            out["b_srv"][s] = tokens.sum()
            out["b_srv_o"][s] = (tokens * self.out_share).sum()
            out["b_late"][s] = tokens[s >= self.deadline_step].sum()
            out["b_arr"][s] = self.step_batch[s]

            # 4. energy
            busy_j = self.int_gs[s] @ self.p_int + self.bat_gs[s] @ self.p_bat
            idle_j = (cap_gs - self.int_gs[s].sum() - self.bat_gs[s].sum()) * self.p_idle
            out["it"][s] = (busy_j + idle_j) / J_PER_KWH
            if s < w.n_week_steps:
                out["attr"][s] = out["it"][s]
            else:
                out["attr"][s] = self.bat_gs[s] @ (self.p_bat - self.p_idle) / J_PER_KWH
        self.next_hour += 1

    def result(self, policy: str) -> SimResult:
        if self.next_hour != self.w.n_hours:
            raise ValueError("every hour must run before the result is read")
        out = self.out
        unserved_batch = float((self.eligible.sum(axis=1) * self.cohort_tokens).sum())
        return SimResult(
            policy=policy,
            step_s=self.w.step_s,
            n_gpus=self.n_gpus,
            n_week_steps=self.w.n_week_steps,
            caps_w=self.gpu.caps_w,
            interactive_gpu_s=self.int_gs,
            batch_gpu_s=self.bat_gs,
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
            unserved_interactive=float(self.back_p + self.back_o),
            unserved_batch=unserved_batch,
        )


def simulate(w: Workload, gpu: GpuModel, plan: Plan, n_gpus: int, u_max: float) -> SimResult:
    """Execute a whole plan (module docstring, rules 1-4)."""
    H, A, C, D = w.n_hours, w.n_week_hours, gpu.n_caps, w.deadline_h
    if plan.interactive.shape != (H, C) or plan.batch.shape != (A, H, C):
        raise ValueError("plan shape does not match the workload and GPU model")
    st = Stepper(w, gpu, n_gpus, u_max)
    for h in range(H):
        release = np.zeros((A, C))
        k = min(h, A)
        release[:k] = plan.batch[:k, h, :]
        late = np.zeros(A)
        if 0 <= h - D < A:
            late[h - D] = plan.late[h - D]
        own = plan.batch[h, h, :] if h < A else None
        st.hour(h, plan.interactive[h], release, own, late)
    return st.result(plan.policy)
