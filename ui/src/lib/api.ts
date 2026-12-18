// Typed client for the HeatShift API (src/heatshift/api/app.py). Read-only.

export type PolicyId = "baseline" | "cap_only" | "shift_only" | "stacked" | "joint";
export type ModeId = "perfect" | "rolling_perfect" | "rolling_lightgbm" | "rolling_seasonal_naive";

export interface ResultLabel {
  kind: "simulated" | "provisional" | "synthetic_labels";
  short: string;
  text: string;
  profiles?: string[];
}

export interface Site {
  site_id: string;
  name: string;
  climate: string;
  timezone: string;
  water_price_usd_per_m3: number;
  water_stress_score: number;
  water_stress_label: string;
}

export interface Source {
  dataset: string;
  source: string;
  title: string;
  url: string | null;
  licence: string | null;
  citation: string | null;
  is_synthetic: boolean;
}

export interface Metric {
  id: string;
  name: string;
  unit: string;
}

export interface Meta {
  simulated: boolean;
  analysis_week: { start: string; days: number; lookahead_hours: number };
  default: { peak_load: number; batch_share: number; profile: string };
  grid: { sites: string[]; peak_loads: number[]; batch_shares: number[]; profiles: string[] };
  carbon_sweep_prices: number[];
  cap_results_provisional: boolean;
  gpu_profiles: {
    profile_id: string;
    source: string;
    is_synthetic: boolean;
    is_default: boolean;
  }[];
  sites: Site[];
  sources: Source[];
  sensitivity: Record<string, { label: string; decision: string }>;
  policy_names: Record<PolicyId, string>;
  change_policies: PolicyId[];
  metrics: Metric[];
  mode_names: Record<ModeId, string>;
  labels: ResultLabel[];
  forecast_available: boolean;
}

/** One policy in one simulated run (results/summary.parquet). */
export interface SummaryRow {
  run_id: string;
  run_group: string;
  run_name?: string;
  run_label?: string;
  site_id: string;
  policy: PolicyId;
  load: number;
  batch_share: number;
  profile_id: string;
  power_exponent: number;
  carbon_price_usd_per_t: number;
  facility_kwh: number;
  it_kwh: number;
  cooling_kwh: number;
  water_l: number;
  bill_usd: number;
  weighted_cost_usd: number;
  carbon_low_kg: number;
  carbon_high_kg: number;
  peak_facility_kw: number;
  avg_pue: number;
  interactive_miss_pct: number;
  batch_late_pct: number;
  utilisation_pct: number;
  mean_busy_cap_w: number | null;
  simulated: boolean;
  cap_results_provisional: boolean;
  gpu_profile_is_synthetic: boolean;
  batch_labels_are_synthetic: boolean;
  mode?: ModeId;
  [column: string]: unknown;
}

export interface HourlyRow {
  policy: PolicyId;
  /** Hours since the start of the analysis week (site-local midnight). */
  hour: number;
  /** Site-local time, YYYY-MM-DDTHH:MM. */
  ts_local: string;
  in_week: boolean;
  temp_c: number;
  rh_pct: number;
  cooling_mode: string;
  pue: number;
  price_usd_per_kwh: number;
  carbon_high_kg_per_kwh: number;
  it_kwh: number;
  cooling_kwh: number;
  facility_kwh: number;
  water_l: number;
  /** GPU-seconds spent on interactive work and on work that can wait (batch) in the hour. */
  interactive_gpu_s?: number;
  batch_gpu_s?: number;
  mean_busy_cap_w: number | null;
}

export interface Rows<T = SummaryRow> {
  rows: T[];
  labels: ResultLabel[];
  count: number;
}

export interface WhatIf extends Rows {
  site_id: string;
  carbon_price: number;
  run_id: string | null;
}

export interface KeptRow {
  metric: string;
  carbon_price_usd_per_t: number;
  site_id: string;
  policy: PolicyId;
  mode: ModeId;
  change: number;
  perfect: number;
  kept: number | null;
  interactive_miss_pct: number;
  batch_late_pct: number;
}

export interface Forecast extends Rows {
  /** Extra latency headroom for the forecast busiest 5 minutes, real-forecast modes (D63). */
  peak_margin: number | null;
  kept: KeptRow[];
  carbon_prices: number[];
  mode_names: Record<ModeId, string>;
}

export interface Sensitivity extends Rows {
  default: SummaryRow[];
  runs: Record<string, { label: string; decision: string }>;
}

export class ApiError extends Error {
  readonly status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

const API_BASE = (import.meta.env.VITE_API_URL ?? "").replace(/\/+$/, "");

type Params = Record<string, string | number | string[] | undefined>;

export function apiUrl(path: string, params: Params = {}): string {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined) continue;
    for (const item of Array.isArray(v) ? v : [v]) q.append(k, String(item));
  }
  const qs = q.toString();
  return `${API_BASE}/api${path}${qs ? `?${qs}` : ""}`;
}

export async function getJson<T>(path: string, params?: Params): Promise<T> {
  const res = await fetch(apiUrl(path, params), { headers: { Accept: "application/json" } });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = (await res.json()) as { detail?: string };
      if (body.detail) detail = body.detail;
    } catch {
      // keep the status text
    }
    throw new ApiError(res.status, detail);
  }
  return (await res.json()) as T;
}
