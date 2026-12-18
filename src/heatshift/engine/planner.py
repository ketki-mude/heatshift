"""Hourly planner: a linear program (CVXPY + HiGHS) over power caps and batch timing.

Perfect forecast of traffic and weather (Phase 5 adds forecasts). Notation: hours t of the
horizon (week + lookahead), batch cohorts a (the week's arrival hours), deadline D hours,
caps c.

Variables
- y[t, c]  share of hour t's interactive tokens served at cap c          (rows sum to 1)
- x[a, t, c] fraction of cohort a's batch work run in hour t at cap c,  a <= t < a + D
- late[a]  fraction of cohort a not planned before its deadline          (penalised)
- s[t]     GPU-seconds by which hour t breaks its capacity or headroom   (penalised)

Capacity per hour (brief, model 5): interactive work keeps headroom, sized from the busiest
5-minute step of the hour; batch work fills the rest:

    sum_c y[t,c] * G_peak[t,c] / u_max + batch GPU-seconds[t] <= N * 3600 + s[t]

where G_peak is 12 x the busiest step's interactive GPU-seconds and u_max is the maximum
interactive utilisation. Caps whose TPOT or TTFT break the targets are not allowed for
interactive traffic (see engine.gpu).

Objective (USD): sum_t cost_per_it_kwh[t] * IT kWh[t] + penalties. IT kWh = idle power of the
whole fleet + (busy - idle) power x busy GPU-seconds. Penalties, in USD per GPU-second of work
measured at the highest cap, are orders of magnitude above any energy cost:
headroom > late > delay. The delay penalty is used only by "run immediately" policies.
"""

from __future__ import annotations

from dataclasses import dataclass

import cvxpy as cp
import numpy as np

from heatshift.engine.gpu import GpuModel
from heatshift.engine.workload import Workload

J_PER_KWH = 3.6e6


@dataclass(frozen=True)
class PlannerSettings:
    n_gpus: int
    max_interactive_utilisation: float
    headroom_penalty: float  # USD per GPU-second over capacity/headroom
    late_penalty: float  # USD per GPU-second (at the highest cap) planned past the deadline
    delay_penalty: float  # USD per GPU-second (at the highest cap) per hour of delay
    solver: str = "HIGHS"

    def __post_init__(self) -> None:
        if not 0 < self.max_interactive_utilisation <= 1:
            raise ValueError("max interactive utilisation must lie in (0, 1]")
        if not self.headroom_penalty > self.late_penalty > 0:
            raise ValueError("penalties must satisfy headroom > late > 0")

    @classmethod
    def from_config(cls, cfg: dict) -> PlannerSettings:
        p = cfg["planner"]
        return cls(
            n_gpus=int(cfg["cluster"]["n_gpus"]),
            max_interactive_utilisation=float(cfg["latency"]["max_interactive_utilisation"]),
            headroom_penalty=float(p["headroom_penalty_usd_per_gpu_s"]),
            late_penalty=float(p["late_penalty_usd_per_gpu_s"]),
            delay_penalty=float(p["delay_penalty_usd_per_gpu_s_per_h"]),
            solver=str(p.get("solver", "HIGHS")),
        )


@dataclass(frozen=True)
class PolicySpec:
    name: str
    interactive_caps: np.ndarray  # bool per cap the policy may use for interactive traffic
    batch_caps: np.ndarray  # bool per cap the policy may use for batch work
    shift: bool  # False: batch work runs as soon as capacity allows


@dataclass(frozen=True)
class Plan:
    policy: str
    interactive: np.ndarray  # (H, C)
    batch: np.ndarray  # (A, H, C)
    late: np.ndarray  # (A,)
    status: str
    objective_usd: float | None = None
    slack_gpu_s: np.ndarray | None = None  # (H,)

    def __post_init__(self) -> None:
        if not np.allclose(self.interactive.sum(axis=1), 1.0, atol=1e-6):
            raise ValueError(f"{self.policy}: interactive shares must sum to 1 in every hour")
        planned = self.batch.sum(axis=(1, 2)) + self.late
        if not np.allclose(planned, 1.0, atol=1e-6):
            raise ValueError(f"{self.policy}: every batch cohort must be fully planned")


@dataclass(frozen=True)
class PlanInputs:
    """Everything the LP needs, precomputed from the workload and the GPU model."""

    g_int: np.ndarray  # (H, C) interactive GPU-seconds per hour at each cap
    g_int_peak: np.ndarray  # (H, C) 12 x busiest step
    g_batch: np.ndarray  # (A, C) GPU-seconds per cohort at each cap
    g_batch_ref: np.ndarray  # (A,) at the highest cap
    e_int: np.ndarray  # (C,) kWh per busy GPU-second above idle, interactive mode
    e_batch: np.ndarray  # (C,) same for batch mode
    idle_kwh_per_hour: float  # whole fleet idle for one hour
    allowed_int: np.ndarray  # (C,) caps meeting the latency targets
    deadline_h: int
    n_hours: int
    n_cohorts: int


def plan_inputs(w: Workload, gpu: GpuModel, n_gpus: int) -> PlanInputs:
    sph, n_hours, n_caps = w.steps_per_hour, w.n_hours, gpu.n_caps
    g_step = gpu.gpu_seconds(w.interactive_prompt, w.interactive_output, "interactive")
    g_step = np.nan_to_num(g_step, nan=0.0).reshape(n_hours, sph, n_caps)
    prompt, output = w.cohorts()
    g_batch = gpu.gpu_seconds(prompt, output, "batch")
    p_idle = gpu.idle_server_w
    p_int = np.nan_to_num(gpu.rates("interactive")["busy_server_w"], nan=p_idle)
    p_batch = gpu.rates("batch")["busy_server_w"]
    return PlanInputs(
        g_int=g_step.sum(axis=1),
        g_int_peak=sph * g_step.max(axis=1),
        g_batch=g_batch,
        g_batch_ref=g_batch[:, gpu.max_cap_index],
        e_int=(p_int - p_idle) / J_PER_KWH,
        e_batch=(p_batch - p_idle) / J_PER_KWH,
        idle_kwh_per_hour=n_gpus * 3600 * p_idle / J_PER_KWH,
        allowed_int=gpu.interactive_allowed,
        deadline_h=w.deadline_h,
        n_hours=n_hours,
        n_cohorts=w.n_week_hours,
    )


def _shift_matrix(n_hours: int, n_rows: int, offset: int) -> np.ndarray:
    """(n_hours x n_rows) matrix that puts row a of a cohort vector at hour a + offset."""
    m = np.zeros((n_hours, n_rows))
    m[np.arange(n_rows) + offset, np.arange(n_rows)] = 1.0
    return m


def solve(
    pi: PlanInputs,
    cost_per_it_kwh: np.ndarray,
    spec: PolicySpec,
    settings: PlannerSettings,
) -> Plan:
    H, A, D = pi.n_hours, pi.n_cohorts, pi.deadline_h
    C = len(pi.e_int)
    if len(cost_per_it_kwh) != H:
        raise ValueError("need one planning cost per hour")
    if A + D > H:
        raise ValueError("the horizon must reach every cohort's deadline")
    allowed_int = spec.interactive_caps & pi.allowed_int
    if not allowed_int.any() or not spec.batch_caps.any():
        raise ValueError(f"{spec.name}: no cap allowed")

    y = cp.Variable((H, C), nonneg=True, name="interactive_share")
    xs = [cp.Variable((min(A, H - k), C), nonneg=True, name=f"batch_w{k}") for k in range(D)]
    late = cp.Variable(A, nonneg=True, name="late")
    slack = cp.Variable(H, nonneg=True, name="slack")

    cons = [cp.sum(y, axis=1) == 1]
    if (~allowed_int).any():
        cons.append(y[:, ~allowed_int] == 0)
    if (~spec.batch_caps).any():
        cons += [x[:, ~spec.batch_caps] == 0 for x in xs]

    planned = 0
    batch_gs = 0
    batch_kwh = 0
    delay = 0
    for k, x in enumerate(xs):
        n = x.shape[0]
        rows = cp.sum(x, axis=1)
        planned = planned + (rows if n == A else cp.hstack([rows, np.zeros(A - n)]))
        shift = _shift_matrix(H, n, k)
        batch_gs = batch_gs + shift @ cp.sum(cp.multiply(x, pi.g_batch[:n]), axis=1)
        energy = pi.g_batch[:n] * pi.e_batch[None, :]
        batch_kwh = batch_kwh + shift @ cp.sum(cp.multiply(x, energy), axis=1)
        if k:
            delay = delay + k * (pi.g_batch_ref[:n] @ rows)
    cons.append(planned + late == 1)

    reserve = cp.sum(cp.multiply(y, pi.g_int_peak), axis=1) / settings.max_interactive_utilisation
    cons.append(reserve + batch_gs <= settings.n_gpus * 3600 + slack)

    int_kwh = cp.sum(cp.multiply(y, pi.g_int * pi.e_int[None, :]), axis=1)
    it_kwh = pi.idle_kwh_per_hour + int_kwh + batch_kwh
    objective = cost_per_it_kwh @ it_kwh
    objective += settings.headroom_penalty * cp.sum(slack)
    objective += settings.late_penalty * (pi.g_batch_ref @ late)
    if not spec.shift:
        objective += settings.delay_penalty * delay

    problem = cp.Problem(cp.Minimize(objective), cons)
    problem.solve(solver=settings.solver)
    if problem.status not in (cp.OPTIMAL, cp.OPTIMAL_INACCURATE):
        raise RuntimeError(f"{spec.name}: planner status {problem.status}")

    batch = np.zeros((A, H, C))
    for k, x in enumerate(xs):
        n = x.shape[0]
        batch[np.arange(n), np.arange(n) + k, :] = np.clip(x.value, 0, None)
    shares = np.clip(y.value, 0, None)
    shares /= shares.sum(axis=1, keepdims=True)
    late_v = np.clip(late.value, 0, None)
    # renormalise away solver round-off so the plan conserves every cohort exactly
    total = batch.sum(axis=(1, 2)) + late_v
    batch /= total[:, None, None]
    late_v /= total
    return Plan(
        policy=spec.name,
        interactive=shares,
        batch=batch,
        late=late_v,
        status=str(problem.status),
        objective_usd=float(problem.value),
        slack_gpu_s=np.clip(slack.value, 0, None),
    )
