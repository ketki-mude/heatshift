"""Weather parsing, placeholder GPU profile, sites and config files."""

import numpy as np
import pandas as pd
import pytest

from heatshift import config
from heatshift.ingestion import gpu_profile, sites, weather

PHOENIX = {"site_id": "phx", "timezone": "America/Phoenix"}


def payload(n_hours=48, tz="America/Phoenix", temp_unit="°C"):
    times = pd.date_range("2024-07-15", periods=n_hours, freq="h").strftime("%Y-%m-%dT%H:%M")
    return {
        "latitude": 33.5,
        "longitude": -112.0,
        "timezone": tz,
        "hourly_units": {"temperature_2m": temp_unit, "relative_humidity_2m": "%"},
        "hourly": {
            "time": list(times),
            "temperature_2m": [30.0 + i % 10 for i in range(n_hours)],
            "relative_humidity_2m": [20] * n_hours,
        },
    }


def test_parse_open_meteo_local_and_utc(small_window):
    df = weather.parse_open_meteo(payload(), PHOENIX, small_window, source="s")
    assert len(df) == 48
    first = df.iloc[0]
    assert first["ts_local"] == pd.Timestamp("2024-07-15 00:00")
    assert first["ts_utc"] == pd.Timestamp("2024-07-15 07:00")  # Phoenix: UTC-7, no DST
    assert df["temp_c"].notna().all()


def test_parse_open_meteo_missing_hours_become_nan(small_window):
    df = weather.parse_open_meteo(payload(n_hours=40), PHOENIX, small_window, source="s")
    assert len(df) == 48  # full grid kept, so validation can see the gap
    assert df["temp_c"].isna().sum() == 8


def test_parse_open_meteo_checks_timezone_and_units(small_window):
    with pytest.raises(ValueError):
        weather.parse_open_meteo(payload(tz="GMT"), PHOENIX, small_window, source="s")
    with pytest.raises(ValueError):
        weather.parse_open_meteo(payload(temp_unit="°F"), PHOENIX, small_window, source="s")


@pytest.mark.parametrize("exponent", [None, 0.2, 0.3])
def test_placeholder_profile_follows_its_stated_rules(exponent):
    cfg = config.load("gpu_placeholder")
    df = gpu_profile.placeholder_profile(cfg, exponent)
    p, g = cfg["placeholder"], cfg["gpu"]
    e = p["power_exponent"] if exponent is None else exponent
    assert df["is_synthetic"].all()
    assert df["source"].str.startswith("PLACEHOLDER").all()
    assert (df["power_exponent"] == e).all()
    assert df["is_default"].all() == (exponent is None)
    assert len(df) == len(p["caps_w"]) * len(p["batch_sizes"])
    top = df[df["power_cap_w"] == g["max_power_limit_w"]].set_index("batch_size")
    for _, row in df.iterrows():
        ratio = row["decode_tokens_per_s"] / top.loc[row["batch_size"], "decode_tokens_per_s"]
        assert ratio == pytest.approx((row["power_cap_w"] / g["max_power_limit_w"]) ** e)
    assert np.allclose(df["tpot_s"] * df["decode_tokens_per_s"], df["batch_size"])
    assert np.allclose(df["ttft_s"] * df["prefill_tokens_per_s"], p["ref_prompt_tokens"])
    assert (df["avg_power_w"] == df["power_cap_w"]).all()
    assert df["max_temp_c"].isna().all()  # not modelled by the placeholder


def test_placeholder_profile_rejects_caps_outside_limits():
    cfg = config.load("gpu_placeholder")
    cfg["placeholder"]["caps_w"] = [50, 400]
    with pytest.raises(ValueError):
        gpu_profile.placeholder_profile(cfg)


def test_build_gpu_profile_has_default_and_sensitivity_variants(offline_ctx):
    cfg = config.load("gpu_placeholder")
    df = gpu_profile.build_gpu_profile(offline_ctx, cfg)
    p = cfg["placeholder"]
    per_variant = len(p["caps_w"]) * len(p["batch_sizes"])
    exponents = sorted([p["power_exponent"], *p["sensitivity_exponents"]])
    assert sorted(df["power_exponent"].unique()) == exponents
    assert len(df) == per_variant * len(exponents)
    assert set(df.loc[df["is_default"], "power_exponent"]) == {p["power_exponent"]}
    assert df.groupby("profile_id")["source"].nunique().eq(1).all()
    assert set(df["source"]) <= {r.source for r in offline_ctx.sources}


def test_build_gpu_profile_rejects_duplicate_exponents(offline_ctx):
    cfg = config.load("gpu_placeholder")
    cfg["placeholder"]["sensitivity_exponents"] = [0.2, cfg["placeholder"]["power_exponent"]]
    with pytest.raises(ValueError):
        gpu_profile.build_gpu_profile(offline_ctx, cfg)


def test_build_gpu_profile_requires_placeholder_label(offline_ctx):
    cfg = config.load("gpu_placeholder")
    cfg["placeholder"]["source"] = "measured"
    with pytest.raises(ValueError):
        gpu_profile.build_gpu_profile(offline_ctx, cfg)


@pytest.mark.parametrize(
    ("water", "expected"),
    [
        ({"price": 2.8316846592, "unit": "USD_per_ccf"}, 1.0),
        ({"price": 3.785411784, "unit": "USD_per_1000_gal"}, 1.0),
        ({"price": 2.672, "unit": "local_per_m3", "fx_local_per_usd": 1.336}, 2.0),
    ],
)
def test_water_price_conversion(water, expected):
    assert sites.water_price_usd_per_m3(water) == pytest.approx(expected)


def test_config_files_are_complete():
    window = config.load_window()
    assert window.analysis_start.weekday() == 0
    site_list = config.load_sites()
    assert len(site_list) == 3
    for s in site_list:
        for section in ("tariff", "carbon", "water", "aqueduct"):
            assert s[section].get("citation"), f"{s['site_id']}.{section} needs a citation"
        if "water_stress_override" in s:
            o = s["water_stress_override"]
            assert o.get("citation") and o.get("url") and o.get("note")


def test_water_stress_uses_documented_override_else_subbasin():
    basin = {"aqueduct": {"bws_score": 0.0, "bws_label": "Low (<10%)"}}
    assert sites.water_stress(basin) == (0.0, "Low (<10%)", "wri_aqueduct_4_0")
    override = {**basin, "water_stress_override": {"score": 5.0, "label": "X", "source": "o"}}
    assert sites.water_stress(override) == (5.0, "X", "o")


def test_build_sites_records_override_source(offline_ctx):
    df = sites.build_sites(offline_ctx, config.load_sites()).set_index("site_id")
    listed = {r.source for r in offline_ctx.sources}
    assert set(df["water_stress_basis"]) <= listed
    # the sub-basin values stay available for the sensitivity run
    assert df.loc["singapore", "aqueduct_bws_score"] == 0.0
    assert df.loc["singapore", "water_stress_basis"] != "wri_aqueduct_4_0"
