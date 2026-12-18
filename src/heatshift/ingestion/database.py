"""Build data/heatshift.duckdb from the processed Parquet files."""

from __future__ import annotations

import logging

import duckdb
import pandas as pd

from heatshift.paths import db_path, processed_dir

log = logging.getLogger("heatshift.ingestion")

TABLES = {
    "requests": "AI request traces (BurstGPT, Azure LLM Inference 2023). One row per request.",
    "weather": "Hourly 2 m temperature and relative humidity per site (Open-Meteo, ERA5).",
    "weather_forecast": (
        "Archived day-ahead forecasts of temperature and humidity per site and lead day"
        " (Open-Meteo Previous Runs, ECMWF IFS)."
    ),
    "prices": "Hourly electricity energy price per site, USD/kWh (energy charges only).",
    "carbon": "Hourly grid carbon intensity per site, kg CO2/kWh, as a low-high range.",
    "grid_generation": "EIA-930 hourly net generation by fuel type per balancing authority.",
    "sites": "Sites: location, grid region, tariff, water price, water stress.",
    "gpu_profile": (
        "GPU profile per variant, model, power cap, batch size. PLACEHOLDER until Phase 2."
    ),
    "trace_alignment": "How the BurstGPT trace is mapped onto the calendar (an assumption).",
    "sources": "Provenance: URL, licence, citation, checksum and notes for every input.",
}


def load_processed() -> dict[str, pd.DataFrame]:
    return {name: pd.read_parquet(processed_dir() / f"{name}.parquet") for name in TABLES}


def build_database() -> None:
    target = db_path()
    tmp = target.with_suffix(".duckdb.tmp")
    tmp.unlink(missing_ok=True)
    with duckdb.connect(str(tmp)) as con:
        for name, comment in TABLES.items():
            path = processed_dir() / f"{name}.parquet"
            con.execute(f"CREATE TABLE {name} AS SELECT * FROM read_parquet(?)", [str(path)])
            con.execute(f"COMMENT ON TABLE {name} IS '{comment.replace(chr(39), chr(39) * 2)}'")
            n = con.execute(f"SELECT count(*) FROM {name}").fetchone()[0]
            log.info("table %-16s %10d rows", name, n)
    tmp.replace(target)
    log.info("wrote %s", target)
