"""Cooling model: psychrometrics and the physics rules from the brief (never desired results)."""

from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from heatshift import config
from heatshift.engine import cooling, psychro


@pytest.fixture
def params():
    return cooling.CoolingParams.from_config(config.load("cooling"))


def run(t, rh, p, price=0.10, water=0.005):
    """Hourly cooling with illustrative prices: USD 0.10 per kWh, USD 0.005 per weighted litre."""
    return cooling.hourly_cooling(t, rh, p, price_usd_per_kwh=price, water_usd_per_l=water)


def path_cost(out, price, water):
    return (out["chiller_kwh"] + out["heat_rejection_kwh"]) * price + out["wue_l_per_kwh"] * water


def test_stull_matches_the_published_reference_value():
    # NCAR NCL documentation of wetbulb_stull, Example 1: 20 C, 50 % -> 13.69934 C
    assert psychro.wet_bulb_stull_c(20.0, 50.0) == pytest.approx(13.69934, abs=1e-4)


def test_stull_refuses_inputs_outside_its_validity_range():
    with pytest.raises(ValueError, match="RH"):
        psychro.wet_bulb_stull_c(30.0, 3.0)
    with pytest.raises(ValueError, match="T"):
        psychro.wet_bulb_stull_c(55.0, 20.0)


def test_dew_point_and_wet_bulb_bounds(params):
    t = np.array([10.0, 25.0, 40.0, 30.0])
    rh = np.array([90.0, 50.0, 15.0, 99.0])
    dp = params.magnus.dew_point_c(t, rh)
    wb = psychro.wet_bulb_stull_c(t, rh)
    assert (dp <= wb + 0.7).all() and (wb <= t).all()  # Stull's stated error is under 1 C
    assert params.magnus.dew_point_c(25.0, 100.0) == pytest.approx(25.0)


def test_free_cooling_in_cool_dry_air_uses_no_water_and_no_chiller(params):
    out = run([12.0, 18.0], [50.0, 40.0], params)
    assert (out["mode"] == "free").all()
    assert (out["wue_l_per_kwh"] == 0).all() and (out["chiller_kwh"] == 0).all()
    fan, dist = params.fan_kw_per_kw_it, params.distribution_loss_fraction
    assert np.allclose(out["pue"], 1 + fan + dist)


def test_humid_air_triggers_the_chiller_for_all_heat(params):
    # dew point ~24 C, above the 17 C limit (Singapore-like)
    out = run([30.0], [75.0], params)
    assert out["dew_point_c"].iloc[0] > params.max_dew_point_c
    assert out["mode"].iloc[0] == "chiller"
    assert out["chiller_load_fraction"].iloc[0] == 1.0
    assert out["evaporative_water_l"].iloc[0] == 0.0
    assert out["tower_water_l"].iloc[0] > 0


def test_hot_dry_air_is_cooled_by_evaporation(params):
    out = run([40.0], [10.0], params)
    assert out["mode"].iloc[0].startswith("evaporative")
    assert out["evaporative_water_l"].iloc[0] > 0


def test_evaporation_never_pushes_supply_air_above_the_dew_point_limit(params):
    t = np.array([30.0, 35.0, 40.0, 44.0])
    rh = np.array([30.0, 20.0, 15.0, 10.0])
    out = run(t, rh, params)
    # moisture added per kg of dry air = cp x (temperature drop) / latent heat
    drop = out["evaporative_heat_fraction"].to_numpy() * params.server_delta_t_k
    w_out = psychro.humidity_ratio(params.magnus.vapour_pressure_hpa(t, rh), params.pressure_hpa)
    w_supply = w_out + params.air_cp_kj_per_kg_k * drop / params.latent_heat_kj_per_kg
    w_max = psychro.humidity_ratio(
        params.magnus.saturation_hpa(params.max_dew_point_c), params.pressure_hpa
    )
    used = drop > 0
    assert used.any()
    assert (w_supply[used] <= w_max + 1e-9).all()


def test_dry_cooler_uses_no_water_in_any_weather(params):
    dry = replace(params, facility="dry_cooler")
    t = np.linspace(5, 46, 30)
    rh = np.linspace(95, 6, 30)
    out = run(t, rh, dry)
    assert (out["wue_l_per_kwh"] == 0).all()
    assert not out["mode"].str.contains("evaporative").any()


def test_energy_terms_add_up(params):
    out = run(np.linspace(5, 45, 20), np.linspace(90, 8, 20), params)
    parts = out["fan_kwh"] + out["chiller_kwh"] + out["heat_rejection_kwh"]
    assert np.allclose(out["cooling_kwh"], parts)
    assert np.allclose(out["pue"], 1 + out["cooling_kwh"] + out["distribution_kwh"])
    assert np.allclose(out["wue_l_per_kwh"], out["evaporative_water_l"] + out["tower_water_l"])
    assert (out["chiller_load_fraction"].between(0, 1)).all()
    assert (out["evaporative_heat_fraction"] >= 0).all()


def test_tower_water_matches_rejected_heat_and_bleed(params):
    out = run([30.0], [75.0], params).iloc[0]
    rejected = out["chiller_load_fraction"] + out["chiller_kwh"]
    expected = rejected * 3600 / params.latent_heat_kj_per_kg * 3 / (3 - 1)
    assert out["tower_water_l"] == pytest.approx(expected)


def test_chiller_calibration_reproduces_the_rating_anchor(params):
    # AHRI 550/590 water-cooled rating: 6.7 C leaving chilled water, 29.4 C entering condenser
    cop = params.carnot_fraction * cooling.carnot_cop(6.67, 29.44)
    assert cop == pytest.approx(3.5168 / 0.501, rel=0.01)  # FEMP minimum 0.501 kW/ton


def test_cop_is_capped_and_falls_with_hotter_sinks(params):
    cop = cooling.chiller_cop(np.array([0.0, 10.0, 20.0, 28.0]), params)
    assert (cop <= params.cop_max).all()
    assert (np.diff(cop) <= 0).all()


def test_fan_power_follows_airflow(params):
    cfm_per_kw = 2118.88 / (1.204 * 1.006 * params.server_delta_t_k)
    assert params.fan_kw_per_kw_it == pytest.approx(params.fan_w_per_cfm * cfm_per_kw / 1000)


# --------------------------------------------------------------- air path (D50)

HOT_TO_MILD_T = np.linspace(5, 46, 40)
HOT_TO_MILD_RH = np.linspace(80, 6, 40)


def test_the_cost_rule_never_costs_more_than_either_air_path(params):
    price, water = 0.08, 0.05
    chosen = run(HOT_TO_MILD_T, HOT_TO_MILD_RH, params, price, water)
    fixed = run(HOT_TO_MILD_T, HOT_TO_MILD_RH, replace(params, air_path="fixed_rule"))
    recirc = run(  # a dew-point limit no air meets: always recirculate
        HOT_TO_MILD_T, HOT_TO_MILD_RH, replace(params, air_path="fixed_rule", max_dew_point_c=-60)
    )
    c = path_cost(chosen, price, water)
    assert (c <= path_cost(fixed, price, water) + 1e-12).all()
    assert (c <= path_cost(recirc, price, water) + 1e-12).all()
    assert (chosen["outside_air"] != fixed["outside_air"]).any()  # the case exercises both rules


def test_without_a_water_price_the_cost_rule_is_the_fewest_chiller_kwh_rule(params):
    chosen = run(HOT_TO_MILD_T, HOT_TO_MILD_RH, params, price=0.10, water=0.0)
    fixed = run(HOT_TO_MILD_T, HOT_TO_MILD_RH, replace(params, air_path="fixed_rule"))
    pd.testing.assert_frame_equal(chosen, fixed)


def test_outside_air_is_never_used_above_the_dew_point_limit(params):
    for p in (params, replace(params, air_path="fixed_rule")):
        out = run(HOT_TO_MILD_T, HOT_TO_MILD_RH, p)
        assert not out.loc[out["dew_point_c"] > p.max_dew_point_c, "outside_air"].any()


def test_the_cost_rule_needs_prices(params):
    with pytest.raises(ValueError, match="prices"):
        cooling.hourly_cooling([30.0], [20.0], params)


def test_the_a2_limit_lets_moderately_humid_air_in(params):
    # 26 C at 65% RH: dew point ~19 C, above the A1 limit (17 C) and below A2 (21 C)
    a1 = run([26.0], [65.0], params)
    a2 = run([26.0], [65.0], replace(params, max_dew_point_c=21.0))
    assert 17 < a1["dew_point_c"].iloc[0] < 21
    assert a1["mode"].iloc[0] == "chiller" and bool(a2["outside_air"].iloc[0])
