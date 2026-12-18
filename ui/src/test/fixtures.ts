// Synthetic API responses for component tests only. These numbers are test inputs, not results.
import type { Meta, PolicyId, ResultLabel, SummaryRow, WhatIf } from "@/lib/api";

export const LABELS: ResultLabel[] = [
  {
    kind: "simulated",
    short: "SIMULATED",
    text: "SIMULATED: not measurements of a real data center.",
  },
  {
    kind: "provisional",
    short: "PROVISIONAL",
    text: "PROVISIONAL: power-cap results rest on a placeholder GPU profile (placeholder_p0.4).",
    profiles: ["placeholder_p0.4"],
  },
];

const POLICIES: PolicyId[] = ["baseline", "cap_only", "shift_only", "stacked", "joint"];

export const META: Meta = {
  simulated: true,
  analysis_week: { start: "2024-07-15", days: 7, lookahead_hours: 24 },
  default: { peak_load: 0.8, batch_share: 0.3, profile: "placeholder_p0.4" },
  grid: {
    sites: ["alpha", "beta"],
    peak_loads: [0.8],
    batch_shares: [0.3],
    profiles: ["placeholder_p0.4"],
  },
  carbon_sweep_prices: [0, 50],
  cap_results_provisional: true,
  gpu_profiles: [],
  sites: [
    {
      site_id: "alpha",
      name: "Alpha Town",
      climate: "hot",
      timezone: "UTC",
      water_price_usd_per_m3: 1,
      water_stress_score: 1,
      water_stress_label: "",
    },
    {
      site_id: "beta",
      name: "Beta City",
      climate: "mild",
      timezone: "UTC",
      water_price_usd_per_m3: 1,
      water_stress_score: 1,
      water_stress_label: "",
    },
  ],
  sources: [],
  sensitivity: {},
  policy_names: {
    baseline: "Baseline",
    cap_only: "Caps only",
    shift_only: "Timing only",
    stacked: "Caps + timing (separate)",
    joint: "HeatShift (joint)",
  },
  change_policies: ["joint", "cap_only", "shift_only", "stacked"],
  metrics: [{ id: "facility_kwh", name: "Facility energy", unit: "kWh" }],
  mode_names: {
    perfect: "Perfect",
    rolling_perfect: "Rolling perfect",
    rolling_lightgbm: "LightGBM",
    rolling_seasonal_naive: "Naive",
  },
  labels: LABELS,
  forecast_available: false,
};

/** Rows whose HeatShift energy change encodes the site and price, so tests can tell them apart. */
export function whatIf(site: string, price: number): WhatIf {
  const change = -(site === "alpha" ? 10 : 20) - price / 10;
  const rows = POLICIES.map(
    (policy) =>
      ({
        run_id: `run:${site}:${price}`,
        run_group: "carbon_sweep",
        site_id: site,
        policy,
        load: 0.8,
        batch_share: 0.3,
        profile_id: "placeholder_p0.4",
        power_exponent: 0.4,
        carbon_price_usd_per_t: price,
        facility_kwh: 1000,
        it_kwh: 800,
        cooling_kwh: 150,
        water_l: 5000,
        bill_usd: 100,
        weighted_cost_usd: 100,
        carbon_low_kg: 300,
        carbon_high_kg: 400,
        peak_facility_kw: 50,
        avg_pue: 1.2,
        interactive_miss_pct: 0,
        batch_late_pct: 0,
        utilisation_pct: 50,
        mean_busy_cap_w: 300,
        simulated: true,
        cap_results_provisional: true,
        gpu_profile_is_synthetic: true,
        batch_labels_are_synthetic: true,
        facility_kwh_vs_baseline_pct: policy === "baseline" ? 0 : change,
      }) as SummaryRow,
  );
  return {
    rows,
    labels: LABELS,
    count: rows.length,
    site_id: site,
    carbon_price: price,
    run_id: `run:${site}:${price}`,
  };
}
