"""Hourly 2 m temperature and relative humidity per site from the Open-Meteo historical API.

A fixed reanalysis model (ERA5, 0.25 deg) is requested instead of "best_match" so that the same
request returns the same data later. Values are instantaneous at the top of each hour.
"""

from __future__ import annotations

import json
import logging

import pandas as pd

from heatshift.config import Window
from heatshift.ingestion.common import Context, SourceRecord, get, local_hours, sha256_file
from heatshift.paths import raw_dir

log = logging.getLogger("heatshift.ingestion")

WEATHER_COLUMNS = [
    "site_id",
    "ts_utc",
    "ts_local",
    "temp_c",
    "rh_pct",
    "grid_latitude",
    "grid_longitude",
    "source",
    "is_synthetic",
]


def parse_open_meteo(payload: dict, site: dict, window: Window, source: str) -> pd.DataFrame:
    """Turn an Open-Meteo archive response (requested in the site's timezone) into rows."""
    if payload.get("timezone") != site["timezone"]:
        raise ValueError(f"{site['site_id']}: response timezone {payload.get('timezone')}")
    units = payload["hourly_units"]
    if units["temperature_2m"] != "°C" or units["relative_humidity_2m"] != "%":
        raise ValueError(f"{site['site_id']}: unexpected units {units}")
    hourly = payload["hourly"]
    got = pd.DataFrame(
        {
            "ts_local": pd.to_datetime(hourly["time"], format="%Y-%m-%dT%H:%M"),
            "temp_c": pd.to_numeric(hourly["temperature_2m"], errors="coerce"),
            "rh_pct": pd.to_numeric(hourly["relative_humidity_2m"], errors="coerce"),
        }
    )
    grid = local_hours(window.start, window.end, site["timezone"])
    df = grid.merge(got, on="ts_local", how="left", validate="one_to_one")
    df.insert(0, "site_id", site["site_id"])
    df["grid_latitude"] = float(payload["latitude"])
    df["grid_longitude"] = float(payload["longitude"])
    df["source"] = source
    df["is_synthetic"] = False
    return df[WEATHER_COLUMNS]


def build_weather(ctx: Context, cfg: dict, sites: list[dict], window: Window) -> pd.DataFrame:
    c = cfg["open_meteo"]
    frames = []
    for site in sites:
        path = raw_dir("open_meteo") / f"{site['site_id']}_{window.start}_{window.end}.json"
        params = {
            "latitude": site["latitude"],
            "longitude": site["longitude"],
            "start_date": window.start.isoformat(),
            "end_date": window.end.isoformat(),
            "hourly": ",".join(c["variables"]),
            "models": c["model"],
            "timezone": site["timezone"],
        }
        if path.exists() and not ctx.force:
            log.info("cached %s", path)
        else:
            response = get(ctx.client, c["url"], params=params)
            path.write_text(json.dumps(response.json(), indent=1))
        payload = json.loads(path.read_text())
        source = f"{c['source']}:{site['site_id']}"
        frames.append(parse_open_meteo(payload, site, window, source=source))
        ctx.add_source(
            SourceRecord(
                dataset="weather",
                source=source,
                title=c["title"],
                url=c["url"] + "?" + "&".join(f"{k}={v}" for k, v in params.items()),
                licence=c["licence"],
                citation=c["citation"],
                sha256=sha256_file(path),
                note=(
                    f"Model {c['model']}; nearest grid cell "
                    f"({payload['latitude']}, {payload['longitude']})."
                ),
            )
        )
    return pd.concat(frames, ignore_index=True)
