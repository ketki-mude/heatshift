"""Phase 5 benchmark: how much of the perfect-forecast saving survives real forecasts (D55).

`python -m heatshift.experiments.forecast_benchmark` (or `make forecast`), at the default point
of config/benchmark.toml for every site, runs the modes of config/forecast.toml:

- perfect: one plan for the whole week with a perfect forecast (as in Phase 4);
- rolling_perfect: re-planned every hour over a 48 h window, perfect forecast;
- rolling_lightgbm / rolling_seasonal_naive: re-planned every hour with archived weather
  forecasts, seasonal-naive carbon, known tariffs and the named traffic forecast.

The baseline needs no forecast (full power, run immediately), so every mode is compared with
the same baseline run. Writes results/forecast_summary.parquet (one row per site, carbon price,
mode and policy), results/forecast_hourly.parquet (carbon price $0) and
results/forecast_accuracy.parquet (forecast errors) and results/forecast_margin.parquet (the
peak-margin sweep, D63), then rebuilds the report.
"""

from __future__ import annotations

import argparse
import logging
import time

import numpy as np
import pandas as pd

from heatshift import config
from heatshift.engine import cooling as cooling_mod
from heatshift.engine import metrics, rolling
from heatshift.engine import scenario as scenario_mod
from heatshift.engine.gpu import GpuModel
from heatshift.engine.inputs import Economics, load_site_inputs
from heatshift.engine.planner import PlannerSettings, plan_inputs
from heatshift.engine.policies import POLICIES
from heatshift.engine.scenario import Scenario
from heatshift.engine.workload import load_requests
from heatshift.experiments.benchmark import RESULTS_DIR, add_changes, power_exponent
from heatshift.forecasting import site as site_fc
from heatshift.forecasting import traffic

log = logging.getLogger(__name__)

SCENARIO_TAGS = (
    "site_id",
    "load_basis",
    "load",
    "full_power_utilisation_pct",
    "batch_share",
    "batch_share_achieved",
    "labelling",
    "facility",
    "air_path",
    "max_dew_point_c",
    "host_busy_w_per_gpu",
    "host_idle_w_per_gpu",
    "water_stress_score",
    "cap_results_provisional",
    "carbon_price_usd_per_t",
)
LEAD_BUCKETS = ((0, 24, "0-23 h"), (24, 48, "24-47 h"))


def gpu_forecasts(
    label: str, gpu: GpuModel, mats: dict[str, np.ndarray], kappa_hw: np.ndarray
) -> rolling.Forecasts:
    """Token forecasts (H, W) -> GPU-second forecasts (H, W, C) for the planner."""
    H, W = mats["int_prompt"].shape
    C = gpu.n_caps
    ip, io = mats["int_prompt"].ravel(), mats["int_output"].ravel()
    tot = ip + io
    share_p = np.divide(ip, tot, out=np.zeros_like(tot), where=tot > 0)
    peak = mats["int_peak"].ravel()

    def gs(p, o, mode):
        return np.nan_to_num(gpu.gpu_seconds(p, o, mode)).reshape(H, W, C)

    return rolling.Forecasts(
        label,
        kappa_hw,
        gs(ip, io, "interactive"),
        gs(peak * share_p, peak * (1 - share_p), "interactive"),
        gs(mats["batch_prompt"].ravel(), mats["batch_output"].ravel(), "batch"),
    )


def _bucket_rows(kind, series, model, site, fc, actual, valid) -> list[dict]:
    rows = []
    W = fc.shape[1]
    lead = np.broadcast_to(np.arange(W), fc.shape)
    for lo, hi, name in (*LEAD_BUCKETS, (0, W, "all")):
        m = valid & (lead >= lo) & (lead < hi)
        rows.append(
            {
                "kind": kind,
                "series": series,
                "model": model,
                "site_id": site,
                "lead": name,
                "metric": "wape",
                "value": traffic.wape(fc[m], actual[m]),
                "n": int(m.sum()),
            }
        )
    return rows


def valid_pairs(H: int, W: int, A: int, last: int) -> np.ndarray:
    """Decision hours in the week and valid hours before `last` (exclusive)."""
    tau = np.arange(H)[:, None]
    t = tau + np.arange(W)[None, :]
    return (tau < A) & (t < last)


def run_site(site_id: str, cfg: dict, fc_cfg: dict, traffic_cache: dict) -> tuple:
    d = cfg["default"]
    window = int(fc_cfg["rolling"]["window_hours"])
    margin = int(fc_cfg["weather"]["availability_margin_hours"])
    peak_margin = float(fc_cfg["rolling"]["peak_margin"])
    sim_cfg = config.load("simulation")
    settings = PlannerSettings.from_config(sim_cfg)
    rows, hourly, acc, sweep = [], [], [], []
    for cp in fc_cfg["runs"]["carbon_prices"]:
        modes = fc_cfg["runs"]["modes"] if cp == 0 else fc_cfg["runs"]["modes_with_carbon_price"]
        sc = Scenario(
            site_id,
            d["peak_load"],
            d["batch_share"],
            profile_id=d["profile"],
            carbon_price_usd_per_t=float(cp),
            policies=POLICIES,
        )
        res = scenario_mod.run(sc)
        w, gpu, site = res.workload, res.gpu, res.site
        H, A = w.n_hours, w.n_week_hours
        econ = Economics.from_config(config.load("economics"), float(cp))
        params = cooling_mod.CoolingParams.from_config(config.load("cooling"))
        pi = plan_inputs(w, gpu, settings.n_gpus)
        tags = res.summary.iloc[0][list(SCENARIO_TAGS)].to_dict()

        # forecasts that do not depend on the traffic model
        weather = site_fc.load_weather_forecasts(site_id, w.start, H)
        hist = load_site_inputs(site_id, w.start - pd.Timedelta(hours=48), H + 48)
        c_high = site_fc.carbon_naive(hist.carbon_high_kg_per_kwh, 48, H, window)
        c_low = site_fc.carbon_naive(hist.carbon_low_kg_per_kwh, 48, H, window)
        kappa_fc = site_fc.kappa_forecast(
            site, econ, params, weather, c_high, c_low, window, margin
        )
        kappa_true = rolling.kappa_rows(res.cost_per_it_kwh, window)

        key = (w.labelling, w.batch_share_target, round(w.scale, 12))
        if key not in traffic_cache:
            traffic_cache[key] = build_traffic(w, sim_cfg, fc_cfg, window)
        mats = traffic_cache[key]

        if cp == 0:  # forecast accuracy, once per site
            valid_w = valid_pairs(H, window, A, H)
            for s in traffic.SERIES:
                last = A if s.startswith("batch") else H
                ok = valid_pairs(H, window, A, last)
                actual = mats["actual"][s]
                for m in fc_cfg["traffic"]["models"]:
                    acc += _bucket_rows("traffic", s, m, site_id, mats[m][s], actual, ok)
            for bound, fc, true in (
                ("high", c_high, rolling.kappa_rows(site.carbon_high_kg_per_kwh, window)),
                ("low", c_low, rolling.kappa_rows(site.carbon_low_kg_per_kwh, window)),
            ):
                acc += _bucket_rows(
                    "carbon", f"carbon_{bound}", "seasonal_naive_daily", site_id, fc, true, valid_w
                )
            acc += _bucket_rows(
                "planning_cost", "kappa", "forecast", site_id, kappa_fc, kappa_true, valid_w
            )
            for _, r in site_fc.weather_errors(site, weather).iterrows():
                for metric in ("mae", "bias"):
                    acc.append(
                        {
                            "kind": "weather",
                            "series": r["variable"],
                            "model": "ecmwf_ifs025_previous_runs",
                            "site_id": site_id,
                            "lead": f"day {r['lead_days']}",
                            "metric": metric,
                            "value": r[metric],
                            "n": int(r["n"]),
                        }
                    )

        real_labels = ("ecmwf_ifs025_previous_runs", "seasonal_naive_daily")

        def summarise(
            sims,
            run_id,
            group,
            mode,
            labels,
            pm,
            w=w,
            site=site,
            res=res,
            econ=econ,
            gpu=gpu,
            tags=tags,
        ):
            out = []
            for p in POLICIES:
                m = metrics.summarise(sims[p], w, site, res.cooling, econ, gpu)
                m |= tags | {
                    "run_id": run_id,
                    "run_group": group,
                    "mode": mode,
                    "forecast_traffic": labels[0],
                    "forecast_weather": labels[1],
                    "forecast_carbon": labels[2],
                    "window_hours": None if mode == "perfect" else window,
                    "peak_margin": pm,
                    "profile_id": d["profile"],
                    "power_exponent": power_exponent(d["profile"]),
                }
                out.append(m)
            return out

        for mode in modes:
            t0 = time.perf_counter()
            pm = 0.0
            if mode == "perfect":
                sims = res.sims
                labels = ("perfect", "perfect", "perfect")
            else:
                if mode == "rolling_perfect":
                    fc = rolling.perfect_forecasts(w, gpu, res.cost_per_it_kwh, window)
                    labels = ("perfect", "perfect", "perfect")
                else:
                    model = mode.removeprefix("rolling_")
                    pm = peak_margin
                    fc = rolling.with_peak_margin(
                        gpu_forecasts(mode, gpu, mats[model], kappa_fc), pm
                    )
                    labels = (model, *real_labels)
                sims = {"baseline": res.sims["baseline"]} | rolling.run_all(
                    w, gpu, pi, fc, settings
                )
            run_id = f"forecast:{mode}:{site_id}:carbon{cp:g}"
            rows += summarise(sims, run_id, "forecast", mode, labels, pm)
            if cp == 0:
                for p in POLICIES:
                    h = metrics.hourly(sims[p], w, site, res.cooling)
                    hourly.append(h.assign(run_id=run_id, mode=mode, site_id=site_id))
            log.info("%s %s carbon %g: %.0f s", site_id, mode, cp, time.perf_counter() - t0)

        if cp == 0:  # the peak-margin sweep (D63)
            for mode in fc_cfg["runs"]["peak_margin_sweep_modes"]:
                model = mode.removeprefix("rolling_")
                base_fc = gpu_forecasts(mode, gpu, mats[model], kappa_fc)
                for pm in fc_cfg["runs"]["peak_margin_sweep"]:
                    t0 = time.perf_counter()
                    fc = rolling.with_peak_margin(base_fc, float(pm))
                    sims = {"baseline": res.sims["baseline"]} | rolling.run_all(
                        w, gpu, pi, fc, settings
                    )
                    run_id = f"margin:{mode}:{site_id}:m{pm:g}"
                    sweep += summarise(
                        sims, run_id, "peak_margin_sweep", mode, (model, *real_labels), float(pm)
                    )
                    log.info("%s %s margin %g: %.0f s", site_id, mode, pm, time.perf_counter() - t0)
    return rows, hourly, acc, sweep


def build_traffic(w, sim_cfg: dict, fc_cfg: dict, window: int):
    t_cfg = fc_cfg["traffic"]
    start = pd.Timestamp(w.start)
    history_start = pd.Timestamp(t_cfg["history_start"])
    reqs = load_requests(history_start, start)
    hist = traffic.history_series(
        reqs,
        history_start,
        start,
        step_s=w.step_s,
        batch_share=w.batch_share_target,
        labelling=w.labelling,
        seed=int(sim_cfg["workload"]["seed"]),
        scale=w.scale,
    )
    tdata = traffic.TrafficData.build(hist, traffic.hourly_series(w))
    models = traffic.train_lightgbm(tdata, window, dict(t_cfg["lightgbm"]))
    mats = {
        "actual": traffic.actual_matrices(tdata, window),
        "seasonal_naive": traffic.forecast_matrices(tdata, window, "seasonal_naive"),
        "lightgbm": traffic.forecast_matrices(tdata, window, "lightgbm", models),
    }
    return mats


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--sites", nargs="*", help="default: every site in config/benchmark.toml")
    p.add_argument("--no-report", action="store_true")
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    cfg, fc_cfg = config.load("benchmark"), config.load("forecast")
    sites = args.sites or cfg["grid"]["sites"]
    rows, hourly, acc, sweep, cache = [], [], [], [], {}
    for s in sites:
        r, h, a, m = run_site(s, cfg, fc_cfg, cache)
        rows += r
        hourly += h
        acc += a
        sweep += m
    summary = add_changes(pd.DataFrame(rows))
    out = RESULTS_DIR
    summary.to_parquet(out / "forecast_summary.parquet", index=False, compression="zstd")
    add_changes(pd.DataFrame(sweep)).to_parquet(
        out / "forecast_margin.parquet", index=False, compression="zstd"
    )
    pd.concat(hourly, ignore_index=True).to_parquet(
        out / "forecast_hourly.parquet", index=False, compression="zstd"
    )
    pd.DataFrame(acc).to_parquet(out / "forecast_accuracy.parquet", index=False, compression="zstd")
    log.info("Wrote forecast results (%d summary rows)", len(summary))
    if not args.no_report:
        from heatshift.experiments import report

        report.build(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
