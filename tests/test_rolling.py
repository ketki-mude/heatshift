"""Rolling-horizon planner and forecasts (Phase 5) on small synthetic cases (no data needed).

Checks are equivalence with the full-horizon planner, conservation, capacity and the rule that
a forecast only uses what was known at the decision hour. None asserts which policy wins.
"""

from dataclasses import replace

import numpy as np
import pandas as pd
import pytest
from test_engine_sim import N_GPUS, SETTINGS, TOL, U_MAX, case  # noqa: F401  (fixture)

from heatshift import config
from heatshift.engine import planner, policies, rolling, simulator
from heatshift.forecasting import site as site_fc
from heatshift.forecasting import traffic
from heatshift.ingestion import validate
from heatshift.ingestion.weather_forecast import hourly_variables, parse_previous_runs

WINDOW = 12  # synthetic deadline is 6 h


# ------------------------------------------------------------------ the window LP


@pytest.mark.parametrize("name", ["baseline", "cap_only", "shift_only", "joint"])
def test_window_lp_over_the_whole_horizon_matches_the_planner(case, name):  # noqa: F811
    pi, spec = case.pi, policies.specs(case.gpu)[name]
    full = planner.solve(pi, case.cost, spec, SETTINGS)
    cohorts = [
        rolling.Cohort(a, 1.0, pi.g_batch[a], a, a + pi.deadline_h) for a in range(pi.n_cohorts)
    ]
    sol = rolling.solve_window(
        case.cost, pi.g_int, pi.g_int_peak, np.zeros(pi.n_hours), cohorts, 0, pi, spec, SETTINGS
    )
    constant = case.cost.sum() * pi.idle_kwh_per_hour  # idle power: in the planner, not here
    assert sol.objective_usd == pytest.approx(full.objective_usd - constant, rel=1e-6, abs=1e-6)
    assert np.allclose(sol.y.sum(axis=1), 1.0)
    assert np.allclose(sol.x.sum(axis=(1, 2)) + sol.late, 1.0, atol=1e-6)


def test_window_lp_keeps_work_inside_each_cohort_window(case):  # noqa: F811
    pi = case.pi
    spec = policies.specs(case.gpu)["joint"]
    cohorts = [
        rolling.Cohort(0, 0.5, pi.g_batch[0], 2, 5),
        rolling.Cohort(3, 1.0, pi.g_batch[3], 3, 9),
    ]
    W = 10
    sol = rolling.solve_window(
        case.cost[:W], pi.g_int[:W], pi.g_int_peak[:W], np.zeros(W), cohorts, 0, pi, spec, SETTINGS
    )
    for j, co in enumerate(cohorts):
        outside = np.ones(W, bool)
        outside[co.start : co.end] = False
        assert np.allclose(sol.x[j][outside], 0.0)
        assert sol.x[j].sum() + sol.late[j] == pytest.approx(co.remaining, abs=1e-6)


# ------------------------------------------------------------------ rolling runs


@pytest.fixture(scope="module")
def rolled(case):  # noqa: F811
    fc = rolling.perfect_forecasts(case.w, case.gpu, case.cost, WINDOW)
    return rolling.run_all(case.w, case.gpu, case.pi, fc, SETTINGS)


def _wrong(fc: rolling.Forecasts, k_int: float, k_batch: float) -> rolling.Forecasts:
    return replace(
        fc, g_int=fc.g_int * k_int, g_int_peak=fc.g_int_peak * k_int, g_batch=fc.g_batch * k_batch
    )


@pytest.fixture(scope="module", params=[(0.5, 2.0), (2.0, 0.3)], ids=["low-int", "high-int"])
def rolled_wrong(case, request):  # noqa: F811
    fc = _wrong(rolling.perfect_forecasts(case.w, case.gpu, case.cost, WINDOW), *request.param)
    return rolling.run_all(case.w, case.gpu, case.pi, fc, SETTINGS)


@pytest.mark.parametrize("margin", [-0.1, float("nan")])
def test_peak_margin_must_be_non_negative(case, margin):  # noqa: F811
    fc = rolling.perfect_forecasts(case.w, case.gpu, case.cost, WINDOW)
    with pytest.raises(ValueError):
        rolling.with_peak_margin(fc, margin)


def test_peak_margin_scales_only_the_busiest_step_forecast(case):  # noqa: F811
    fc = rolling.perfect_forecasts(case.w, case.gpu, case.cost, WINDOW)
    m = rolling.with_peak_margin(fc, 0.5)
    assert np.allclose(m.g_int_peak, 1.5 * fc.g_int_peak)
    assert np.array_equal(m.g_int, fc.g_int) and np.array_equal(m.g_batch, fc.g_batch)
    assert np.array_equal(m.kappa, fc.kappa)
    assert np.array_equal(rolling.with_peak_margin(fc, 0.0).g_int_peak, fc.g_int_peak)


@pytest.fixture(scope="module")
def rolled_margin(case):  # noqa: F811
    fc = rolling.with_peak_margin(
        _wrong(rolling.perfect_forecasts(case.w, case.gpu, case.cost, WINDOW), 0.5, 1.0), 1.0
    )
    return rolling.run_all(case.w, case.gpu, case.pi, fc, SETTINGS)


def _conserved(sim, w):
    assert sim.interactive_served.sum() + sim.unserved_interactive == pytest.approx(
        w.interactive_prompt.sum() + w.interactive_output.sum(), rel=1e-9
    )
    assert sim.batch_served.sum() + sim.unserved_batch == pytest.approx(
        w.batch_prompt.sum() + w.batch_output.sum(), rel=1e-9
    )
    assert (sim.busy_gpu_s <= sim.capacity_gpu_s + TOL).all()


@pytest.mark.parametrize("name", rolling.ROLLING_POLICIES)
def test_rolling_runs_conserve_work_and_respect_capacity(case, rolled, name):  # noqa: F811
    _conserved(rolled[name], case.w)


@pytest.mark.parametrize("name", rolling.ROLLING_POLICIES)
def test_wrong_forecasts_still_conserve_work(case, rolled_wrong, name):  # noqa: F811
    _conserved(rolled_wrong[name], case.w)


@pytest.mark.parametrize("name", rolling.ROLLING_POLICIES)
def test_a_peak_margin_still_conserves_work(case, rolled_margin, name):  # noqa: F811
    _conserved(rolled_margin[name], case.w)


def test_rolling_plan_is_complete_and_never_runs_work_early(case):  # noqa: F811
    fc = rolling.perfect_forecasts(case.w, case.gpu, case.cost, WINDOW)
    _, plan = rolling.run_policy("joint", case.w, case.gpu, case.pi, fc, SETTINGS)
    A, D = case.w.n_week_hours, case.w.deadline_h
    assert np.allclose(plan.batch.sum(axis=(1, 2)) + plan.late, 1.0)  # also checked by Plan
    for a in range(A):
        before = plan.batch[a, :a].sum()
        after = plan.batch[a, a + D :].sum()
        assert before == pytest.approx(0.0, abs=1e-12) and after == pytest.approx(0.0, abs=1e-12)


def test_full_power_rolling_policies_use_the_highest_cap(case, rolled):  # noqa: F811
    top = case.gpu.max_cap_index
    sim = rolled["shift_only"]
    others = np.delete(np.arange(case.gpu.n_caps), top)
    assert np.allclose(sim.interactive_gpu_s[:, others], 0.0)
    assert np.allclose(sim.batch_gpu_s[:, others], 0.0)


def test_stepper_runs_hours_in_order(case):  # noqa: F811
    st = simulator.Stepper(case.w, case.gpu, N_GPUS, U_MAX)
    with pytest.raises(ValueError, match="in order"):
        st.hour(1, np.eye(case.gpu.n_caps)[-1], np.zeros((case.w.n_week_hours, case.gpu.n_caps)))


def test_stepper_result_needs_every_hour(case):  # noqa: F811
    st = simulator.Stepper(case.w, case.gpu, N_GPUS, U_MAX)
    with pytest.raises(ValueError, match="every hour"):
        st.result("x")


# ------------------------------------------------------------------ forecasts: no peeking


@pytest.mark.parametrize("margin", [0, 6, 12])
def test_weather_lead_day_was_issued_before_the_decision(margin):
    lead = np.arange(48)
    n = site_fc.lead_days(lead, margin)
    assert (n >= 1).all() and (n <= 7).all()
    assert (24 * n >= lead + margin).all()  # issued at least lead + margin hours earlier
    assert (np.diff(n) >= 0).all()


def test_validation_requires_every_lead_day_the_planner_reads():
    fc = config.load("forecast")
    lead = np.arange(fc["rolling"]["window_hours"])
    used = site_fc.lead_days(lead, fc["weather"]["availability_margin_hours"])
    assert validate.planner_lead_days() == sorted(set(used.tolist()))


def test_carbon_naive_uses_only_hours_before_the_decision():
    history, H, W = 48, 30, 48
    c = np.arange(history + H, dtype=float)  # value = absolute hour index
    fc = site_fc.carbon_naive(c, history, H, W)
    tau = np.arange(H)[:, None]
    lead = np.arange(W)[None, :]
    assert (fc < history + tau).all()  # strictly before the decision hour
    assert np.array_equal(fc % 24, (history + tau + lead) % 24)  # same hour of day


def _traffic_data(n_hist=600, n_h=60):
    rng = np.random.default_rng(1)
    hours = pd.date_range("2024-05-27", periods=n_hist + n_h, freq="h")
    base = 100 + 50 * np.sin(2 * np.pi * np.arange(len(hours)) / 24)
    df = pd.DataFrame(
        {s: base * rng.uniform(0.5, 1.5, len(hours)) for s in traffic.SERIES}, index=hours
    )
    return traffic.TrafficData.build(df.iloc[:n_hist], df.iloc[n_hist:])


def test_traffic_features_ignore_the_future():
    d = _traffic_data()
    tau = np.array([d.i0 + 5] * 48)
    lead = np.arange(48)
    v = d.y["int_prompt"].copy()
    before = traffic.features(v, d.hours, tau, lead)
    v[d.i0 + 5 :] = 1e9  # anything at or after the decision hour
    after = traffic.features(v, d.hours, tau, lead)
    assert np.array_equal(np.nan_to_num(before, nan=-1), np.nan_to_num(after, nan=-1))


def test_seasonal_naive_is_last_weeks_value():
    d = _traffic_data()
    fc = traffic.forecast_matrices(d, 24, "seasonal_naive")
    for s in traffic.SERIES:
        for tau in (0, 7, 30):
            t = d.i0 + tau + np.arange(24)
            ok = t < d.i0 + d.n_hours
            assert np.allclose(fc[s][tau][ok], d.y[s][t[ok] - 168])


def test_lightgbm_trains_only_on_history_and_forecasts_every_cell():
    d = _traffic_data()
    params = {
        "n_estimators": 20,
        "learning_rate": 0.1,
        "num_leaves": 7,
        "min_child_samples": 5,
        "subsample": 0.8,
        "subsample_freq": 1,
        "colsample_bytree": 1.0,
        "seed": 1,
    }
    models = traffic.train_lightgbm(d, 24, params)
    fc = traffic.forecast_matrices(d, 24, "lightgbm", models)
    for s in traffic.SERIES:
        assert fc[s].shape == (d.n_hours, 24)
        assert np.isfinite(fc[s]).all() and (fc[s] >= 0).all()


def test_wape():
    assert traffic.wape(np.array([1.0, 3.0]), np.array([2.0, 2.0])) == pytest.approx(0.5)


# ------------------------------------------------------------------ ingestion


SITE = {"site_id": "x", "timezone": "UTC"}


def _payload(window, leads, gap=None):
    times = pd.date_range(
        pd.Timestamp(window.start), pd.Timestamp(window.end) + pd.Timedelta(hours=23), freq="h"
    )
    hourly = {"time": [t.strftime("%Y-%m-%dT%H:%M") for t in times]}
    units = {}
    for n in leads:
        t = [20.0 + n] * len(times)
        if gap is not None:
            t[gap] = None
        hourly[f"temperature_2m_previous_day{n}"] = t
        hourly[f"relative_humidity_2m_previous_day{n}"] = [50] * len(times)
        units[f"temperature_2m_previous_day{n}"] = "°C"
        units[f"relative_humidity_2m_previous_day{n}"] = "%"
    return {
        "timezone": "UTC",
        "hourly": hourly,
        "hourly_units": units,
        "latitude": 1,
        "longitude": 2,
    }


class _Window:
    import datetime as dt

    start = dt.date(2024, 7, 14)
    end = dt.date(2024, 7, 24)
    analysis_start = dt.date(2024, 7, 15)
    analysis_days = 7
    lookahead_hours = 24


def test_previous_runs_payload_becomes_one_row_per_hour_and_lead():
    df = parse_previous_runs(_payload(_Window, [1, 2]), SITE, _Window, [1, 2], "m", "src")
    n_hours = 11 * 24
    assert len(df) == 2 * n_hours
    assert set(df["lead_days"]) == {1, 2}
    assert (df.loc[df["lead_days"] == 2, "temp_c"] == 22.0).all()
    assert not df["is_synthetic"].any()
    assert hourly_variables(["a"], [1, 2]) == ["a_previous_day1", "a_previous_day2"]


def test_previous_runs_rejects_wrong_units():
    p = _payload(_Window, [1])
    p["hourly_units"]["temperature_2m_previous_day1"] = "°F"
    with pytest.raises(ValueError, match="units"):
        parse_previous_runs(p, SITE, _Window, [1], "m", "src")


def test_validation_flags_a_gap_in_the_analysis_week():
    gap = 3 * 24  # 17 July, inside the analysis week
    df = parse_previous_runs(_payload(_Window, [1, 2], gap=gap), SITE, _Window, [1, 2], "m", "s")
    weather = df[df["lead_days"] == 1][["site_id", "ts_utc"]]
    problems = validate.check_weather_forecast(df, weather, _Window, [1, 2])
    assert any("missing temp_c" in p for p in problems)
    ok = parse_previous_runs(_payload(_Window, [1, 2]), SITE, _Window, [1, 2], "m", "s")
    assert validate.check_weather_forecast(ok, weather, _Window, [1, 2]) == []
