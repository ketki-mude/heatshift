"""Archived day-ahead weather forecasts per site from Open-Meteo's Previous Runs API (D55).

For each valid hour, `<variable>_previous_dayN` is the value a model run issued 24 x N hours
earlier predicted for that hour. The rolling planner (Phase 5) uses, for an hour L hours ahead
of the decision, the forecast with N = max(1, ceil(L / 24)), so it never sees a forecast issued
after the decision. One fixed model (ECMWF IFS 0.25 deg), the same family as the ERA5
reanalysis that stands in for the actual weather.

Rows: one per site, valid hour and lead (days). Real data: `is_synthetic = False`.
"""

from __future__ import annotations

import json
import logging

import pandas as pd

from heatshift.config import Window
from heatshift.ingestion.common import Context, SourceRecord, get, local_hours, sha256_file
from heatshift.paths import raw_dir

log = logging.getLogger("heatshift.ingestion")

FORECAST_COLUMNS = [
    "site_id",
    "ts_utc",
    "ts_local",
    "lead_days",
    "temp_c",
    "rh_pct",
    "model",
    "source",
    "is_synthetic",
]


def hourly_variables(variables: list[str], lead_days: list[int]) -> list[str]:
    return [f"{v}_previous_day{n}" for n in lead_days for v in variables]


def parse_previous_runs(
    payload: dict, site: dict, window: Window, lead_days: list[int], model: str, source: str
) -> pd.DataFrame:
    """Turn a Previous Runs response (requested in the site's timezone) into long rows."""
    if payload.get("timezone") != site["timezone"]:
        raise ValueError(f"{site['site_id']}: response timezone {payload.get('timezone')}")
    units, hourly = payload["hourly_units"], payload["hourly"]
    times = pd.to_datetime(hourly["time"], format="%Y-%m-%dT%H:%M")
    grid = local_hours(window.start, window.end, site["timezone"])
    frames = []
    for n in lead_days:
        t_key, h_key = f"temperature_2m_previous_day{n}", f"relative_humidity_2m_previous_day{n}"
        if units.get(t_key) != "°C" or units.get(h_key) != "%":
            raise ValueError(f"{site['site_id']}: unexpected units for lead {n}: {units}")
        got = pd.DataFrame(
            {
                "ts_local": times,
                "temp_c": pd.to_numeric(hourly[t_key], errors="coerce"),
                "rh_pct": pd.to_numeric(hourly[h_key], errors="coerce"),
            }
        )
        df = grid.merge(got, on="ts_local", how="left", validate="one_to_one")
        df["lead_days"] = n
        frames.append(df)
    out = pd.concat(frames, ignore_index=True)
    out.insert(0, "site_id", site["site_id"])
    out["model"] = model
    out["source"] = source
    out["is_synthetic"] = False
    return out[FORECAST_COLUMNS]


def build_weather_forecast(
    ctx: Context, cfg: dict, sites: list[dict], window: Window
) -> pd.DataFrame:
    c = cfg["open_meteo_previous_runs"]
    frames = []
    for site in sites:
        path = (
            raw_dir("open_meteo_previous_runs")
            / f"{site['site_id']}_{c['model']}_{window.start}_{window.end}.json"
        )
        params = {
            "latitude": site["latitude"],
            "longitude": site["longitude"],
            "start_date": window.start.isoformat(),
            "end_date": window.end.isoformat(),
            "hourly": ",".join(hourly_variables(c["variables"], c["lead_days"])),
            "models": c["model"],
            "timezone": site["timezone"],
        }
        if path.exists() and not ctx.force:
            log.info("cached %s", path)
        else:
            response = get(ctx.client, c["url"], params=params)
            path.write_text(json.dumps(response.json(), indent=1))
        payload = json.loads(path.read_text())
        source = f"{c['source']}:{c['model']}:{site['site_id']}"
        df = parse_previous_runs(payload, site, window, c["lead_days"], c["model"], source)
        frames.append(df)
        missing = df.groupby("lead_days")["temp_c"].apply(lambda s: int(s.isna().sum()))
        ctx.add_source(
            SourceRecord(
                dataset="weather_forecast",
                source=source,
                title=c["title"],
                url=c["url"],
                licence=c["licence"],
                citation=c["citation"],
                sha256=sha256_file(path),
                note=(
                    f"Model {c['model']}; nearest grid cell ({payload['latitude']},"
                    f" {payload['longitude']}); missing hours per lead day: {missing.to_dict()}."
                ),
            )
        )
    return pd.concat(frames, ignore_index=True)
