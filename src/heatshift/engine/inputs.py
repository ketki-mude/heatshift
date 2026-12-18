"""Hourly site inputs for the horizon: weather, electricity price, grid carbon, water.

Everything comes from the DuckDB tables built in Phase 1. Hours are site-local wall-clock
hours, the same calendar the workload uses.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import duckdb
import numpy as np
import pandas as pd

from heatshift.paths import db_path


@dataclass(frozen=True)
class SiteInputs:
    site_id: str
    name: str
    hours: pd.DatetimeIndex  # local wall-clock hour starts
    temp_c: np.ndarray
    rh_pct: np.ndarray
    price_usd_per_kwh: np.ndarray
    carbon_low_kg_per_kwh: np.ndarray
    carbon_high_kg_per_kwh: np.ndarray
    water_price_usd_per_m3: float
    water_stress_score: float
    water_stress_label: str
    sources: dict[str, str] = field(default_factory=dict)
    synthetic: dict[str, bool] = field(default_factory=dict)

    def __post_init__(self) -> None:
        n = len(self.hours)
        arrays = (self.temp_c, self.rh_pct, self.price_usd_per_kwh)
        arrays += (self.carbon_low_kg_per_kwh, self.carbon_high_kg_per_kwh)
        if any(len(a) != n for a in arrays):
            raise ValueError("every hourly input needs one value per hour")
        if np.any(self.carbon_high_kg_per_kwh < self.carbon_low_kg_per_kwh):
            raise ValueError("carbon high bound below the low bound")

    @property
    def n_hours(self) -> int:
        return len(self.hours)


def load_site_inputs(site_id: str, start: pd.Timestamp, n_hours: int) -> SiteInputs:
    """Read one site's hourly inputs for [start, start + n_hours) local time."""
    start = pd.Timestamp(start)
    end = start + pd.Timedelta(hours=n_hours)
    query = """
        SELECT w.ts_local, w.temp_c, w.rh_pct, p.price_usd_per_kwh,
               c.kg_co2_per_kwh_low, c.kg_co2_per_kwh_high,
               w.source AS weather_source, p.source AS price_source, c.source AS carbon_source,
               w.is_synthetic OR p.is_synthetic OR c.is_synthetic AS any_synthetic
        FROM weather w
        JOIN prices p USING (site_id, ts_utc)
        JOIN carbon c USING (site_id, ts_utc)
        WHERE w.site_id = ? AND w.ts_local >= ? AND w.ts_local < ?
        ORDER BY w.ts_local
    """
    with duckdb.connect(str(db_path()), read_only=True) as con:
        df = con.execute(query, [site_id, start.to_pydatetime(), end.to_pydatetime()]).df()
        site = con.execute("SELECT * FROM sites WHERE site_id = ?", [site_id]).df()
    if site.empty:
        raise ValueError(f"unknown site {site_id!r}")
    expected = pd.date_range(start, periods=n_hours, freq="h")
    if len(df) != n_hours or not (pd.DatetimeIndex(df["ts_local"]) == expected).all():
        raise ValueError(f"{site_id}: hourly inputs do not cover {n_hours} consecutive hours")
    s = site.iloc[0]
    return SiteInputs(
        site_id=site_id,
        name=str(s["name"]),
        hours=expected,
        temp_c=df["temp_c"].to_numpy(float),
        rh_pct=df["rh_pct"].to_numpy(float),
        price_usd_per_kwh=df["price_usd_per_kwh"].to_numpy(float),
        carbon_low_kg_per_kwh=df["kg_co2_per_kwh_low"].to_numpy(float),
        carbon_high_kg_per_kwh=df["kg_co2_per_kwh_high"].to_numpy(float),
        water_price_usd_per_m3=float(s["water_price_usd_per_m3"]),
        water_stress_score=float(s["water_stress_score"]),
        water_stress_label=str(s["water_stress_label"]),
        sources={
            "weather": "; ".join(sorted(df["weather_source"].unique())),
            "price": "; ".join(sorted(df["price_source"].unique())),
            "carbon": "; ".join(sorted(df["carbon_source"].unique())),
            "water_price": str(s["water_price_source"]),
            "water_stress": str(s["water_stress_basis"]),
        },
        synthetic={"site_inputs": bool(df["any_synthetic"].any() or s["is_synthetic"])},
    )


@dataclass(frozen=True)
class Economics:
    """Prices that turn energy, water and carbon into one planning cost (D11)."""

    carbon_price_usd_per_t: float
    stress_weight_offset: float
    stress_weight_slope: float
    planning_carbon_bound: str  # "low" or "high"

    def stress_weight(self, score: float) -> float:
        return self.stress_weight_offset + self.stress_weight_slope * score

    @classmethod
    def from_config(cls, cfg: dict, carbon_price_usd_per_t: float | None = None) -> Economics:
        c, w = cfg["carbon"], cfg["water"]
        price = c["price_usd_per_t"] if carbon_price_usd_per_t is None else carbon_price_usd_per_t
        if c["planning_bound"] not in ("low", "high"):
            raise ValueError("planning_bound must be 'low' or 'high'")
        return cls(
            carbon_price_usd_per_t=float(price),
            stress_weight_offset=float(w["stress_weight_offset"]),
            stress_weight_slope=float(w["stress_weight_slope"]),
            planning_carbon_bound=c["planning_bound"],
        )


def weighted_water_usd_per_l(site: SiteInputs, econ: Economics) -> float:
    """Water price x stress weight, USD per litre: what a litre of water costs the planner."""
    return site.water_price_usd_per_m3 / 1000.0 * econ.stress_weight(site.water_stress_score)


def cost_per_it_kwh(
    site: SiteInputs, pue: np.ndarray, wue_l_per_kwh: np.ndarray, econ: Economics
) -> np.ndarray:
    """Planning cost per kWh of IT energy in each hour, USD (brief, model 5):

    PUE x price + WUE x water price x stress weight + PUE x carbon x carbon price.
    """
    carbon = (
        site.carbon_high_kg_per_kwh
        if econ.planning_carbon_bound == "high"
        else site.carbon_low_kg_per_kwh
    )
    return (
        pue * site.price_usd_per_kwh
        + wue_l_per_kwh * weighted_water_usd_per_l(site, econ)
        + pue * carbon / 1000.0 * econ.carbon_price_usd_per_t
    )
