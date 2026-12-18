"""Names, result labels and shared computations for the results (no plotting).

Used by the figures, RESULTS.md and the API, so the dashboard, the report and the charts use the
same words. Labels are chosen from the flags the results carry (D5, D53), never typed per chart.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

POLICY_NAMES = {
    "baseline": "Baseline",
    "cap_only": "Caps only",
    "shift_only": "Timing only",
    "stacked": "Caps + timing (separate)",
    "joint": "HeatShift (joint)",
}
CHANGE_POLICIES = ("joint", "cap_only", "shift_only", "stacked")

MODE_NAMES = {
    "perfect": "Perfect forecast, one plan for the week",
    "rolling_perfect": "Perfect forecast, re-planned hourly",
    "rolling_lightgbm": "Real forecasts, LightGBM traffic",
    "rolling_seasonal_naive": "Real forecasts, seasonal-naive traffic",
}
SERIES_NAMES = {
    "int_prompt": "Interactive prompt tokens",
    "int_output": "Interactive output tokens",
    "int_peak": "Busiest 5 minutes of interactive tokens",
    "batch_prompt": "Batch prompt tokens (cohort)",
    "batch_output": "Batch output tokens (cohort)",
}
VARIABLE_NAMES = {"temp_c": "Temperature", "rh_pct": "Relative humidity"}

# Metrics the dashboard can compare; each has a `<id>_vs_baseline_pct` column in the summaries.
METRICS = {
    "facility_kwh": ("Facility energy", "kWh"),
    "it_kwh": ("IT energy", "kWh"),
    "cooling_kwh": ("Cooling energy", "kWh"),
    "water_l": ("Water", "L"),
    "bill_usd": ("Electricity + water bill", "USD"),
    "weighted_cost_usd": ("Planner's cost", "USD"),
    "carbon_low_kg": ("Carbon (low bound)", "kg CO2"),
    "carbon_high_kg": ("Carbon (high bound)", "kg CO2"),
    "peak_facility_kw": ("Peak facility power", "kW"),
}


def result_labels(rows: pd.DataFrame) -> list[dict]:
    """The labels a set of result rows must carry, from their flags."""
    out: list[dict] = []
    if len(rows) == 0:
        return out
    if rows["simulated"].all():
        out.append(
            {
                "kind": "simulated",
                "short": "SIMULATED",
                "text": "SIMULATED: not measurements of a real data center.",
            }
        )
    if rows["cap_results_provisional"].any():
        ids = sorted(rows.loc[rows["gpu_profile_is_synthetic"], "profile_id"].unique())
        out.append(
            {
                "kind": "provisional",
                "short": "PROVISIONAL",
                "text": "PROVISIONAL: power-cap results rest on a placeholder GPU profile"
                f" ({', '.join(ids)}).",
                "profiles": ids,
            }
        )
    if rows["batch_labels_are_synthetic"].any():
        out.append(
            {
                "kind": "synthetic_labels",
                "short": "SYNTHETIC LABELS",
                "text": "Batch labels synthetic.",
            }
        )
    return out


def stamp_text(rows: pd.DataFrame) -> str:
    """The labels as one footer line (figures)."""
    return " ".join(lab["text"] for lab in result_labels(rows))


def kept(summary: pd.DataFrame, metric: str = "facility_kwh", carbon: float = 0.0) -> pd.DataFrame:
    """Per site, policy and planning mode: change against the baseline and the share of the
    perfect-forecast change kept (change / perfect change, only where the perfect run saves)."""
    s = summary[np.isclose(summary["carbon_price_usd_per_t"], carbon)]
    s = s[s["policy"] != "baseline"]
    col = f"{metric}_vs_baseline_pct"
    perfect = s[s["mode"] == "perfect"].set_index(["site_id", "policy"])[col]
    out = s[["site_id", "policy", "mode", col, "interactive_miss_pct", "batch_late_pct"]].copy()
    ref = out.set_index(["site_id", "policy"]).index.map(perfect)
    out["perfect"] = np.asarray(ref, dtype=float)
    out["kept"] = np.where(out["perfect"] < 0, out[col] / out["perfect"], np.nan)
    return out.rename(columns={col: "change"})
