"""Metrics per policy (brief, model 7), from a simulation and the hourly site inputs.

All energy, water, cost and carbon totals use the attributed IT energy (the week's arrivals,
see engine.simulator). Facility energy = IT x PUE of that hour. Per-token figures divide by the
week's arrived tokens (the same for every policy).

- bill_usd: electricity at the tariff + water at the local water price (what a bill shows).
- weighted_cost_usd: the planner's cost: electricity + water x stress weight + carbon x carbon
  price (D11). Equals bill_usd plus the water-stress and carbon terms.
- carbon: both bounds of the grid-carbon range (D34); claims use the less favourable one.
- interactive_miss_pct: share of the week's interactive tokens above the latency headroom.
- batch_late_pct: share of the week's batch tokens served after their deadline.
- tokens_per_facility_watt: (tokens per second) per facility watt = tokens per joule.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from heatshift.engine.gpu import GpuModel
from heatshift.engine.inputs import Economics, SiteInputs
from heatshift.engine.simulator import SimResult
from heatshift.engine.workload import Workload

PER_M_OUTPUT = 1e6
PER_B_TOTAL = 1e9


def hourly(sim: SimResult, w: Workload, site: SiteInputs, cooling: pd.DataFrame) -> pd.DataFrame:
    """One row per hour: attributed IT energy and everything derived from it."""
    H, sph = w.n_hours, w.steps_per_hour
    it = sim.it_kwh_attributed.reshape(H, sph).sum(axis=1)
    it_all = sim.it_kwh.reshape(H, sph).sum(axis=1)
    pue = cooling["pue"].to_numpy()
    facility = it * pue
    water_l = it * cooling["wue_l_per_kwh"].to_numpy()
    df = pd.DataFrame(
        {
            "policy": sim.policy,
            "hour": w.hours,
            "in_week": np.arange(H) < w.n_week_hours,
            "temp_c": site.temp_c,
            "rh_pct": site.rh_pct,
            "cooling_mode": cooling["mode"].to_numpy(),
            "pue": pue,
            "wue_l_per_kwh": cooling["wue_l_per_kwh"].to_numpy(),
            "price_usd_per_kwh": site.price_usd_per_kwh,
            "carbon_low_kg_per_kwh": site.carbon_low_kg_per_kwh,
            "carbon_high_kg_per_kwh": site.carbon_high_kg_per_kwh,
            "it_kwh_all": it_all,
            "it_kwh": it,
            "cooling_kwh": it * cooling["cooling_kwh"].to_numpy(),
            "distribution_kwh": it * cooling["distribution_kwh"].to_numpy(),
            "facility_kwh": facility,
            "water_l": water_l,
            "electricity_usd": facility * site.price_usd_per_kwh,
            "water_usd": water_l / 1000.0 * site.water_price_usd_per_m3,
            "carbon_low_kg": facility * site.carbon_low_kg_per_kwh,
            "carbon_high_kg": facility * site.carbon_high_kg_per_kwh,
            "interactive_gpu_s": sim.interactive_gpu_s.reshape(H, sph, -1).sum(axis=(1, 2)),
            "batch_gpu_s": sim.batch_gpu_s.reshape(H, sph, -1).sum(axis=(1, 2)),
        }
    )
    gs = (sim.interactive_gpu_s + sim.batch_gpu_s).reshape(H, sph, -1).sum(axis=1)
    busy = gs.sum(axis=1)
    df["mean_busy_cap_w"] = np.divide(gs @ sim.caps_w, busy, out=np.full(H, np.nan), where=busy > 0)
    return df


def summarise(
    sim: SimResult,
    w: Workload,
    site: SiteInputs,
    cooling: pd.DataFrame,
    econ: Economics,
    gpu: GpuModel,
) -> dict:
    hr = hourly(sim, w, site, cooling)
    t = w.totals()
    output_tokens = t["interactive_output"] + t["batch_output"]
    total_tokens = sum(t.values())
    week = slice(0, sim.n_week_steps)
    week_s = sim.n_week_steps * sim.step_s

    sums = {
        k: float(hr[k].sum())
        for k in (
            "it_kwh",
            "cooling_kwh",
            "distribution_kwh",
            "facility_kwh",
            "water_l",
            "electricity_usd",
            "water_usd",
            "carbon_low_kg",
            "carbon_high_kg",
        )
    }
    stress = econ.stress_weight(site.water_stress_score)
    carbon_kg = sums[f"carbon_{econ.planning_carbon_bound}_kg"]
    m: dict = {"policy": sim.policy, **sums}
    m["bill_usd"] = sums["electricity_usd"] + sums["water_usd"]
    m["weighted_cost_usd"] = (
        sums["electricity_usd"]
        + sums["water_usd"] * stress
        + carbon_kg / 1000.0 * econ.carbon_price_usd_per_t
    )
    for key in ("facility_kwh", "cooling_kwh", "water_l", "bill_usd"):
        m[f"{key}_per_m_output"] = m[key] / output_tokens * PER_M_OUTPUT
        m[f"{key}_per_b_total"] = m[key] / total_tokens * PER_B_TOTAL
    for key in ("carbon_low_kg", "carbon_high_kg"):
        m[f"{key}_per_m_output"] = m[key] / output_tokens * PER_M_OUTPUT
        m[f"{key}_per_b_total"] = m[key] / total_tokens * PER_B_TOTAL
    m["tokens_per_facility_watt"] = total_tokens / (m["facility_kwh"] * 3.6e6)
    m["avg_pue"] = m["facility_kwh"] / m["it_kwh"]

    step_h = sim.step_s / 3600.0
    pue_step = np.repeat(cooling["pue"].to_numpy(), w.steps_per_hour)
    m["peak_facility_kw"] = float((sim.it_kwh[week] / step_h * pue_step[week]).max())
    m["peak_it_kw"] = float((sim.it_kwh[week] / step_h).max())

    i_arr = sim.interactive_arrived[week].sum()
    m["interactive_miss_pct"] = 100.0 * sim.interactive_missed[week].sum() / i_arr if i_arr else 0.0
    b_arr = sim.batch_arrived.sum()
    m["batch_late_pct"] = 100.0 * sim.batch_late.sum() / b_arr if b_arr else 0.0
    m["unserved_tokens"] = sim.unserved_interactive + sim.unserved_batch

    busy = sim.busy_gpu_s[week].sum()
    gs_cap = (sim.interactive_gpu_s + sim.batch_gpu_s)[week].sum(axis=0)
    m["utilisation_pct"] = 100.0 * busy / (sim.n_gpus * week_s)
    m["mean_busy_cap_w"] = float(gs_cap @ sim.caps_w / busy) if busy else float("nan")
    m["busy_share_at_max_cap_pct"] = 100.0 * gs_cap[-1] / busy if busy else float("nan")
    m["output_tokens"] = output_tokens
    m["total_tokens"] = total_tokens
    m["gpu_profile_id"] = gpu.profile_id
    m["gpu_profile_source"] = gpu.source
    m["gpu_profile_is_synthetic"] = gpu.is_synthetic
    m["batch_labels_are_synthetic"] = w.labels_are_synthetic
    m["simulated"] = True
    return m
