"""Time-of-use tariff expansion to hourly prices."""

import pandas as pd
import pytest

from heatshift.ingestion import tariffs


def test_urdb_period_rates_add_adjustment():
    tariff = {
        "energyratestructure": [
            [{"rate": 0.03, "adj": 0.02, "unit": "kWh"}],
            [{"rate": 0.05}],
            [{"rate": 0.10, "max": 500}, {"rate": 0.07}],
        ]
    }
    rates, notes = tariffs.urdb_period_rates(tariff)
    assert rates == pytest.approx([0.05, 0.05, 0.10])
    assert notes == ["period 2 has 2 tiers; first tier used"]


def test_urdb_period_rates_rejects_other_units():
    with pytest.raises(ValueError):
        tariffs.urdb_period_rates({"energyratestructure": [[{"rate": 1.0, "unit": "kW"}]]})


def test_expand_schedule_weekday_weekend_and_month():
    weekday = [[0] * 24 for _ in range(12)]
    weekend = [[0] * 24 for _ in range(12)]
    weekday[6][15] = 1  # July, 15:00 on weekdays is peak
    ts = pd.Series(
        pd.to_datetime(
            [
                "2024-07-15 15:00",  # Monday, July -> peak
                "2024-07-15 14:00",  # Monday, other hour
                "2024-07-20 15:00",  # Saturday -> weekend schedule
                "2024-01-15 15:00",  # Monday in January -> not peak
            ]
        )
    )
    period, price = tariffs.expand_schedule(ts, weekday, weekend, [0.04, 0.09])
    assert period.tolist() == [1, 0, 0, 0]
    assert price.tolist() == pytest.approx([0.09, 0.04, 0.04, 0.04])


def test_expand_schedule_rejects_bad_shapes_and_periods():
    ts = pd.Series(pd.to_datetime(["2024-07-15 00:00"]))
    with pytest.raises(ValueError):
        tariffs.expand_schedule(ts, [[0] * 24] * 11, [[0] * 24] * 12, [0.1])
    with pytest.raises(ValueError):
        tariffs.expand_schedule(ts, [[2] * 24] * 12, [[0] * 24] * 12, [0.1])


def test_daily_tou_schedule_hours():
    day = tariffs.daily_tou_schedule(7, 23)[0]
    assert [h for h in range(24) if day[h] == 1] == list(range(7, 23))
    assert day[23] == 0 and day[6] == 0


def test_published_tou_prices_converts_currency(offline_ctx, small_window):
    site = {
        "site_id": "sg",
        "timezone": "Asia/Singapore",
        "tariff": {
            "kind": "published_tou",
            "tariff_id": "t",
            "source": "s",
            "title": "t",
            "url": "u",
            "licence": "l",
            "citation": "c",
            "note": "",
            "currency": "SGD",
            "fx_local_per_usd": 1.336,
            "fx_citation": "IRS",
            "peak_cents_per_kwh": 26.83,
            "offpeak_cents_per_kwh": 17.37,
            "peak_start_hour": 7,
            "peak_end_hour": 23,
        },
    }
    df = tariffs.published_tou_prices(offline_ctx, site, small_window)
    assert len(df) == 48  # two local days
    at = df.set_index("ts_local")["price_usd_per_kwh"]
    assert at[pd.Timestamp("2024-07-15 12:00")] == pytest.approx(0.2683 / 1.336)
    assert at[pd.Timestamp("2024-07-15 03:00")] == pytest.approx(0.1737 / 1.336)
    # Singapore is UTC+8 all year
    row = df.iloc[0]
    assert row["ts_utc"] == row["ts_local"] - pd.Timedelta(hours=8)


def test_published_flat_prices_are_the_same_every_hour(offline_ctx, small_window):
    site = {
        "site_id": "td",
        "timezone": "America/Los_Angeles",
        "tariff": {
            "kind": "published_flat",
            "tariff_id": "flat",
            "source": "flat_src",
            "title": "t",
            "url": "u",
            "licence": "l",
            "citation": "c",
            "note": "",
            "currency": "USD",
            "rate_per_kwh": 0.0378,
        },
    }
    df = tariffs.published_flat_prices(offline_ctx, site, small_window)
    assert len(df) == 48
    assert df["price_usd_per_kwh"].tolist() == pytest.approx([0.0378] * 48)
    assert (df["tariff_period"] == 0).all()
    assert set(df["source"]) == {"flat_src"}
    assert "flat_src" in {r.source for r in offline_ctx.sources}
