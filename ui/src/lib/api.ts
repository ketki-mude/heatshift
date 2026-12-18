// Typed, read-only client for HeatShift's results. By default it reads the static export in
// public/data (src/heatshift/api/export.py), so the dashboard needs no backend (D66). With
// VITE_API_URL set at build time it calls the API (src/heatshift/api/app.py) instead; the
// responses are the same, byte for byte.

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

type Params = Record<string, string | number | string[] | undefined>;

/** The API's base URL, or null to read the static export. "/" means the API on this origin. */
export function apiBase(): string | null {
  const url: unknown = import.meta.env.VITE_API_URL;
  return typeof url === "string" && url.trim() ? url.trim().replace(/\/+$/, "") : null;
}

function query(params: Params): string {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined) continue;
    for (const item of Array.isArray(v) ? v : [v]) q.append(k, String(item));
  }
  const qs = q.toString();
  return qs ? `?${qs}` : "";
}

export const apiUrl = (path: string, params: Params = {}): string =>
  `${apiBase() ?? ""}/api${path}${query(params)}`;

/** A run id as a file name, as export.py's safe() writes it. */
export const safeName = (name: string) => name.replace(/[^A-Za-z0-9._-]/g, "_");

/** The policies in each static hourly file (export.py HOURLY_POLICIES). */
export const HOURLY_POLICIES = ["baseline", "joint"] as const;

/**
 * The file in public/data that holds the API's response to this request (export.py's
 * requests(); keep the two in step). Only the requests the dashboard makes were exported.
 */
export function staticPath(path: string, params: Params = {}): string {
  const given = Object.keys(params)
    .filter((k) => params[k] !== undefined)
    .sort()
    .join(",");
  if (["/meta", "/carbon-sweep", "/sensitivity", "/forecast"].includes(path) && given === "")
    return `${path.slice(1)}.json`;
  if (path === "/summary" && given === "batch_share,load,run_group,site_id") {
    const { run_group, site_id, load, batch_share } = params;
    if (run_group === "grid")
      return `grid/${String(site_id)}_${String(load)}_${String(batch_share)}.json`;
  }
  if (path === "/hourly" && given === "policy,run_id") {
    const policy = params.policy;
    const policies = Array.isArray(policy) ? policy : [String(policy)];
    if (policies.join() === HOURLY_POLICIES.join())
      return `hourly/${safeName(String(params.run_id))}.json`;
  }
  throw new ApiError(404, `Not in the static export: ${path}${query(params)}`);
}

/** Where a request goes: the API when VITE_API_URL is set, else the static file. */
export function dataUrl(path: string, params: Params = {}): string {
  return apiBase() === null
    ? `${import.meta.env.BASE_URL}data/${staticPath(path, params)}`
    : apiUrl(path, params);
}

export async function getJson<T>(path: string, params?: Params): Promise<T> {
  const url = dataUrl(path, params);
  const res = await fetch(url, { headers: { Accept: "application/json" } });
  if (!res.ok) {
    let detail = `${res.statusText || `HTTP ${res.status}`} (${url})`;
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
