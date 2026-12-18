// Synthetic API responses for component tests only. These numbers are test inputs, not results.
import type { HourlyRow, Meta, PolicyId, ResultLabel, Rows, SummaryRow } from "@/lib/api";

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
    batch_shares: [0.3, 0.55],
    profiles: ["placeholder_p0.4"],
  },
  carbon_sweep_prices: [0, 50],
  cap_results_provisional: true,
  gpu_profiles: [],
  sites: [
    {
      site_id: "alpha",
      name: "Alpha Town",
      climate: "hot, dry",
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

export const runId = (site: string, price: number, share = 0.3) => `run:${site}:${price}:${share}`;

/** HeatShift's energy change encodes site, price and flexible share, so tests tell them apart. */
export function energyChange(site: string, price: number, share = 0.3): number {
  return -(site === "alpha" ? 10 : 20) - price / 10 - (share === 0.3 ? 0 : 20);
}

export function summaryRows(
  site: string,
  price: number,
  share = 0.3,
  group = "carbon_sweep",
): SummaryRow[] {
  const joint = energyChange(site, price, share);
  // Other policies save less than HeatShift, in a fixed order.
  const scale: Record<PolicyId, number> = {
    baseline: 0,
    joint: 1,
    stacked: 0.8,
    cap_only: 0.6,
    shift_only: 0.1,
  };
  return POLICIES.map(
    (policy) =>
      ({
        run_id: runId(site, price, share),
        run_group: group,
        site_id: site,
        policy,
        load: 0.8,
        batch_share: share,
        profile_id: "placeholder_p0.4",
        power_exponent: 0.4,
        carbon_price_usd_per_t: price,
        facility_kwh: 1000,
        it_kwh: 800,
        cooling_kwh: 150,
        water_l: policy === "joint" ? 4000 : 5000,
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
        facility_kwh_vs_baseline_pct: joint * scale[policy],
        water_l_vs_baseline_pct: policy === "baseline" ? 0 : -25,
        bill_usd_vs_baseline_pct: policy === "baseline" ? 0 : -3,
        carbon_low_kg_vs_baseline_pct: policy === "baseline" ? 0 : -2,
        carbon_high_kg_vs_baseline_pct: policy === "baseline" ? 0 : -4,
      }) as SummaryRow,
  );
}

export function carbonSweep(): Rows {
  const rows = META.grid.sites.flatMap((s) =>
    META.carbon_sweep_prices.flatMap((p) => summaryRows(s, p)),
  );
  return { rows, labels: LABELS, count: rows.length };
}

/**
 * Two days of hours. Day 1 is hotter (35 °C at 3 PM, coolest at 3 AM). HeatShift holds the waiting
 * work in the afternoon and runs it at 3 AM; outside air cools the nights of day 0.
 */
export function hourly(): Rows<HourlyRow> {
  const rows: HourlyRow[] = [];
  for (let hour = 0; hour < 48; hour++) {
    const h = hour % 24;
    const peak = 10 * Math.max(0, 1 - Math.abs(h - 15) / 9);
    const temp = 20 + (hour >= 24 ? 5 : 0) + peak - (h === 3 ? 1 : 0);
    for (const policy of ["baseline", "joint"] as const) {
      const joint = policy === "joint";
      const waiting = joint ? (h === 3 ? 20 : 0) : h === 15 ? 10 : 0;
      rows.push({
        policy,
        hour,
        ts_local: "",
        in_week: true,
        temp_c: temp,
        rh_pct: 40,
        cooling_mode: temp < 24 ? "free" : "chiller",
        pue: 1.2,
        price_usd_per_kwh: 0.1,
        carbon_high_kg_per_kwh: 0.4,
        it_kwh: 10 + waiting / 2 + (joint ? -1 : 0),
        cooling_kwh: 2,
        facility_kwh: 12,
        water_l: 1,
        interactive_gpu_s: 3600,
        batch_gpu_s: waiting * 3600,
        mean_busy_cap_w: joint ? 200 : 400,
      });
    }
  }
  return { rows, labels: LABELS, count: rows.length };
}
