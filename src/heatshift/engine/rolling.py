"""Rolling-horizon planning (Phase 5, D55): re-plan every hour, carry out that hour only.

At the start of hour tau the planner solves the same linear program as engine.planner, but over
the window [tau, tau + W) and from the current state:

- batch cohorts that have arrived and are not yet released (their remaining fraction r, with
  their real size), the cohort arriving now and the next W - D cohorts (forecast sizes);
- interactive demand, its busiest step and the planning cost per IT kWh from forecasts;
- work already released but not yet served (and work released late at its deadline) as a
  fixed load on the first hour.

Only hour tau's decisions are carried out (engine.simulator.Stepper) with the real traffic and
weather; then the clock moves on and the planner solves again. Work a plan leaves "late" stays
unreleased and is released at its deadline at the highest cap, as in the full-horizon run.

The LP is built directly for HiGHS (highspy) so that the 192 hourly solves per policy are fast.
Same variables, constraints, costs and penalties as engine.planner (tested against it).
"""

from __future__ import annotations

from dataclasses import dataclass, replace

import highspy
import numpy as np

from heatshift.engine.gpu import GpuModel
from heatshift.engine.planner import Plan, PlanInputs, PlannerSettings, PolicySpec
from heatshift.engine.policies import specs, stack
from heatshift.engine.simulator import SimResult, Stepper, simulate
from heatshift.engine.workload import Workload

ROLLING_POLICIES = ("cap_only", "shift_only", "stacked", "joint")  # baseline needs no plan


@dataclass(frozen=True)
class Forecasts:
    """What the planner believes at each decision hour tau about hour tau + L, L < window.

    Arrays are (H, W[, C]); entries with tau + L >= H are never read.
    """

    label: str
    kappa: np.ndarray  # (H, W) planning cost, USD per IT kWh
    g_int: np.ndarray  # (H, W, C) interactive GPU-seconds in the hour, per cap
    g_int_peak: np.ndarray  # (H, W, C) steps-per-hour x busiest step's GPU-seconds
    g_batch: np.ndarray  # (H, W, C) GPU-seconds of the batch cohort arriving in hour tau + L

    @property
    def window(self) -> int:
        return self.kappa.shape[1]


@dataclass(frozen=True)
class Cohort:
    arrival: int  # absolute arrival hour
    remaining: float  # fraction of the cohort not yet released
    g_batch: np.ndarray  # (C,) GPU-seconds of the whole cohort per cap
    start: int  # first window offset it may run in
    end: int  # window offset of its deadline (exclusive)


@dataclass(frozen=True)
class WindowSolution:
    y: np.ndarray  # (W, C)
    x: np.ndarray  # (J, W, C)
    late: np.ndarray  # (J,)
    status: str
    objective_usd: float


def solve_window(
    kappa: np.ndarray,
    g_int: np.ndarray,
    g_int_peak: np.ndarray,
    fixed_gs: np.ndarray,
    cohorts: list[Cohort],
    first_hour: int,
    pi: PlanInputs,
    spec: PolicySpec,
    settings: PlannerSettings,
) -> WindowSolution:
    """The planner's LP over one window (engine.planner for the notation).

    first_hour is the absolute hour of window offset 0 (for the delay penalty).
    """
    W, C = g_int.shape
    J = len(cohorts)
    allowed_int = spec.interactive_caps & pi.allowed_int
    if not allowed_int.any() or not spec.batch_caps.any():
        raise ValueError(f"{spec.name}: no cap allowed")
    g_int = np.nan_to_num(g_int)
    g_peak = np.nan_to_num(g_int_peak)
    e_int, e_bat = np.nan_to_num(pi.e_int), np.nan_to_num(pi.e_batch)
    u = settings.max_interactive_utilisation

    # columns: y (W*C) | x (sum of window lengths * C) | late (J) | slack (W)
    ky, cy = np.divmod(np.arange(W * C), C)
    xj, xk, xc = [], [], []
    for j, co in enumerate(cohorts):
        ks = np.arange(co.start, min(co.end, W))
        xj.append(np.full(len(ks) * C, j))
        xk.append(np.repeat(ks, C))
        xc.append(np.tile(np.arange(C), len(ks)))
    xj = np.concatenate(xj) if J else np.zeros(0, int)
    xk = np.concatenate(xk) if J else np.zeros(0, int)
    xc = np.concatenate(xc) if J else np.zeros(0, int)
    n_y, n_x = W * C, len(xj)
    n_col = n_y + n_x + J + W
    gb = np.array([co.g_batch for co in cohorts]).reshape(J, C)
    g_ref = gb[:, -1] if J else np.zeros(0)
    arrival = np.array([co.arrival for co in cohorts], dtype=float)
    remaining = np.array([co.remaining for co in cohorts], dtype=float)

    cost = np.zeros(n_col)
    cost[:n_y] = kappa[ky] * g_int[ky, cy] * e_int[cy]
    x_gs = gb[xj, xc] if n_x else np.zeros(0)
    cost[n_y : n_y + n_x] = kappa[xk] * x_gs * e_bat[xc]
    if not spec.shift and n_x:
        cost[n_y : n_y + n_x] += (
            settings.delay_penalty * (first_hour + xk - arrival[xj]) * g_ref[xj]
        )
    cost[n_y + n_x : n_y + n_x + J] = settings.late_penalty * g_ref
    cost[n_y + n_x + J :] = settings.headroom_penalty

    lower = np.zeros(n_col)
    upper = np.full(n_col, highspy.kHighsInf)
    upper[:n_y] = np.where(allowed_int[cy], 1.0, 0.0)
    upper[n_y : n_y + n_x] = np.where(spec.batch_caps[xc], highspy.kHighsInf, 0.0)

    # rows: shares sum to 1 (W) | cohort conservation (J) | capacity (W)
    r_share, r_co, r_cap = 0, W, W + J
    rows = [
        np.stack([r_share + ky, r_cap + ky], axis=1),  # y columns
        np.stack([r_co + xj, r_cap + xk], axis=1),  # x columns
    ]
    vals = [
        np.stack([np.ones(n_y), g_peak[ky, cy] / u], axis=1),
        np.stack([np.ones(n_x), x_gs], axis=1),
    ]
    idx = np.concatenate(
        [rows[0].ravel(), rows[1].ravel(), r_co + np.arange(J), r_cap + np.arange(W)]
    )
    val = np.concatenate([vals[0].ravel(), vals[1].ravel(), np.ones(J), -np.ones(W)])
    counts = np.concatenate([np.full(n_y + n_x, 2), np.ones(J + W, dtype=int)])
    start = np.concatenate([[0], np.cumsum(counts)])

    row_lo = np.concatenate([np.ones(W), remaining, np.full(W, -highspy.kHighsInf)])
    row_hi = np.concatenate([np.ones(W), remaining, settings.n_gpus * 3600.0 - fixed_gs])

    lp = highspy.HighsLp()
    lp.num_col_, lp.num_row_ = n_col, 2 * W + J
    lp.col_cost_, lp.col_lower_, lp.col_upper_ = cost, lower, upper
    lp.row_lower_, lp.row_upper_ = row_lo, row_hi
    lp.a_matrix_.format_ = highspy.MatrixFormat.kColwise
    lp.a_matrix_.start_ = start.astype(np.int32)
    lp.a_matrix_.index_ = idx.astype(np.int32)
    lp.a_matrix_.value_ = val.astype(float)
    h = highspy.Highs()
    h.setOptionValue("output_flag", False)
    h.passModel(lp)
    h.run()
    status = h.modelStatusToString(h.getModelStatus())
    if status != "Optimal":
        raise RuntimeError(f"{spec.name}: window planner status {status}")
    v = np.asarray(h.getSolution().col_value)
    y = np.clip(v[:n_y].reshape(W, C), 0, None)
    y /= y.sum(axis=1, keepdims=True)
    x = np.zeros((J, W, C))
    x[xj, xk, xc] = np.clip(v[n_y : n_y + n_x], 0, None)
    late = np.clip(v[n_y + n_x : n_y + n_x + J], 0, None)
    return WindowSolution(y, x, late, "optimal", float(h.getInfo().objective_function_value))


def perfect_forecasts(w: Workload, gpu: GpuModel, kappa: np.ndarray, window: int) -> Forecasts:
    """The truth, arranged as forecasts (the rolling planner with a perfect forecast)."""
    from heatshift.engine.planner import plan_inputs

    pi = plan_inputs(w, gpu, 1)
    H, C = w.n_hours, gpu.n_caps
    gb = np.zeros((H, C))
    gb[: pi.n_cohorts] = pi.g_batch
    return from_hourly("perfect", kappa_rows(kappa, window), pi.g_int, pi.g_int_peak, gb, window)


def with_peak_margin(fc: Forecasts, margin: float) -> Forecasts:
    """Plan headroom for (1 + margin) x the forecast busiest step (D63): a safety margin for
    traffic forecasts that miss peaks. Nothing else in the forecast changes."""
    if not margin >= 0:
        raise ValueError("the peak margin must be >= 0")
    return replace(fc, g_int_peak=fc.g_int_peak * (1.0 + margin))


def kappa_rows(kappa: np.ndarray, window: int) -> np.ndarray:
    """(H,) truth -> (H, W): row tau holds hours tau .. tau + W - 1 (zero past the horizon)."""
    H = len(kappa)
    out = np.zeros((H, window))
    for L in range(window):
        out[: max(0, H - L), L] = kappa[L:]
    return out


def from_hourly(
    label: str,
    kappa_hw: np.ndarray,
    g_int: np.ndarray,
    g_int_peak: np.ndarray,
    g_batch: np.ndarray,
    window: int,
) -> Forecasts:
    """Forecasts that are the same at every decision hour (the truth, or one fixed forecast)."""
    H, C = g_int.shape

    def rows(a: np.ndarray) -> np.ndarray:
        out = np.zeros((H, window, C))
        for L in range(window):
            out[: max(0, H - L), L] = a[L:]
        return out

    return Forecasts(label, kappa_hw, rows(g_int), rows(g_int_peak), rows(g_batch))


def run_policy(
    name: str,
    w: Workload,
    gpu: GpuModel,
    pi: PlanInputs,
    fc: Forecasts,
    settings: PlannerSettings,
) -> tuple[SimResult, Plan]:
    """Re-plan every hour with `fc` and simulate the real week (one planned policy).

    Returns the simulation and the plan as carried out (each hour's decisions, as fractions of
    the real cohorts), which `run_all` uses to build the stacked policy.
    """
    if name not in specs(gpu):
        raise ValueError(f"{name}: not a planned policy")
    H, A, C, D = w.n_hours, w.n_week_hours, gpu.n_caps, w.deadline_h
    top = gpu.max_cap_index
    spec = specs(gpu)[name]
    st = Stepper(w, gpu, settings.n_gpus, settings.max_interactive_utilisation)
    remaining = np.ones(A)
    interactive, batch, late_all = np.zeros((H, C)), np.zeros((A, H, C)), np.zeros(A)
    for tau in range(H):
        late = np.zeros(A)
        a_dead = tau - D
        if 0 <= a_dead < A:
            late[a_dead], remaining[a_dead] = remaining[a_dead], 0.0
            late_all[a_dead] = late[a_dead]
        W = min(fc.window, H - tau)
        cohorts: list[Cohort] = []
        for a in range(max(0, tau - D + 1), min(tau, A)):
            if remaining[a] > 1e-12:
                cohorts.append(Cohort(a, remaining[a], st.g_batch[a], 0, a + D - tau))
        for L in range(0, W - D + 1):
            a = tau + L
            if a < A:
                cohorts.append(Cohort(a, remaining[a], fc.g_batch[tau, L], L, L + D))
        fixed = np.zeros(W)
        fixed[0] = st.backlog_gpu_s + float(late @ st.g_batch[:, top])
        sol = solve_window(
            fc.kappa[tau, :W],
            fc.g_int[tau, :W],
            fc.g_int_peak[tau, :W],
            fixed,
            cohorts,
            tau,
            pi,
            spec,
            settings,
        )
        release, own = np.zeros((A, C)), None
        for j, co in enumerate(cohorts):
            amount = sol.x[j, 0, :]
            total = amount.sum()
            if total > remaining[co.arrival]:  # solver round-off
                amount = amount * remaining[co.arrival] / total
                total = remaining[co.arrival]
            if total <= 0:
                continue
            remaining[co.arrival] -= total
            batch[co.arrival, tau] = amount
            if co.arrival == tau:
                own = amount
            else:
                release[co.arrival] = amount
        interactive[tau] = sol.y[0]
        st.hour(tau, sol.y[0], release, own, late)
    plan = Plan(name, interactive, batch, late_all, status="rolling")
    return st.result(name), plan


def run_all(
    w: Workload, gpu: GpuModel, pi: PlanInputs, fc: Forecasts, settings: PlannerSettings
) -> dict[str, SimResult]:
    """Every planned policy re-planned hourly; stacked combines what the rolling cap_only and
    shift_only controllers actually did, each on its own trajectory (as engine.policies.stack
    combines the two full-week plans: neither controller knows about the other)."""
    sims, plans = {}, {}
    for name in ("cap_only", "shift_only", "joint"):
        sims[name], plans[name] = run_policy(name, w, gpu, pi, fc, settings)
    stacked = stack(plans["shift_only"], plans["cap_only"], pi.g_batch_ref)
    sims["stacked"] = simulate(
        w, gpu, stacked, settings.n_gpus, settings.max_interactive_utilisation
    )
    return sims
