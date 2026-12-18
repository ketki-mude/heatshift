"""The five policies compared on the same traces (brief, model 6).

- baseline:   every GPU at its highest cap; batch work runs as soon as capacity allows.
- cap_only:   the planner picks power caps; batch work still runs as soon as possible.
- shift_only: highest cap; the planner moves batch work within its deadline window.
- stacked:    both knobs, built separately. The shift plan comes from shift_only (which
              assumes full power). The caps come from cap_only (which assumes work runs as soon
              as it arrives). Neither knows about the other, so batch work packed into hours
              where the cap controller lowered power can run late.
- joint:      one planner chooses caps and timing together (HeatShift).

Every policy except stacked is one planner run with different allowed choices.
"""

from __future__ import annotations

import numpy as np

from heatshift.engine.gpu import GpuModel
from heatshift.engine.planner import Plan, PlanInputs, PlannerSettings, PolicySpec, solve

POLICIES = ("baseline", "cap_only", "shift_only", "stacked", "joint")


def specs(gpu: GpuModel) -> dict[str, PolicySpec]:
    top = np.zeros(gpu.n_caps, dtype=bool)
    top[gpu.max_cap_index] = True
    every = np.ones(gpu.n_caps, dtype=bool)
    return {
        "baseline": PolicySpec("baseline", top, top, shift=False),
        "cap_only": PolicySpec("cap_only", every, every, shift=False),
        "shift_only": PolicySpec("shift_only", top, top, shift=True),
        "joint": PolicySpec("joint", every, every, shift=True),
    }


def stack(shift_plan: Plan, cap_plan: Plan, g_batch_ref: np.ndarray) -> Plan:
    """Shift plan's timing with the cap plan's caps, hour by hour.

    Batch work in hour t gets cap_plan's batch cap mix for that hour (weighted by work), or its
    interactive cap mix when cap_plan ran no batch work that hour.
    """
    weights = cap_plan.batch * g_batch_ref[:, None, None]  # (A, H, C)
    mix = weights.sum(axis=0)  # (H, C)
    total = mix.sum(axis=1, keepdims=True)
    mix = np.where(total > 1e-12, mix / np.where(total > 0, total, 1.0), cap_plan.interactive)
    timing = shift_plan.batch.sum(axis=2)  # (A, H): fraction of cohort a in hour t
    return Plan(
        policy="stacked",
        interactive=cap_plan.interactive,
        batch=timing[:, :, None] * mix[None, :, :],
        late=shift_plan.late,
        status=f"composed({shift_plan.status}, {cap_plan.status})",
    )


def plan_all(
    pi: PlanInputs,
    gpu: GpuModel,
    cost_per_it_kwh: np.ndarray,
    settings: PlannerSettings,
    policies: tuple[str, ...] = POLICIES,
) -> dict[str, Plan]:
    unknown = set(policies) - set(POLICIES)
    if unknown:
        raise ValueError(f"unknown policies {sorted(unknown)}")
    sp = specs(gpu)
    needed = set(policies) | ({"shift_only", "cap_only"} if "stacked" in policies else set())
    plans = {name: solve(pi, cost_per_it_kwh, sp[name], settings) for name in sp if name in needed}
    if "stacked" in policies:
        plans["stacked"] = stack(plans["shift_only"], plans["cap_only"], pi.g_batch_ref)
    return {name: plans[name] for name in policies}
