"""Hourly grid carbon intensity per site.

US sites: EIA-930 hourly net generation by fuel type for the site's balancing authority (BA),
via the EIA API v2 (route electricity/rto/fuel-type-data). Intensity is generation-based:

    kg CO2/kWh = sum(generation_f * emission_factor_f) / sum(generation_f)

over generating fuel types. Storage and unknown types are excluded from both sums (their energy
was generated earlier or cannot be attributed). Negative generation (station use) is clipped to 0.
Imports from other BAs are not counted (a documented limitation).

Intensity is reported as a range (decision D34): the "uncertain" fuel type (EIA's OTH, "other")
counts as zero-carbon in kg_co2_per_kwh_low and at the natural-gas factor in kg_co2_per_kwh_high.
Any carbon-saving claim must hold under the less favourable bound.

EIA API hourly periods are labelled with the UTC time at the END of the hour (checked against the
EIA-930 bulk files' "UTC Time at End of Hour" column). They are shifted back one hour here so that
every HeatShift table uses hour-start timestamps.

Singapore: the published annual average grid emission factor, constant over the window.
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

LB_TO_KG = 0.45359237
CARBON_COLUMNS = [
    "site_id",
    "ts_utc",
    "ts_local",
    "kg_co2_per_kwh_low",
    "kg_co2_per_kwh_high",
    "resolution",
    "ba",
    "is_imputed",
    "share_other",
    "source",
    "is_synthetic",
]


# ---------------------------------------------------------------- pure functions (unit-tested)


def eia_period_to_hour_start(period: pd.Series) -> pd.Series:
    """'2024-07-15T08' (UTC, hour ending) -> 2024-07-15 07:00 (naive UTC, hour start)."""
    return pd.to_datetime(period, format="%Y-%m-%dT%H") - pd.Timedelta(hours=1)


def fuel_classes(cfg: dict) -> tuple[dict[str, float], set[str], set[str]]:
    """(emitting fuel -> kg CO2/kWh, zero-carbon generating fuels, excluded fuels)."""
    emitting = {k: v * LB_TO_KG for k, v in cfg["emission_factors_lb_per_kwh"].items()}
    zero = set(cfg["zero_carbon"])
    excluded = set(cfg["excluded"])
    overlap = (set(emitting) & zero) | (set(emitting) & excluded) | (zero & excluded)
    if overlap:
        raise ValueError(f"fuel types in more than one class: {overlap}")
    if cfg["uncertain"] not in zero:
        raise ValueError("the uncertain fuel type must be zero-carbon in the lower bound")
    if cfg["uncertain_upper_as"] not in emitting:
        raise ValueError("uncertain_upper_as must name an emitting fuel type")
    return emitting, zero, excluded


def hourly_intensity(gen: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """Per-hour intensity range from long-format generation (ts_utc, fueltype, mwh).

    Returns ts_utc, kg_co2_per_kwh_low / kg_co2_per_kwh_high (NaN where no generation is
    reported) and share_other (fraction of counted generation of the uncertain type, 'OTH').
    """
    emitting, zero, excluded = fuel_classes(cfg)
    unknown = set(gen["fueltype"]) - set(emitting) - zero - excluded
    if unknown:
        raise ValueError(f"unclassified EIA fuel types {sorted(unknown)}: add to config/data.toml")
    counted = gen[~gen["fueltype"].isin(excluded)].copy()
    counted["mwh"] = counted["mwh"].clip(lower=0)
    counted["kg"] = counted["mwh"] * counted["fueltype"].map(emitting).fillna(0.0) * 1000.0
    counted["other_mwh"] = counted["mwh"].where(counted["fueltype"] == cfg["uncertain"], 0.0)
    per_hour = counted.groupby("ts_utc")[["mwh", "kg", "other_mwh"]].sum(min_count=1)
    total_kwh = per_hour["mwh"] * 1000.0
    kg_high = per_hour["kg"] + per_hour["other_mwh"] * 1000.0 * emitting[cfg["uncertain_upper_as"]]
    out = pd.DataFrame(
        {
            "kg_co2_per_kwh_low": (per_hour["kg"] / total_kwh).where(total_kwh > 0),
            "kg_co2_per_kwh_high": (kg_high / total_kwh).where(total_kwh > 0),
            "share_other": (per_hour["other_mwh"] / per_hour["mwh"]).where(total_kwh > 0),
        }
    )
    return out.reset_index()


def fill_gaps(series: pd.Series, max_gap_hours: int) -> tuple[pd.Series, pd.Series]:
    """Linearly interpolate interior gaps up to max_gap_hours. Returns (filled, was_imputed)."""
    missing = series.isna()
    run_id = (missing != missing.shift()).cumsum()
    run_len = missing.groupby(run_id).transform("sum")
    if (missing & (run_len > max_gap_hours)).any():
        raise ValueError(f"gap longer than {max_gap_hours} h in carbon intensity")
    filled = series.interpolate(limit_area="inside")
    if filled.isna().any():
        raise ValueError("carbon intensity missing at the start or end of the window")
    return filled, missing


# ------------------------------------------------------------------------------ builders


def fetch_fuel_mix(ctx: Context, cfg: dict, ba: str, start_utc, end_utc) -> tuple[list, str]:
    """All fuel-type rows for a BA, hour-start UTC range [start_utc, end_utc]. Paged."""
    path = raw_dir("eia930") / f"{ba}_{start_utc:%Y%m%dT%H}_{end_utc:%Y%m%dT%H}.json"
    if path.exists() and not ctx.force:
        log.info("cached %s", path)
    else:
        key = require_env("EIA_API_KEY")
        rows, offset = [], 0
        while True:
            params = {
                "api_key": key,
                "frequency": "hourly",
                "data[0]": "value",
                "facets[respondent][]": ba,
                # periods are hour-ending, so shift the requested range forward by one hour
                "start": f"{start_utc + pd.Timedelta(hours=1):%Y-%m-%dT%H}",
                "end": f"{end_utc + pd.Timedelta(hours=1):%Y-%m-%dT%H}",
                "sort[0][column]": "period",
                "sort[0][direction]": "asc",
                "offset": offset,
                "length": cfg["page_size"],
            }
            body = get(ctx.client, f"{cfg['url']}/{cfg['route']}/data/", params=params).json()
            response = body["response"]
            page = response["data"]
            rows.extend(page)
            offset += len(page)
            total = int(response["total"])
            log.info("EIA %s: %d / %d rows", ba, offset, total)
            if offset >= total or not page:
                break
        if len(rows) != total:
            raise ValueError(f"EIA {ba}: got {len(rows)} rows, API reported {total}")
        path.write_text(json.dumps(rows))
    return json.loads(path.read_text()), sha256_file(path)


def generation_frame(rows: list[dict]) -> pd.DataFrame:
    df = pd.DataFrame(rows)
    units = set(df["value-units"])
    if units != {"megawatthours"}:
        raise ValueError(f"unexpected EIA units {units}")
    return pd.DataFrame(
        {
            "ba": df["respondent"],
            "ts_utc": eia_period_to_hour_start(df["period"]),
            "fueltype": df["fueltype"],
            "mwh": pd.to_numeric(df["value"], errors="coerce"),
        }
    )


def eia_carbon(
    ctx: Context, cfg: dict, site: dict, window: Window
) -> tuple[pd.DataFrame, pd.DataFrame]:
    c = cfg["eia930"]
    ba = site["carbon"]["eia_ba"]
    hours = local_hours(window.start, window.end, site["timezone"])
    rows, digest = fetch_fuel_mix(ctx, c, ba, hours["ts_utc"].min(), hours["ts_utc"].max())
    gen = generation_frame(rows)
    gen = gen[gen["ts_utc"].between(hours["ts_utc"].min(), hours["ts_utc"].max())]
    intensity = hourly_intensity(gen, c)
    df = hours.merge(intensity, on="ts_utc", how="left", validate="one_to_one")
    df["kg_co2_per_kwh_low"], df["is_imputed"] = fill_gaps(
        df["kg_co2_per_kwh_low"], c["max_gap_hours"]
    )
    df["kg_co2_per_kwh_high"], _ = fill_gaps(df["kg_co2_per_kwh_high"], c["max_gap_hours"])
    df["share_other"] = df["share_other"].fillna(0.0)
    source = f"eia930:{ba}"
    df = df.assign(
        site_id=site["site_id"], resolution="hourly", ba=ba, source=source, is_synthetic=False
    )
    ctx.add_source(
        SourceRecord(
            dataset="carbon",
            source=source,
            title=f"{c['title']} ({ba})",
            url=c["browser_url"],
            licence=c["licence"],
            citation=c["citation"],
            sha256=digest,
            note=(
                f"Generation-based intensity for BA {ba}; emission factors: "
                f"{c['emission_factors_citation']}. {c['note']} "
                f"{int(df['is_imputed'].sum())} hour(s) interpolated."
            ),
        )
    )
    gen_out = gen.assign(source=source, is_synthetic=False)
    return df[CARBON_COLUMNS], gen_out


def published_constant_carbon(ctx: Context, site: dict, window: Window) -> pd.DataFrame:
    c = site["carbon"]
    hours = local_hours(window.start, window.end, site["timezone"])
    df = hours.assign(
        site_id=site["site_id"],
        kg_co2_per_kwh_low=float(c["kg_co2_per_kwh"]),  # one published value: no range
        kg_co2_per_kwh_high=float(c["kg_co2_per_kwh"]),
        resolution="annual_average",
        ba=pd.NA,
        is_imputed=False,
        share_other=np.nan,
        source=c["source"],
        is_synthetic=False,
    )
    ctx.add_source(
        SourceRecord(
            dataset="carbon",
            source=c["source"],
            title=c["title"],
            url=c["url"],
            licence=c["licence"],
            citation=c["citation"],
            note=f"Annual average applied to every hour (no hourly data). {c['note']}",
        )
    )
    return df[CARBON_COLUMNS]


def build_carbon(
    ctx: Context, cfg: dict, sites: list[dict], window: Window
) -> tuple[pd.DataFrame, pd.DataFrame]:
    frames, generation = [], []
    for site in sites:
        kind = site["carbon"]["kind"]
        if kind == "eia930":
            df, gen = eia_carbon(ctx, cfg, site, window)
            frames.append(df)
            generation.append(gen)
        elif kind == "published_annual":
            frames.append(published_constant_carbon(ctx, site, window))
        else:
            raise ValueError(f"{site['site_id']}: unknown carbon kind {kind!r}")
    gen = pd.concat(generation, ignore_index=True).drop_duplicates(["ba", "ts_utc", "fueltype"])
    return pd.concat(frames, ignore_index=True), gen
