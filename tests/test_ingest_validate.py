"""The validation checks accept good data and catch each kind of bad data."""

import pandas as pd
import pytest

from heatshift import config
from heatshift.ingestion import validate
from heatshift.ingestion.common import local_hours
from heatshift.ingestion.gpu_profile import placeholder_profile
from heatshift.ingestion.traces import REQUEST_COLUMNS


def hourly(window, **cols):
    df = local_hours(window.start, window.end, "UTC").assign(site_id="a", **cols)
    return df.assign(source="s", is_synthetic=False)


@pytest.fixture
def frames(small_window):
    w = small_window
    requests = pd.DataFrame(
        {
            "trace": ["burstgpt", "burstgpt", "azure_conv"],
            "request_id": [0, 1, 0],
            "t_offset_s": [0.0, 171_000.0, 0.0],
            "aligned_local_time": pd.to_datetime(["2024-07-15 00:00", "2024-07-16 23:30", None]),
            "model": ["ChatGPT", "GPT-4", None],
            "log_type": ["API log", "API log", None],
            "request_tokens": [10, 20, 30],
            "response_tokens": [5, 0, 7],
            "total_tokens": [15, 20, 37],
            "failed": pd.array([False, True, pd.NA], dtype="boolean"),
            "source": "s",
            "is_synthetic": False,
        }
    )[REQUEST_COLUMNS]
    return {
        "requests": requests,
        "weather": hourly(w, temp_c=25.0, rh_pct=50.0),
        "weather_forecast": pd.concat(
            [
                hourly(w, lead_days=n, temp_c=24.0, rh_pct=55.0, model="m")
                for n in validate.planner_lead_days()
            ],
            ignore_index=True,
        ),
        "prices": hourly(w, price_usd_per_kwh=0.08),
        "carbon": hourly(w, kg_co2_per_kwh_low=0.4, kg_co2_per_kwh_high=0.45, is_imputed=False),
        "sites": pd.DataFrame(
            {
                "site_id": ["a"],
                "latitude": [33.4],
                "longitude": [-112.0],
                "water_price_usd_per_m3": [2.0],
                "aqueduct_bws_score": [5.0],
                "water_stress_score": [5.0],
                "source": ["s"],
                "is_synthetic": [False],
            }
        ),
        "gpu_profile": placeholder_profile(config.load("gpu_placeholder")),
    }


def test_valid_frames_pass(frames, small_window):
    assert validate.validate_all(frames, small_window) == []


def problems_after(frames, window, table, change):
    frames[table] = change(frames[table].copy())
    return validate.validate_all(frames, window)


@pytest.mark.parametrize(
    ("table", "change", "expected"),
    [
        ("weather", lambda d: d.drop(index=5), "not a continuous hourly series"),
        ("weather", lambda d: d.assign(rh_pct=120.0), "rh_pct"),
        ("weather", lambda d: d.assign(temp_c=float("nan")), "missing values in 'temp_c'"),
        ("prices", lambda d: d.assign(price_usd_per_kwh=-0.1), "price_usd_per_kwh"),
        ("carbon", lambda d: d.assign(kg_co2_per_kwh_low=2.0), "kg_co2_per_kwh_low"),
        ("carbon", lambda d: d.assign(kg_co2_per_kwh_high=0.3), "high below"),
        ("carbon", lambda d: d.assign(is_imputed=True), "interpolated hours"),
        ("carbon", lambda d: d.assign(site_id="b"), "sites ['b'] != sites table"),
        ("prices", lambda d: d.drop(columns="source"), "missing provenance column 'source'"),
        ("requests", lambda d: d.assign(total_tokens=1), "total_tokens != request_tokens"),
        ("requests", lambda d: d.assign(failed=False), "failed flag"),
        (
            "requests",
            lambda d: d.assign(aligned_local_time=pd.Timestamp("2024-07-15 00:00")),
            "Azure rows must not be calendar-aligned",
        ),
        (
            "requests",
            lambda d: d[d["request_id"] == 0],  # trace ends too early for the lookahead
            "does not cover analysis week + lookahead",
        ),
        ("gpu_profile", lambda d: d.assign(is_synthetic=False), "placeholder rows"),
        ("gpu_profile", lambda d: d.assign(tpot_s=d["tpot_s"] * 2), "tpot_s * decode"),
        ("gpu_profile", lambda d: pd.concat([d, d]), "duplicate (profile_id"),
        ("gpu_profile", lambda d: d.assign(is_default=False), "must be the default"),
        ("sites", lambda d: d.assign(aqueduct_bws_score=7.0), "aqueduct_bws_score"),
        ("sites", lambda d: d.assign(water_stress_score=-1.0), "water_stress_score"),
    ],
)
def test_each_check_catches_its_problem(frames, small_window, table, change, expected):
    problems = problems_after(frames, small_window, table, change)
    assert any(expected in p for p in problems), problems
