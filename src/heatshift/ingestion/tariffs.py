"""Hourly electricity energy prices per site from time-of-use or flat tariffs.

Phoenix: a tariff from the OpenEI Utility Rate Database (URDB), chosen in config/sites.toml.
The Dalles: the utility's own 2024 published flat rate (decision D32: a deliberate deviation from
the brief, because the only URDB entry dates from 2013). Singapore: a published representative
time-of-use tariff. Hand-entered tariffs carry their citation in config/sites.toml.

Only energy charges ($/kWh) are used. Fixed charges and demand ($/kW) charges are left out of
the planner on purpose (decision D13). Public holidays are not applied (URDB does not encode them).
Prices exclude sales tax / GST.
"""

from __future__ import annotations

import json
import logging

import numpy as np
import pandas as pd

from heatshift.config import Window
from heatshift.ingestion.common import (
    Context,
    SourceRecord,
    get,
    local_hours,
    require_env,
    sha256_file,
)
from heatshift.paths import raw_dir

log = logging.getLogger("heatshift.ingestion")

PRICE_COLUMNS = [
    "site_id",
    "ts_utc",
    "ts_local",
    "price_usd_per_kwh",
    "tariff_period",
    "tariff_id",
    "source",
    "is_synthetic",
]


# ---------------------------------------------------------------- pure functions (unit-tested)


def urdb_period_rates(tariff: dict) -> tuple[list[float], list[str]]:
    """$/kWh for each energy period: first-tier rate plus adjustment. Returns (rates, notes)."""
    notes = []
    rates = []
    for p, tiers in enumerate(tariff["energyratestructure"]):
        tier = tiers[0]
        unit = tier.get("unit", "kWh")
        if unit != "kWh":
            raise ValueError(f"period {p}: unsupported energy rate unit {unit!r}")
        if len(tiers) > 1:
            notes.append(f"period {p} has {len(tiers)} tiers; first tier used")
        rates.append(float(tier.get("rate", 0.0)) + float(tier.get("adj", 0.0) or 0.0))
    return rates, notes


def expand_schedule(
    ts_local: pd.Series, weekday: list[list[int]], weekend: list[list[int]], rates: list[float]
) -> tuple[np.ndarray, np.ndarray]:
    """Period index and price for each local timestamp from 12x24 month-by-hour schedules."""
    wk, we = np.asarray(weekday), np.asarray(weekend)
    if wk.shape != (12, 24) or we.shape != (12, 24):
        raise ValueError("schedules must be 12 months x 24 hours")
    month = ts_local.dt.month.to_numpy() - 1
    hour = ts_local.dt.hour.to_numpy()
    is_weekend = ts_local.dt.day_of_week.to_numpy() >= 5
    period = np.where(is_weekend, we[month, hour], wk[month, hour])
    if period.max() >= len(rates):
        raise ValueError("schedule refers to a period with no rate")
    return period, np.asarray(rates)[period]


def daily_tou_schedule(peak_start_hour: int, peak_end_hour: int) -> list[list[int]]:
    """12x24 schedule with period 1 (peak) for hours in [start, end) and 0 (off-peak) otherwise."""
    day = [1 if peak_start_hour <= h < peak_end_hour else 0 for h in range(24)]
    return [day[:] for _ in range(12)]


def price_frame(site: dict, window: Window, period, price, tariff_id: str, source: str):
    hours = local_hours(window.start, window.end, site["timezone"])
    df = hours.assign(
        site_id=site["site_id"],
        price_usd_per_kwh=price,
        tariff_period=period.astype("int64"),
        tariff_id=tariff_id,
        source=source,
        is_synthetic=False,
    )
    return df[PRICE_COLUMNS]


# ------------------------------------------------------------------------------ builders


def fetch_urdb_tariff(ctx: Context, cfg: dict, label: str) -> tuple[dict, str]:
    path = raw_dir("urdb") / f"{label}.json"
    if path.exists() and not ctx.force:
        log.info("cached %s", path)
    else:
        params = {
            "version": cfg["version"],
            "format": "json",
            "detail": "full",
            "getpage": label,
            "api_key": require_env("OPENEI_API_KEY"),
        }
        items = get(ctx.client, cfg["url"], params=params).json().get("items", [])
        if len(items) != 1:
            raise ValueError(f"URDB returned {len(items)} tariffs for label {label}")
        path.write_text(json.dumps(items[0], indent=1))
    return json.loads(path.read_text()), sha256_file(path)


def urdb_prices(ctx: Context, cfg: dict, site: dict, window: Window) -> pd.DataFrame:
    t = site["tariff"]
    tariff, digest = fetch_urdb_tariff(ctx, cfg["urdb"], t["urdb_label"])
    if tariff["label"] != t["urdb_label"]:
        raise ValueError("URDB label mismatch")
    rates, notes = urdb_period_rates(tariff)
    hours = local_hours(window.start, window.end, site["timezone"])
    period, price = expand_schedule(
        hours["ts_local"], tariff["energyweekdayschedule"], tariff["energyweekendschedule"], rates
    )
    source = f"urdb:{t['urdb_label']}"
    start = pd.Timestamp(tariff.get("startdate", 0), unit="s").date()
    ctx.add_source(
        SourceRecord(
            dataset="prices",
            source=source,
            title=f"{tariff['utility']}: {tariff['name']}",
            url=f"{cfg['urdb']['rate_page']}/{t['urdb_label']}",
            licence=cfg["urdb"]["licence"],
            citation=cfg["urdb"]["citation"],
            sha256=digest,
            note="; ".join(
                [
                    f"URDB entry effective from {start}",
                    "energy charges only (demand and fixed charges excluded, D13)",
                    *notes,
                    t.get("note", ""),
                ]
            ).strip("; "),
        )
    )
    return price_frame(site, window, period, price, t["urdb_label"], source)


def published_tou_prices(ctx: Context, site: dict, window: Window) -> pd.DataFrame:
    """Peak/off-peak tariff entered by hand from a cited publication (non-US sites)."""
    t = site["tariff"]
    to_usd = 1.0 / (100.0 * t["fx_local_per_usd"])  # local cents -> USD
    rates = [t["offpeak_cents_per_kwh"] * to_usd, t["peak_cents_per_kwh"] * to_usd]
    schedule = daily_tou_schedule(t["peak_start_hour"], t["peak_end_hour"])
    hours = local_hours(window.start, window.end, site["timezone"])
    period, price = expand_schedule(hours["ts_local"], schedule, schedule, rates)
    ctx.add_source(
        SourceRecord(
            dataset="prices",
            source=t["source"],
            title=t["title"],
            url=t["url"],
            licence=t["licence"],
            citation=t["citation"],
            note=(
                f"Representative published tariff, not a specific contract. Converted at "
                f"{t['fx_local_per_usd']} {t['currency']}/USD ({t['fx_citation']}). {t['note']}"
            ),
        )
    )
    return price_frame(site, window, period, price, t["tariff_id"], t["source"])


def published_flat_prices(ctx: Context, site: dict, window: Window) -> pd.DataFrame:
    """Flat energy rate entered by hand from a cited publication: one price for every hour."""
    t = site["tariff"]
    fx = 1.0 if t["currency"] == "USD" else float(t["fx_local_per_usd"])
    rate = float(t["rate_per_kwh"]) / fx
    flat = [[0] * 24 for _ in range(12)]
    hours = local_hours(window.start, window.end, site["timezone"])
    period, price = expand_schedule(hours["ts_local"], flat, flat, [rate])
    ctx.add_source(
        SourceRecord(
            dataset="prices",
            source=t["source"],
            title=t["title"],
            url=t["url"],
            licence=t["licence"],
            citation=t["citation"],
            note=f"Flat rate: the same price in every hour (no time-of-use periods). {t['note']}",
        )
    )
    return price_frame(site, window, period, price, t["tariff_id"], t["source"])


def build_prices(ctx: Context, cfg: dict, sites: list[dict], window: Window) -> pd.DataFrame:
    frames = []
    for site in sites:
        kind = site["tariff"]["kind"]
        if kind == "urdb":
            frames.append(urdb_prices(ctx, cfg, site, window))
        elif kind == "published_tou":
            frames.append(published_tou_prices(ctx, site, window))
        elif kind == "published_flat":
            frames.append(published_flat_prices(ctx, site, window))
        else:
            raise ValueError(f"{site['site_id']}: unknown tariff kind {kind!r}")
    return pd.concat(frames, ignore_index=True)
