"""Site forecasts for the rolling planner (D55): weather, grid carbon and the planning cost.

- Weather: archived day-ahead forecasts (ingestion.weather_forecast). For an hour L hours after
  the decision, the run issued N = floor((L + margin) / 24) + 1 days before the valid hour
  (config/forecast.toml), at most 7.
- Grid carbon: seasonal naive, the same hour on the latest day already observed,
  c[t - 24 (floor(L / 24) + 1)].
- Electricity prices: known from the tariff, no forecast.

The planning cost per IT kWh then follows engine.inputs.cost_per_it_kwh, with the cooling model
run on the forecast weather (its air path chosen by cost on the forecast, D50).
"""

from __future__ import annotations

import duckdb
import numpy as np
import pandas as pd

from heatshift.engine import cooling as cooling_mod
from heatshift.engine.inputs import Economics, SiteInputs, weighted_water_usd_per_l
from heatshift.paths import db_path

MAX_LEAD_DAYS = 7


def lead_days(lead_h: np.ndarray, margin_h: int) -> np.ndarray:
    """Which archived run the planner may use for an hour lead_h hours ahead (1..7 days)."""
    return np.minimum(MAX_LEAD_DAYS, (np.asarray(lead_h) + margin_h) // 24 + 1)


def load_weather_forecasts(
    site_id: str, start: pd.Timestamp, n_hours: int
) -> dict[int, pd.DataFrame]:
    """Forecast temperature and humidity per lead day for [start, start + n_hours) local time."""
    start = pd.Timestamp(start)
    end = start + pd.Timedelta(hours=n_hours)
    query = """
        SELECT lead_days, ts_local, temp_c, rh_pct, source
        FROM weather_forecast
        WHERE site_id = ? AND ts_local >= ? AND ts_local < ?
        ORDER BY lead_days, ts_local
    """
    with duckdb.connect(str(db_path()), read_only=True) as con:
        df = con.execute(query, [site_id, start.to_pydatetime(), end.to_pydatetime()]).df()
    expected = pd.date_range(start, periods=n_hours, freq="h")
    out = {}
    for n, g in df.groupby("lead_days"):
        if len(g) != n_hours or not (pd.DatetimeIndex(g["ts_local"]) == expected).all():
            raise ValueError(f"{site_id}: lead {n} forecasts do not cover {n_hours} hours")
        if g[["temp_c", "rh_pct"]].isna().any().any():
            raise ValueError(f"{site_id}: lead {n} forecasts have gaps in the horizon")
        out[int(n)] = g.reset_index(drop=True)
    return out


def carbon_naive(carbon_with_history: np.ndarray, history_h: int, n_hours: int, window: int):
    """(H, W) seasonal-naive carbon; the input starts `history_h` hours before the horizon."""
    if history_h < 24 * ((window - 1) // 24 + 1):
        raise ValueError("not enough carbon history for the window")
    tau = np.repeat(np.arange(n_hours), window)
    lead = np.tile(np.arange(window), n_hours)
    src = history_h + tau + lead - 24 * (lead // 24 + 1)
    return carbon_with_history[src].reshape(n_hours, window)


def kappa_forecast(
    site: SiteInputs,
    econ: Economics,
    params: cooling_mod.CoolingParams,
    weather: dict[int, pd.DataFrame],
    carbon_fc_high: np.ndarray,
    carbon_fc_low: np.ndarray,
    window: int,
    margin_h: int,
) -> np.ndarray:
    """(H, W) planning cost per IT kWh as the planner sees it at each decision hour."""
    H = site.n_hours
    water = weighted_water_usd_per_l(site, econ)
    pue, wue = {}, {}
    for n, g in weather.items():
        c = cooling_mod.hourly_cooling(
            g["temp_c"].to_numpy(float),
            g["rh_pct"].to_numpy(float),
            params,
            price_usd_per_kwh=site.price_usd_per_kwh,
            water_usd_per_l=water,
        )
        pue[n], wue[n] = c["pue"].to_numpy(), c["wue_l_per_kwh"].to_numpy()
    carbon = carbon_fc_high if econ.planning_carbon_bound == "high" else carbon_fc_low
    out = np.zeros((H, window))
    for L in range(window):
        n = int(lead_days(L, margin_h))
        t = np.arange(H - L) + L
        p, w_ = pue[n][t], wue[n][t]
        out[: H - L, L] = (
            p * site.price_usd_per_kwh[t]
            + w_ * water
            + p * carbon[: H - L, L] / 1000.0 * econ.carbon_price_usd_per_t
        )
    return out


def weather_errors(site: SiteInputs, weather: dict[int, pd.DataFrame]) -> pd.DataFrame:
    """Forecast minus reanalysis per lead day: mean absolute error and bias."""
    rows = []
    for n, g in sorted(weather.items()):
        for var, actual in (("temp_c", site.temp_c), ("rh_pct", site.rh_pct)):
            e = g[var].to_numpy(float) - actual
            rows.append(
                {
                    "site_id": site.site_id,
                    "lead_days": n,
                    "variable": var,
                    "mae": float(np.abs(e).mean()),
                    "bias": float(e.mean()),
                    "n": len(e),
                }
            )
    return pd.DataFrame(rows)
