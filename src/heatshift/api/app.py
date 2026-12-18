"""HeatShift API (Phase 6): read-only JSON over the committed results.

Run: `uv run python -m heatshift.api` (or `make dev` for the API and the dashboard together).
Docs: /api/docs. Every response with result rows also carries the labels those rows need
(SIMULATED, PROVISIONAL, synthetic batch labels), chosen from their flags (D5, D53).

Environment:
    HEATSHIFT_RESULTS_DIR   results folder (default <repo>/results)
    HEATSHIFT_CORS_ORIGINS  comma-separated origins allowed to call the API from a browser
                            (only needed when the dashboard is served from another origin)
    HEATSHIFT_UI_DIR        built dashboard to serve at / (default <repo>/ui/dist, if built)
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Annotated

import numpy as np
import pandas as pd
from fastapi import APIRouter, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from heatshift import __version__, paths
from heatshift.api.store import ResultsStore, records
from heatshift.experiments import common

FORECAST_KEPT_METRICS = ("facility_kwh", "weighted_cost_usd")
REAL_FORECAST_MODES = ("rolling_lightgbm", "rolling_seasonal_naive")


def _origins() -> list[str]:
    raw = os.environ.get("HEATSHIFT_CORS_ORIGINS", "")
    return [o.strip().rstrip("/") for o in raw.split(",") if o.strip()]


def _ui_dir(ui_dir: Path | None) -> Path | None:
    d = ui_dir or Path(os.environ.get("HEATSHIFT_UI_DIR", paths.REPO_ROOT / "ui" / "dist"))
    return d if (d / "index.html").exists() else None


def _close(series: pd.Series, value: float) -> pd.Series:
    return pd.Series(np.isclose(series.astype(float), value), index=series.index)


def _rows(df: pd.DataFrame) -> dict:
    return {"rows": records(df), "labels": common.result_labels(df), "count": len(df)}


def create_app(results_dir: Path | None = None, ui_dir: Path | None = None) -> FastAPI:
    store = ResultsStore.load(results_dir or paths.results_dir())
    meta = store.meta
    site_ids = [s["site_id"] for s in meta["sites"]]
    sweep_prices = [float(p) for p in meta["carbon_sweep_prices"]]
    default = meta["default"]

    app = FastAPI(
        title="HeatShift API",
        version=__version__,
        description="Read-only access to HeatShift's simulated benchmark results.",
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    app.add_middleware(GZipMiddleware, minimum_size=1000)
    if origins := _origins():
        app.add_middleware(
            CORSMiddleware, allow_origins=origins, allow_methods=["GET"], allow_headers=["*"]
        )
    api = APIRouter(prefix="/api")

    def check_site(site_id: str | None) -> None:
        if site_id is not None and site_id not in site_ids:
            raise HTTPException(404, f"Unknown site {site_id!r}. Sites: {', '.join(site_ids)}.")

    def default_rows() -> pd.DataFrame:
        s = store.summary
        return s[
            (s["run_group"] == "grid")
            & _close(s["load"], default["peak_load"])
            & _close(s["batch_share"], default["batch_share"])
            & (s["profile_id"] == default["profile"])
        ]

    @api.get("/health")
    def health() -> dict:
        return {"status": "ok", "version": __version__, "summary_rows": len(store.summary)}

    @api.get("/meta")
    def get_meta() -> dict:
        return {
            **meta,
            "policy_names": common.POLICY_NAMES,
            "change_policies": list(common.CHANGE_POLICIES),
            "metrics": [
                {"id": k, "name": name, "unit": unit} for k, (name, unit) in common.METRICS.items()
            ],
            "mode_names": common.MODE_NAMES,
            "labels": common.result_labels(store.summary),
            "forecast_available": store.forecast_summary is not None,
        }

    @api.get("/summary")
    def summary(
        run_group: str | None = None,
        run_name: str | None = None,
        site_id: str | None = None,
        policy: str | None = None,
        profile_id: str | None = None,
        load: float | None = None,
        batch_share: float | None = None,
        carbon_price: float | None = None,
    ) -> dict:
        check_site(site_id)
        s = store.summary
        mask = pd.Series(True, index=s.index)
        for col, val in (
            ("run_group", run_group),
            ("run_name", run_name),
            ("site_id", site_id),
            ("policy", policy),
            ("profile_id", profile_id),
        ):
            if val is not None:
                mask &= s[col] == val
        for col, num in (
            ("load", load),
            ("batch_share", batch_share),
            ("carbon_price_usd_per_t", carbon_price),
        ):
            if num is not None:
                mask &= _close(s[col], num)
        return _rows(s[mask])

    @api.get("/default")
    def get_default() -> dict:
        return {**_rows(default_rows()), "default": default}

    @api.get("/carbon-sweep")
    def carbon_sweep(site_id: str | None = None) -> dict:
        check_site(site_id)
        s = store.summary[store.summary["run_group"] == "carbon_sweep"]
        if site_id is not None:
            s = s[s["site_id"] == site_id]
        return {**_rows(s), "prices": sweep_prices}

    @api.get("/whatif")
    def whatif(site_id: str, carbon_price: float) -> dict:
        """One site at one carbon price. Only prices that were simulated are served: the
        dashboard's what-if control snaps to them, and nothing is interpolated."""
        check_site(site_id)
        if not any(np.isclose(carbon_price, p) for p in sweep_prices):
            simulated = ", ".join(f"{p:g}" for p in sweep_prices)
            raise HTTPException(
                404,
                f"Carbon price {carbon_price:g} USD/t was not simulated. Simulated: {simulated}.",
            )
        s = store.summary
        rows = s[
            (s["run_group"] == "carbon_sweep")
            & (s["site_id"] == site_id)
            & _close(s["carbon_price_usd_per_t"], carbon_price)
        ]
        run_ids = rows["run_id"].unique().tolist()
        return {
            **_rows(rows),
            "site_id": site_id,
            "carbon_price": carbon_price,
            "run_id": run_ids[0] if run_ids else None,
        }

    @api.get("/hourly")
    def hourly(run_id: str, policy: Annotated[list[str] | None, Query()] = None) -> dict:
        h = store.hourly[store.hourly["run_id"] == run_id]
        if h.empty:
            raise HTTPException(
                404,
                f"No hourly results for run {run_id!r}. Hourly results are kept for the standard"
                " grid and the carbon-price sweep.",
            )
        if policy:
            h = h[h["policy"].isin(policy)]
        rows = store.summary[store.summary["run_id"] == run_id]
        return {
            "rows": records(h.drop(columns="run_id")),
            "labels": common.result_labels(rows),
            "run_id": run_id,
            "count": len(h),
        }

    @api.get("/sensitivity")
    def sensitivity() -> dict:
        s = store.summary[store.summary["run_group"] == "sensitivity"]
        return {
            **_rows(s),
            "default": records(default_rows()),
            "runs": meta.get("sensitivity", {}),
        }

    @api.get("/forecast")
    def forecast() -> dict:
        fs, acc = store.forecast_summary, store.forecast_accuracy
        if fs is None:
            raise HTTPException(404, "No forecast results: run `make forecast`.")
        prices = sorted(fs["carbon_price_usd_per_t"].unique().tolist())
        kept = []
        for metric in FORECAST_KEPT_METRICS:
            for price in prices:
                k = common.kept(fs, metric, price)
                k.insert(0, "carbon_price_usd_per_t", price)
                k.insert(0, "metric", metric)
                kept.append(k)
        real = fs[fs["mode"].isin(REAL_FORECAST_MODES)]
        margin = real["peak_margin"].dropna() if "peak_margin" in real.columns else real.iloc[:0, 0]
        return {
            **_rows(fs),
            # Extra headroom for the forecast busiest 5 minutes, real-forecast modes (D63).
            "peak_margin": float(margin.max()) if len(margin) else None,
            "kept": records(pd.concat(kept, ignore_index=True)),
            "accuracy": [] if acc is None else records(acc),
            "mode_names": common.MODE_NAMES,
            "series_names": common.SERIES_NAMES,
            "variable_names": common.VARIABLE_NAMES,
            "carbon_prices": prices,
        }

    app.include_router(api)

    if (dist := _ui_dir(ui_dir)) is not None:
        app.mount("/", StaticFiles(directory=dist, html=True), name="ui")
    else:

        @app.get("/", include_in_schema=False)
        def root() -> RedirectResponse:
            return RedirectResponse("/api/docs")

    return app
