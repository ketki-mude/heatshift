"""Run one scenario: one site, load and batch share, all policies, on the same inputs.

    uv run python -m heatshift.engine --site phoenix --load 0.8 --batch-share 0.30

Every result is SIMULATED. While the GPU profile is the placeholder, every output says so
(`gpu_profile_is_synthetic`), and batch labels are always synthetic.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from functools import lru_cache

import duckdb
import numpy as np
import pandas as pd

from heatshift import config
from heatshift.engine import cooling as cooling_mod
from heatshift.engine import metrics, policies
from heatshift.engine.gpu import GpuModel, build_gpu_model
from heatshift.engine.inputs import (
    Economics,
    SiteInputs,
    cost_per_it_kwh,
    load_site_inputs,
    weighted_water_usd_per_l,
)
from heatshift.engine.planner import Plan, PlannerSettings, plan_inputs
from heatshift.engine.simulator import SimResult, simulate
from heatshift.engine.workload import (
    Workload,
    build_workload,
    full_power_utilisation,
    interactive_headroom_load,
    load_requests,
    scale_load,
)
from heatshift.paths import db_path


@dataclass(frozen=True)
class Scenario:
    site_id: str
    load: float  # share of the latency headroom at the busiest step, or average utilisation
    batch_share: float
    load_basis: str = "peak"  # "peak" (D43) or "average" (the brief's D14 definition)
    labelling: str | None = None  # None: config default ("burst_aware", D42)
    carbon_price_usd_per_t: float | None = None  # None: config default
    facility: str | None = None  # None: config default
    profile_id: str | None = None  # None: the default profile
    policies: tuple[str, ...] = policies.POLICIES
    # Sensitivity switches (D50-D52); None / False = the config default.
    air_path: str | None = None  # "cost" or "fixed_rule"
    max_dew_point_c: float | None = None  # e.g. 21 for the ASHRAE A2 limit
    host_idle_share: float | None = None  # idle / busy host power; 1.0 = constant host power
    water_stress_score: float | None = None  # override the site's Aqueduct score


@dataclass
class ScenarioResult:
    scenario: Scenario
    gpu: GpuModel
    workload: Workload
    site: SiteInputs
    cooling: pd.DataFrame
    cost_per_it_kwh: np.ndarray
    plans: dict[str, Plan]
    sims: dict[str, SimResult]
    summary: pd.DataFrame  # one row per policy
    hourly: pd.DataFrame  # one row per policy and hour


@lru_cache(maxsize=1)
def _gpu_profile() -> pd.DataFrame:
    with duckdb.connect(str(db_path()), read_only=True) as con:
        return con.execute("SELECT * FROM gpu_profile").df()


@lru_cache(maxsize=4)
def _requests(start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
    return load_requests(start, end)


def load_gpu_model(
    sim_cfg: dict, profile_id: str | None = None, host_idle_share: float | None = None
) -> GpuModel:
    lat, srv, g = sim_cfg["latency"], sim_cfg["server"], sim_cfg["gpu"]
    busy = srv["host_busy_w_per_gpu"]
    share = srv["host_idle_share_of_busy"] if host_idle_share is None else host_idle_share
    if not 0.0 <= share <= 1.0:
        raise ValueError(f"host idle share must be in [0, 1], got {share}")
    return build_gpu_model(
        _gpu_profile(),
        ttft_target_s=lat["ttft_target_s"],
        tpot_target_s=lat["tpot_target_s"],
        host_busy_w=busy,
        host_idle_w=busy * share,
        profile_id=profile_id or g["profile_id"] or None,
        model=g["model"],
    )


def run(sc: Scenario) -> ScenarioResult:
    sim_cfg, data_cfg = config.load("simulation"), config.load("data")
    window = config.load_window(data_cfg)
    week_h = window.analysis_days * 24
    start = pd.Timestamp(window.analysis_start)
    n_hours = week_h + window.lookahead_hours
    n_gpus = int(sim_cfg["cluster"]["n_gpus"])
    w_cfg = sim_cfg["workload"]

    gpu = load_gpu_model(sim_cfg, sc.profile_id, sc.host_idle_share)
    raw = build_workload(
        _requests(start, start + pd.Timedelta(hours=n_hours)),
        start=start,
        week_hours=week_h,
        lookahead_hours=window.lookahead_hours,
        step_s=int(sim_cfg["cluster"]["step_minutes"]) * 60,
        batch_share=sc.batch_share,
        deadline_h=int(w_cfg["deadline_hours"]),
        seed=int(w_cfg["seed"]),
        labelling=sc.labelling or w_cfg["labelling"],
    )
    settings = PlannerSettings.from_config(sim_cfg)
    u_max = settings.max_interactive_utilisation
    workload = scale_load(raw, gpu, n_gpus, sc.load, sc.load_basis, u_max)
    site = load_site_inputs(sc.site_id, start, n_hours)
    if sc.water_stress_score is not None:
        label = f"sensitivity override ({sc.water_stress_score:g})"
        site = replace(site, water_stress_score=sc.water_stress_score, water_stress_label=label)
    econ = Economics.from_config(config.load("economics"), sc.carbon_price_usd_per_t)
    params = cooling_mod.CoolingParams.from_config(
        config.load("cooling"), sc.facility, sc.air_path, sc.max_dew_point_c
    )
    cool = cooling_mod.hourly_cooling(
        site.temp_c,
        site.rh_pct,
        params,
        price_usd_per_kwh=site.price_usd_per_kwh,
        water_usd_per_l=weighted_water_usd_per_l(site, econ),
    )
    kappa = cost_per_it_kwh(site, cool["pue"].to_numpy(), cool["wue_l_per_kwh"].to_numpy(), econ)

    headroom_load = interactive_headroom_load(workload, gpu, n_gpus, u_max)
    pi = plan_inputs(workload, gpu, n_gpus)
    plans = policies.plan_all(pi, gpu, kappa, settings, sc.policies)
    sims = {name: simulate(workload, gpu, plan, n_gpus, u_max) for name, plan in plans.items()}

    rows, hours = [], []
    for name, sim in sims.items():
        m = metrics.summarise(sim, workload, site, cool, econ, gpu)
        m |= {
            "site_id": sc.site_id,
            "load_basis": sc.load_basis,
            "load": sc.load,
            "full_power_utilisation_pct": 100 * full_power_utilisation(workload, gpu, n_gpus),
            "peak_step_headroom_pct": 100 * float(headroom_load.max()),
            "steps_over_headroom_pct": 100 * float((headroom_load > 1 + 1e-9).mean()),
            "batch_share": sc.batch_share,
            "batch_share_achieved": workload.batch_share,
            "labelling": workload.labelling,
            "facility": params.facility,
            "air_path": params.air_path,
            "max_dew_point_c": params.max_dew_point_c,
            "host_busy_w_per_gpu": gpu.host_busy_w,
            "host_idle_w_per_gpu": gpu.host_idle_w,
            "water_stress_score": site.water_stress_score,
            "cap_results_provisional": gpu.is_synthetic,
            "carbon_price_usd_per_t": econ.carbon_price_usd_per_t,
            "planner_status": plans[name].status,
        }
        rows.append(m)
        hours.append(metrics.hourly(sim, workload, site, cool))
    return ScenarioResult(
        scenario=sc,
        gpu=gpu,
        workload=workload,
        site=site,
        cooling=cool,
        cost_per_it_kwh=kappa,
        plans=plans,
        sims=sims,
        summary=pd.DataFrame(rows),
        hourly=pd.concat(hours, ignore_index=True),
    )
