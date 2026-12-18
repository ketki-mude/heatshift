"""Run the data pipeline: `python -m heatshift.ingestion` (what `make data` runs).

Downloads are cached in data/raw/; use --force to download again.
"""

from __future__ import annotations

import argparse
import logging
import sys

import pandas as pd

from heatshift import config
from heatshift.ingestion import validate
from heatshift.ingestion.carbon import build_carbon
from heatshift.ingestion.common import (
    Context,
    configure_logging,
    http_client,
    sources_frame,
    write_parquet,
)
from heatshift.ingestion.database import build_database, load_processed
from heatshift.ingestion.gpu_profile import build_gpu_profile
from heatshift.ingestion.sites import build_sites
from heatshift.ingestion.tariffs import build_prices
from heatshift.ingestion.traces import build_requests
from heatshift.ingestion.weather import build_weather
from heatshift.ingestion.weather_forecast import build_weather_forecast

log = logging.getLogger("heatshift.ingestion")


def run(force: bool = False) -> list[str]:
    data_cfg = config.load("data")
    window = config.load_window(data_cfg)
    sites = config.load_sites()
    with http_client() as client:
        ctx = Context(client=client, force=force)
        requests, alignment = build_requests(ctx, data_cfg, window)
        write_parquet(requests, "requests")
        write_parquet(pd.DataFrame([alignment]), "trace_alignment")
        write_parquet(build_weather(ctx, data_cfg, sites, window), "weather")
        write_parquet(build_weather_forecast(ctx, data_cfg, sites, window), "weather_forecast")
        write_parquet(build_prices(ctx, data_cfg, sites, window), "prices")
        carbon, generation = build_carbon(ctx, data_cfg, sites, window)
        write_parquet(carbon, "carbon")
        write_parquet(generation, "grid_generation")
        write_parquet(build_sites(ctx, sites), "sites")
        write_parquet(build_gpu_profile(ctx, config.load("gpu_placeholder")), "gpu_profile")
        write_parquet(sources_frame(ctx.sources), "sources")
    build_database()
    return validate.validate_all(load_processed(), window)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", action="store_true", help="download every source again")
    args = parser.parse_args(argv)
    configure_logging()
    problems = run(force=args.force)
    if problems:
        for problem in problems:
            log.error("validation: %s", problem)
        return 1
    log.info("validation passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
