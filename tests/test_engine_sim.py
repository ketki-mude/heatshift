"""Planner, policies, simulator and metrics on a small synthetic case (no data needed).

Every check is a conservation, capacity or accounting rule. None asserts which policy wins.
"""

from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from heatshift import config
from heatshift.engine import cooling, metrics, planner, policies, simulator
from heatshift.engine import gpu as gpu_mod
from heatshift.engine import workload as wl
from heatshift.engine.inputs import (
    Economics,
    SiteInputs,
    cost_per_it_kwh,
    weighted_water_usd_per_l,
)
from heatshift.ingestion.gpu_profile import placeholder_profile

N_GPUS, U_MAX, STEP_S, SPH = 4, 0.85, 300, 12
WEEK_H, LOOK_H, DEADLINE_H = 12, 6, 6
SETTINGS = planner.PlannerSettings(
    n_gpus=N_GPUS,
    max_interactive_utilisation=U_MAX,
    headroom_penalty=1.0,
    late_penalty=0.1,
    delay_penalty=0.001,
)
TOL = 1e-6


def gpu_model(tpot_target_s=0.015):
    # 15 ms TPOT: no batch size meets it at 150 W or 200 W on the placeholder curves, so those
    # caps are barred from interactive traffic and that path is exercised too.
    return gpu_mod.build_gpu_model(
        placeholder_profile(config.load("gpu_placeholder")),
        ttft_target_s=2.0,
        tpot_target_s=tpot_target_s,
        host_busy_w=267,
        host_idle_w=96,  # idle below busy, as in the config (D52)
    )


def make_workload(ip, io, bp, bo, deadline_h=DEADLINE_H, week_h=WEEK_H):
    week_tokens = ip[: week_h * SPH].sum() + io[: week_h * SPH].sum() + bp.sum() + bo.sum()
    return wl.Workload(
        start=pd.Timestamp("2024-07-15"),
        step_s=STEP_S,
        n_steps=len(ip),
        n_week_steps=week_h * SPH,
        interactive_prompt=np.asarray(ip, float),
        interactive_output=np.asarray(io, float),
        batch_prompt=np.asarray(bp, float),
        batch_output=np.asarray(bo, float),
        deadline_h=deadline_h,
        batch_share_target=0.3,
        batch_share=float((bp.sum() + bo.sum()) / week_tokens) if week_tokens else 0.0,
    )


def synthetic_workload(seed=0):
    s = (WEEK_H + LOOK_H) * SPH
    rng = np.random.default_rng(seed)
    t = np.arange(s)
    shape = 1 + 0.6 * np.sin(2 * np.pi * t / (8 * SPH)) + rng.uniform(0, 0.4, s)
    bp = np.where(t < WEEK_H * SPH, rng.uniform(0, 2, s) * 1500, 0.0)
    bo = np.where(t < WEEK_H * SPH, rng.uniform(0, 2, s) * 300, 0.0)
    quiet = rng.random(s) < 0.3  # some steps with no batch arrivals
    bp[quiet], bo[quiet] = 0.0, 0.0
    return make_workload(2000 * shape, 400 * shape, bp, bo)


def synthetic_site(hours):
    h = np.arange(len(hours))
    return SiteInputs(
        site_id="synthetic",
        name="Synthetic test site",
        hours=hours,
        temp_c=27 + 12 * np.sin(2 * np.pi * h / 18),
        rh_pct=40 + 25 * np.cos(2 * np.pi * h / 18),
        price_usd_per_kwh=0.08 + 0.06 * np.sin(2 * np.pi * (h - 3) / 12),
        carbon_low_kg_per_kwh=np.full(len(h), 0.30),
        carbon_high_kg_per_kwh=np.full(len(h), 0.40),
        water_price_usd_per_m3=2.0,
        water_stress_score=3.0,
        water_stress_label="synthetic",
    )


ECON = Economics(
    carbon_price_usd_per_t=190.0,
    stress_weight_offset=1.0,
    stress_weight_slope=1.0,
    planning_carbon_bound="high",
)


@pytest.fixture(scope="module")
def case():
    g = gpu_model()
    w = wl.scale_load(synthetic_workload(), g, N_GPUS, 0.8, "peak", U_MAX)
    site = synthetic_site(w.hours)
    cool = cooling.hourly_cooling(
        site.temp_c,
        site.rh_pct,
        cooling.CoolingParams.from_config(config.load("cooling")),
        price_usd_per_kwh=site.price_usd_per_kwh,
        water_usd_per_l=weighted_water_usd_per_l(site, ECON),
    )
    cost = cost_per_it_kwh(site, cool["pue"].to_numpy(), cool["wue_l_per_kwh"].to_numpy(), ECON)
    pi = planner.plan_inputs(w, g, N_GPUS)
    plans = policies.plan_all(pi, g, cost, SETTINGS)
    sims = {k: simulator.simulate(w, g, p, N_GPUS, U_MAX) for k, p in plans.items()}
    return SimpleNamespace(
        gpu=g, w=w, site=site, cool=cool, cost=cost, pi=pi, plans=plans, sims=sims
    )


def test_the_fixture_bars_low_caps_from_interactive(case):
    assert list(case.gpu.interactive_allowed) == [False, False, True, True, True, True]


# --------------------------------------------------------------------- simulator rules


@pytest.mark.parametrize("policy", policies.POLICIES)
def test_tokens_are_conserved(case, policy):
    sim, w = case.sims[policy], case.w
    assert sim.interactive_arrived.sum() == pytest.approx(
        w.interactive_prompt.sum() + w.interactive_output.sum()
    )
    assert sim.batch_arrived.sum() == pytest.approx(w.batch_prompt.sum() + w.batch_output.sum())
    assert sim.interactive_served.sum() + sim.unserved_interactive == pytest.approx(
        sim.interactive_arrived.sum(), rel=1e-9
    )
    assert sim.batch_served.sum() + sim.unserved_batch == pytest.approx(
        sim.batch_arrived.sum(), rel=1e-9
    )
    assert (sim.batch_served_output <= sim.batch_served + TOL).all()
    assert (sim.interactive_served_output <= sim.interactive_served + TOL).all()


@pytest.mark.parametrize("policy", policies.POLICIES)
def test_gpu_seconds_never_exceed_capacity(case, policy):
    sim = case.sims[policy]
    assert (sim.interactive_gpu_s >= -TOL).all() and (sim.batch_gpu_s >= -TOL).all()
    assert (sim.busy_gpu_s <= sim.capacity_gpu_s * (1 + 1e-12)).all()


@pytest.mark.parametrize("policy", policies.POLICIES)
def test_batch_work_is_never_served_before_it_arrives(case, policy):
    sim = case.sims[policy]
    assert (np.cumsum(sim.batch_served) <= np.cumsum(sim.batch_arrived) + TOL).all()


@pytest.mark.parametrize("policy", policies.POLICIES)
def test_disallowed_caps_never_serve_interactive_traffic(case, policy):
    barred = ~case.gpu.interactive_allowed
    assert (case.plans[policy].interactive[:, barred] == 0).all()
    assert (case.sims[policy].interactive_gpu_s[:, barred] == 0).all()


@pytest.mark.parametrize("policy", policies.POLICIES)
def test_it_energy_adds_up(case, policy):
    sim, g = case.sims[policy], case.gpu
    p_idle = g.idle_server_w
    p_int = np.nan_to_num(g.rates("interactive")["busy_server_w"], nan=p_idle)
    p_bat = g.rates("batch")["busy_server_w"]
    # IT energy above an idle fleet = busy GPU-seconds x (busy - idle) server watts
    above_idle_j = sim.interactive_gpu_s @ (p_int - p_idle) + sim.batch_gpu_s @ (p_bat - p_idle)
    fleet_idle_j = sim.capacity_gpu_s * p_idle
    assert np.allclose(sim.it_kwh * planner.J_PER_KWH, fleet_idle_j + above_idle_j)
    week = slice(0, sim.n_week_steps)
    look = slice(sim.n_week_steps, None)
    assert np.allclose(sim.it_kwh_attributed[week], sim.it_kwh[week])
    assert np.allclose(
        sim.it_kwh_attributed[look] * planner.J_PER_KWH,
        sim.batch_gpu_s[look] @ (p_bat - p_idle),
    )


def test_an_idle_fleet_draws_idle_power_only():
    g = gpu_model()
    z = np.zeros((WEEK_H + LOOK_H) * SPH)
    w = make_workload(z, z, z, z)
    sim = simulator.simulate(w, g, baseline_plan(w, g), N_GPUS, U_MAX)
    assert np.allclose(sim.it_kwh, N_GPUS * STEP_S * g.idle_server_w / planner.J_PER_KWH)
    assert sim.busy_gpu_s.sum() == 0


def baseline_plan(w, g, late=None):
    """Hand-built plan: everything at the highest cap, batch work in its arrival hour."""
    a, h, c = w.n_week_hours, w.n_hours, g.n_caps
    interactive = np.zeros((h, c))
    interactive[:, -1] = 1.0
    batch = np.zeros((a, h, c))
    batch[np.arange(a), np.arange(a), -1] = 1.0
    late_v = np.zeros(a)
    if late is not None:
        batch[late] = 0.0
        late_v[late] = 1.0
    return planner.Plan("hand", interactive, batch, late_v, "hand-built")


def test_overload_carries_a_backlog_and_counts_misses_above_the_headroom():
    g = gpu_model()
    s = (WEEK_H + LOOK_H) * SPH
    z = np.zeros(s)
    # one step whose interactive demand at the highest cap is 1.5 x the fleet's capacity
    top = g.gpu_seconds(1.0, 1.0, "interactive")[-1]  # GPU-seconds per (1 prompt + 1 output)
    k = 1.5 * N_GPUS * STEP_S / top
    ip = z.copy()
    ip[5] = k
    w = make_workload(ip, ip.copy(), z, z)
    sim = simulator.simulate(w, g, baseline_plan(w, g), N_GPUS, U_MAX)
    arrived = 2 * k
    assert sim.interactive_served[5] == pytest.approx(arrived / 1.5)
    assert sim.interactive_missed[5] == pytest.approx(arrived * (1 - U_MAX / 1.5))
    assert sim.interactive_served[6] == pytest.approx(arrived * (1 - 1 / 1.5))  # the backlog
    assert sim.unserved_interactive == pytest.approx(0, abs=TOL)
    assert sim.busy_gpu_s[5] == pytest.approx(sim.capacity_gpu_s)


def test_late_work_is_released_at_the_deadline_at_the_highest_cap():
    g = gpu_model()
    s = (WEEK_H + LOOK_H) * SPH
    z = np.zeros(s)
    bp = z.copy()
    bp[0] = 50_000.0
    w = make_workload(z, z, bp, bp * 0.2)
    sim = simulator.simulate(w, g, baseline_plan(w, g, late=0), N_GPUS, U_MAX)
    release = DEADLINE_H * SPH
    assert sim.batch_served[:release].sum() == 0
    assert sim.batch_late.sum() == pytest.approx(60_000.0)
    assert sim.batch_late.sum() == pytest.approx(sim.batch_served.sum())
    assert (sim.batch_gpu_s[:, :-1] == 0).all()


# ---------------------------------------------------------------------- planner rules


@pytest.mark.parametrize("policy", policies.POLICIES)
def test_plans_are_complete_and_respect_deadline_windows(case, policy):
    plan, pi = case.plans[policy], case.pi
    assert np.allclose(plan.interactive.sum(axis=1), 1.0)
    assert np.allclose(plan.batch.sum(axis=(1, 2)) + plan.late, 1.0)
    a = np.arange(pi.n_cohorts)[:, None]
    t = np.arange(pi.n_hours)[None, :]
    outside = (t < a) | (t >= a + pi.deadline_h)
    assert (plan.batch.sum(axis=2)[outside] == 0).all()


@pytest.mark.parametrize("policy", ["baseline", "shift_only"])
def test_full_power_policies_use_only_the_highest_cap(case, policy):
    plan, sim = case.plans[policy], case.sims[policy]
    assert (plan.interactive[:, :-1] == 0).all() and (plan.batch[..., :-1] == 0).all()
    assert (sim.interactive_gpu_s[:, :-1] == 0).all() and (sim.batch_gpu_s[:, :-1] == 0).all()


@pytest.mark.parametrize("policy", ["baseline", "cap_only", "shift_only", "joint"])
def test_planned_hours_respect_capacity_and_headroom_up_to_the_slack(case, policy):
    plan, pi = case.plans[policy], case.pi
    reserve = (plan.interactive * pi.g_int_peak).sum(axis=1) / U_MAX
    batch_gs = (plan.batch * pi.g_batch[:, None, :]).sum(axis=(0, 2))
    assert (reserve + batch_gs <= N_GPUS * 3600 + plan.slack_gpu_s + 1e-3).all()


def test_joint_objective_is_no_worse_than_any_restriction_of_it(case):
    # A property of the LP, not of the simulation: joint's feasible set contains the others'
    # and its objective has no extra terms, so its optimum can only be lower or equal.
    joint = case.plans["joint"].objective_usd
    for name in ("baseline", "cap_only", "shift_only"):
        assert joint <= case.plans[name].objective_usd + 1e-6


def test_stacked_takes_timing_from_shift_only_and_caps_from_cap_only(case):
    st, sh, co = (case.plans[k] for k in ("stacked", "shift_only", "cap_only"))
    assert np.allclose(st.batch.sum(axis=2), sh.batch.sum(axis=2))
    assert np.allclose(st.late, sh.late)
    assert np.allclose(st.interactive, co.interactive)
    weights = (co.batch * case.pi.g_batch_ref[:, None, None]).sum(axis=0)  # (H, C)
    st_mix = st.batch.sum(axis=0)
    for t in range(case.pi.n_hours):
        if weights[t].sum() > 1e-9 and st_mix[t].sum() > 1e-9:
            assert np.allclose(st_mix[t] / st_mix[t].sum(), weights[t] / weights[t].sum())


def test_a_plan_must_conserve_shares():
    with pytest.raises(ValueError, match="sum to 1"):
        planner.Plan("bad", np.full((2, 2), 0.4), np.zeros((1, 2, 2)), np.ones(1), "x")
    with pytest.raises(ValueError, match="fully planned"):
        planner.Plan("bad", np.full((2, 2), 0.5), np.zeros((1, 2, 2)), np.full(1, 0.5), "x")


def test_penalties_must_rank_headroom_above_late():
    with pytest.raises(ValueError, match="headroom > late"):
        replace(SETTINGS, late_penalty=2.0)


# ---------------------------------------------------------------------- metrics rules


@pytest.mark.parametrize("policy", policies.POLICIES)
def test_facility_energy_water_and_cost_add_up(case, policy):
    sim, w, site, cool = case.sims[policy], case.w, case.site, case.cool
    hr = metrics.hourly(sim, w, site, cool)
    assert np.allclose(
        hr["facility_kwh"], hr["it_kwh"] + hr["cooling_kwh"] + hr["distribution_kwh"]
    )
    assert np.allclose(hr["it_kwh"], w.per_hour(sim.it_kwh_attributed))
    assert np.allclose(hr["water_l"], hr["it_kwh"] * cool["wue_l_per_kwh"])

    m = metrics.summarise(sim, w, site, cool, ECON, case.gpu)
    for key in ("it_kwh", "cooling_kwh", "facility_kwh", "water_l"):
        assert m[key] == pytest.approx(hr[key].sum())
    assert m["facility_kwh"] == pytest.approx(
        m["it_kwh"] + m["cooling_kwh"] + m["distribution_kwh"]
    )
    assert cool["pue"].min() - TOL <= m["avg_pue"] <= cool["pue"].max() + TOL
    assert m["bill_usd"] == pytest.approx(m["electricity_usd"] + m["water_usd"])
    # the planner's hourly cost per IT kWh and the metrics' weighted cost are the same money
    assert m["weighted_cost_usd"] == pytest.approx((hr["it_kwh"] * case.cost).sum())
    assert m["simulated"] and m["gpu_profile_is_synthetic"] and m["batch_labels_are_synthetic"]


def test_weighted_cost_equals_the_bill_without_carbon_price_or_water_stress(case):
    sim = case.sims["joint"]
    site = replace(case.site, water_stress_score=0.0)
    econ = replace(ECON, carbon_price_usd_per_t=0.0)
    m = metrics.summarise(sim, case.w, site, case.cool, econ, case.gpu)
    assert m["weighted_cost_usd"] == pytest.approx(m["bill_usd"])


def test_baseline_summary_reports_every_busy_second_at_the_highest_cap(case):
    m = metrics.summarise(case.sims["baseline"], case.w, case.site, case.cool, ECON, case.gpu)
    assert m["mean_busy_cap_w"] == pytest.approx(case.gpu.caps_w[-1])
    assert m["busy_share_at_max_cap_pct"] == pytest.approx(100.0)
