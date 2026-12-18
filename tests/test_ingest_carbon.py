"""Grid carbon intensity from EIA-930 fuel mix."""

import json

import httpx
import numpy as np
import pandas as pd
import pytest

from heatshift.ingestion import carbon
from heatshift.ingestion.common import Context

CFG = {
    "emission_factors_lb_per_kwh": {"COL": 2.31, "NG": 0.96, "OIL": 2.46},
    "zero_carbon": ["NUC", "WAT", "SUN", "WND", "OTH"],
    "excluded": ["BAT", "UNK"],
    "uncertain": "OTH",
    "uncertain_upper_as": "NG",
}
KG = 0.45359237


def gen(rows):
    df = pd.DataFrame(rows, columns=["ts_utc", "fueltype", "mwh"])
    df["ts_utc"] = pd.to_datetime(df["ts_utc"])
    return df


def test_period_label_is_hour_ending():
    out = carbon.eia_period_to_hour_start(pd.Series(["2024-07-15T08", "2024-07-15T00"]))
    assert out.tolist() == [pd.Timestamp("2024-07-15 07:00"), pd.Timestamp("2024-07-14 23:00")]


def test_hourly_intensity_matches_hand_calculation():
    df = gen(
        [
            ("2024-07-15 00:00", "COL", 100),
            ("2024-07-15 00:00", "NG", 100),
            ("2024-07-15 00:00", "SUN", 150),
            ("2024-07-15 00:00", "OTH", 50),
            ("2024-07-15 00:00", "BAT", -40),  # storage: excluded from both sums
            ("2024-07-15 01:00", "NG", -5),  # station use: clipped to 0
            ("2024-07-15 01:00", "WND", 10),
        ]
    )
    out = carbon.hourly_intensity(df, CFG).set_index("ts_utc")
    low_h0 = (100 * 2.31 + 100 * 0.96) * KG / 400  # kg/kWh over 400 MWh counted, OTH as zero
    high_h0 = (100 * 2.31 + (100 + 50) * 0.96) * KG / 400  # OTH at the natural-gas factor
    assert out.loc["2024-07-15 00:00", "kg_co2_per_kwh_low"] == pytest.approx(low_h0)
    assert out.loc["2024-07-15 00:00", "kg_co2_per_kwh_high"] == pytest.approx(high_h0)
    assert out.loc["2024-07-15 00:00", "share_other"] == pytest.approx(50 / 400)
    assert out.loc["2024-07-15 01:00", "kg_co2_per_kwh_low"] == pytest.approx(0.0)
    assert out.loc["2024-07-15 01:00", "kg_co2_per_kwh_high"] == pytest.approx(0.0)


def test_hourly_intensity_no_generation_is_nan():
    out = carbon.hourly_intensity(gen([("2024-07-15 00:00", "SUN", 0)]), CFG)
    assert np.isnan(out["kg_co2_per_kwh_low"].iloc[0])
    assert np.isnan(out["kg_co2_per_kwh_high"].iloc[0])


def test_hourly_intensity_rejects_unclassified_fuel():
    with pytest.raises(ValueError, match="XYZ"):
        carbon.hourly_intensity(gen([("2024-07-15 00:00", "XYZ", 1)]), CFG)


def test_fuel_classes_must_not_overlap():
    with pytest.raises(ValueError):
        carbon.fuel_classes({**CFG, "zero_carbon": ["NG"]})


@pytest.mark.parametrize(
    "change", [{"uncertain": "COL"}, {"uncertain": "XYZ"}, {"uncertain_upper_as": "SUN"}]
)
def test_fuel_classes_check_the_uncertain_type(change):
    with pytest.raises(ValueError):
        carbon.fuel_classes({**CFG, **change})


def test_fill_gaps_interpolates_short_interior_gaps():
    filled, imputed = carbon.fill_gaps(pd.Series([0.4, np.nan, np.nan, 0.7]), max_gap_hours=3)
    assert filled.tolist() == pytest.approx([0.4, 0.5, 0.6, 0.7])
    assert imputed.tolist() == [False, True, True, False]


def test_fill_gaps_rejects_long_or_edge_gaps():
    with pytest.raises(ValueError):
        carbon.fill_gaps(pd.Series([0.4, np.nan, np.nan, np.nan, np.nan, 0.7]), max_gap_hours=3)
    with pytest.raises(ValueError):
        carbon.fill_gaps(pd.Series([np.nan, 0.5, 0.6]), max_gap_hours=3)


def test_fetch_fuel_mix_pages_through_all_rows(isolated_data_dir, monkeypatch):
    """The EIA API returns at most `length` rows per call; every page must be fetched."""
    monkeypatch.setenv("EIA_API_KEY", "test-key")
    rows = [
        {"period": f"2024-07-15T{h:02d}", "respondent": "AZPS", "fueltype": "NG",
         "value": h, "value-units": "megawatthours"}
        for h in range(7)
    ]  # fmt: skip
    seen = []

    def handler(request):
        params = request.url.params
        assert params["api_key"] == "test-key"
        offset, length = int(params["offset"]), int(params["length"])
        seen.append(offset)
        body = {"response": {"total": str(len(rows)), "data": rows[offset : offset + length]}}
        return httpx.Response(200, json=body)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        ctx = Context(client=client)
        cfg = {"url": "https://api.test/v2", "route": "r", "page_size": 3}
        start, end = pd.Timestamp("2024-07-14 23:00"), pd.Timestamp("2024-07-15 05:00")
        got, _digest = carbon.fetch_fuel_mix(ctx, cfg, "AZPS", start, end)
    assert seen == [0, 3, 6]
    assert got == rows
    cached = isolated_data_dir / "raw" / "eia930" / "AZPS_20240714T23_20240715T05.json"
    assert json.loads(cached.read_text()) == rows
    assert "test-key" not in cached.read_text()
