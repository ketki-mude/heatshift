"""Run one scenario and print the policy comparison: python -m heatshift.engine --help."""

from __future__ import annotations

import argparse

import pandas as pd

from heatshift import config
from heatshift.engine import scenario
from heatshift.engine.policies import POLICIES

COLUMNS = {
    "policy": "policy",
    "facility_kwh": "facility kWh",
    "cooling_kwh": "cooling kWh",
    "water_l": "water L",
    "bill_usd": "bill $",
    "carbon_low_kg": "CO2 low kg",
    "carbon_high_kg": "CO2 high kg",
    "avg_pue": "PUE",
    "peak_facility_kw": "peak kW",
    "interactive_miss_pct": "latency miss %",
    "batch_late_pct": "batch late %",
    "mean_busy_cap_w": "mean cap W",
}


def main(argv: list[str] | None = None) -> int:
    sim = config.load("simulation")["workload"]
    p = argparse.ArgumentParser(prog="python -m heatshift.engine", description=__doc__)
    p.add_argument("--site", default="phoenix", choices=["phoenix", "the_dalles", "singapore"])
    p.add_argument("--load", type=float, default=sim["peak_load"])
    p.add_argument("--load-basis", default=sim["load_basis"], choices=["peak", "average"])
    p.add_argument("--batch-share", type=float, default=sim["batch_share"])
    p.add_argument("--labelling", default=sim["labelling"], choices=["burst_aware", "random"])
    p.add_argument("--facility", choices=["evaporative", "dry_cooler"])
    p.add_argument("--carbon-price", type=float, help="USD per tonne CO2 (default: config)")
    p.add_argument("--profile-id", help="gpu_profile variant (default: the default profile)")
    p.add_argument("--air-path", choices=["cost", "fixed_rule"], help="default: config (cost)")
    p.add_argument("--max-dew-point", type=float, help="supply dew-point limit, C (A2: 21)")
    p.add_argument(
        "--constant-host-power", action="store_true", help="host power the same busy or idle"
    )
    p.add_argument("--water-stress", type=float, help="override the site's Aqueduct score")
    args = p.parse_args(argv)

    r = scenario.run(
        scenario.Scenario(
            site_id=args.site,
            load=args.load,
            batch_share=args.batch_share,
            load_basis=args.load_basis,
            labelling=args.labelling,
            carbon_price_usd_per_t=args.carbon_price,
            facility=args.facility,
            profile_id=args.profile_id,
            policies=POLICIES,
            air_path=args.air_path,
            max_dew_point_c=args.max_dew_point,
            constant_host_power=args.constant_host_power,
            water_stress_score=args.water_stress,
        )
    )
    s = r.summary
    gpu_label = r.gpu.source
    if r.gpu.is_synthetic and not gpu_label.startswith("PLACEHOLDER"):
        gpu_label = f"PLACEHOLDER (not measured): {gpu_label}"
    print("SIMULATED. Not measurements of a real data center.")
    print(f"GPU profile: {r.gpu.profile_id} - {gpu_label}")
    if r.gpu.is_synthetic:
        print("Power-cap results are PROVISIONAL until a measured GPU profile exists.")
    print(f"Batch labels: synthetic ({r.workload.labelling}), share {r.workload.batch_share:.3f}")
    print(
        f"Site {args.site}, load {args.load:g} ({args.load_basis}), full-power utilisation "
        f"{s['full_power_utilisation_pct'].iloc[0]:.1f}%, facility {s['facility'].iloc[0]}"
    )
    with pd.option_context("display.width", 200, "display.max_columns", 20):
        print(s[list(COLUMNS)].rename(columns=COLUMNS).round(3).to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
