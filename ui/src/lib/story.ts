// Plain-language story for the dashboard. Every number comes from the API: these helpers only
// pick, compare and word served values. A sentence that makes a claim is chosen from the data,
// so it changes, or falls back to neutral wording, when the results change.
import type { HourlyRow, PolicyId, ResultLabel, SummaryRow } from "./api";
import { num, pct, rate } from "./format";

export interface Pair {
  base: SummaryRow;
  hs: SummaryRow;
}

/** The baseline and HeatShift (joint) rows of one run. */
export function pairOf(rows: SummaryRow[] | undefined): Pair | undefined {
  const base = rows?.find((r) => r.policy === "baseline");
  const hs = rows?.find((r) => r.policy === "joint");
  return base && hs ? { base, hs } : undefined;
}

/** A policy's served change against the baseline of its run, in percent. */
export function change(r: SummaryRow | undefined, col: string): number {
  const v = r?.[`${col}_vs_baseline_pct`];
  return typeof v === "number" ? v : Number.NaN;
}

export const HEADLINE = "Same fast AI answers. Less electricity and water.";
export const NEUTRAL_HEADLINE = "What happens when AI servers follow the weather";

/** The page headline, used only when its claim holds at every site shown. */
export function headline(pairs: Pair[]): string {
  const holds =
    pairs.length > 0 &&
    pairs.every(
      ({ base, hs }) =>
        hs.interactive_miss_pct <= base.interactive_miss_pct &&
        change(hs, "facility_kwh") < 0 &&
        change(hs, "water_l") < 0,
    );
  return holds ? HEADLINE : NEUTRAL_HEADLINE;
}

const MONTHS = [
  "January",
  "February",
  "March",
  "April",
  "May",
  "June",
  "July",
  "August",
  "September",
  "October",
  "November",
  "December",
];
const WEEKDAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];

function dateOf(start: string, day: number): Date {
  const [y, m, d] = start.split("-").map(Number) as [number, number, number];
  return new Date(Date.UTC(y, m - 1, d + day));
}

/** "15–21 July 2024" for a week of `days` days from `start` (YYYY-MM-DD). */
export function weekRange(start: string, days: number): string {
  const a = dateOf(start, 0);
  const b = dateOf(start, days - 1);
  const month = (x: Date) => MONTHS[x.getUTCMonth()];
  if (a.getUTCMonth() === b.getUTCMonth()) {
    return `${a.getUTCDate()}–${b.getUTCDate()} ${month(b)} ${b.getUTCFullYear()}`;
  }
  return `${a.getUTCDate()} ${month(a)} – ${b.getUTCDate()} ${month(b)} ${b.getUTCFullYear()}`;
}

/** "Wednesday 17 July" for day `day` of the week. */
export function longDay(start: string, day: number): string {
  const x = dateOf(start, day);
  return `${WEEKDAYS[x.getUTCDay()]} ${x.getUTCDate()} ${MONTHS[x.getUTCMonth()]}`;
}

/** "12 AM", "3 PM" for an hour of the day. */
export function clock(h: number): string {
  const hh = ((h % 24) + 24) % 24;
  const twelve = hh % 12 === 0 ? 12 : hh % 12;
  return `${twelve} ${hh < 12 ? "AM" : "PM"}`;
}

/** One hour of one day: the baseline and HeatShift side by side. */
export interface DayPoint {
  /** Hour of the day, 0–23, site-local. */
  hour: number;
  temp: number;
  cooling: string;
  /** Server (IT) power, kW: the hour's energy in kWh over one hour. */
  base_kw: number;
  hs_kw: number;
  base_cap: number | null;
  hs_cap: number | null;
  /** GPUs busy, on average over the hour, with work that can wait. */
  base_wait_gpus: number | null;
  hs_wait_gpus: number | null;
}

const inWeek = (rows: HourlyRow[], policy: PolicyId) =>
  rows.filter((r) => r.policy === policy && r.in_week);

/** The day of the week with the highest outdoor temperature. */
export function hottestDay(rows: HourlyRow[], days: number): number {
  let best = 0;
  let bestTemp = -Infinity;
  for (const r of inWeek(rows, "baseline")) {
    const day = Math.floor(r.hour / 24);
    if (day < days && r.temp_c > bestTemp) {
      bestTemp = r.temp_c;
      best = day;
    }
  }
  return best;
}

const gpus = (s: number | undefined) => (typeof s === "number" ? s / 3600 : null);

/** The 24 hours of one day of the week. */
export function dayPoints(rows: HourlyRow[], day: number): DayPoint[] {
  const hs = new Map(inWeek(rows, "joint").map((r) => [r.hour, r]));
  return inWeek(rows, "baseline")
    .filter((b) => Math.floor(b.hour / 24) === day)
    .sort((a, b) => a.hour - b.hour)
    .flatMap((b) => {
      const h = hs.get(b.hour);
      if (!h) return [];
      return [
        {
          hour: b.hour % 24,
          temp: b.temp_c,
          cooling: b.cooling_mode,
          base_kw: b.it_kwh,
          hs_kw: h.it_kwh,
          base_cap: b.mean_busy_cap_w,
          hs_cap: h.mean_busy_cap_w,
          base_wait_gpus: gpus(b.batch_gpu_s),
          hs_wait_gpus: gpus(h.batch_gpu_s),
        },
      ];
    });
}

// Below half a GPU on average counts as none; from one GPU up counts as some. Only these clear
// cases are worded as running or holding work: GPU time also grows when a power cap slows a GPU.
const NONE = 0.5;
const SOME = 1;

export type WaitAction = "running" | "holding" | null;

/** Whether HeatShift clearly runs, or clearly holds, work that can wait in this hour. */
export function waitAction(p: DayPoint): WaitAction {
  const b = p.base_wait_gpus;
  const h = p.hs_wait_gpus;
  if (b === null || h === null) return null;
  if (h >= SOME && b < NONE) return "running";
  if (b >= SOME && h < NONE) return "holding";
  return null;
}

const lowerCap = (p: DayPoint) =>
  p.hs_cap !== null && p.base_cap !== null && p.hs_cap < p.base_cap - 1;

/** A short label of what HeatShift does in this hour, for the live readout. */
export function hourAction(p: DayPoint): string {
  const parts: string[] = [];
  const w = waitAction(p);
  if (w === "running") parts.push("Running jobs that can wait");
  if (w === "holding") parts.push("Holding jobs that can wait");
  if (lowerCap(p)) {
    parts.push(parts.length ? `GPUs at ${num(p.hs_cap)} W` : `GPUs limited to ${num(p.hs_cap)} W`);
  }
  if (parts.length === 0) return "Same as a normal data center";
  return parts.join(", ");
}

const COOLING_NOW: Record<string, string> = {
  free: "Outside air alone cools the servers",
  evaporative: "Evaporative cooling runs, using water",
  chiller: "The chiller runs",
  "evaporative+chiller": "Evaporative cooling and the chiller both run",
};

/** What the cooling system does in an hour, in plain words. */
export function coolingNow(mode: string): string {
  return COOLING_NOW[mode] ?? `Cooling: ${mode}`;
}

/** Two or three sentences on one hour, for the hottest and coolest hour callouts. */
export function hourStory(p: DayPoint): string {
  const out = [
    `${coolingNow(p.cooling)}.`,
    `HeatShift's servers draw ${num(p.hs_kw, 1)} kW, a normal data center's ${num(p.base_kw, 1)} kW.`,
  ];
  const w = waitAction(p);
  if (w === "running") {
    out.push(`HeatShift runs jobs that can wait now, on ${num(p.hs_wait_gpus)} GPUs.`);
  } else if (w === "holding") {
    out.push(`HeatShift holds the jobs that can wait for a better hour.`);
  }
  if (lowerCap(p)) {
    out.push(`Its GPUs are limited to ${num(p.hs_cap)} W instead of ${num(p.base_cap)} W.`);
  }
  return out.join(" ");
}

/** Hours of the day sorted hottest first: the hotter half of the day. */
function hotterHalf(points: DayPoint[]): DayPoint[] {
  return [...points].sort((a, b) => b.temp - a.temp).slice(0, Math.ceil(points.length / 2));
}

/** The day section's heading: its claim is checked on the day shown. */
export function dayTitle(points: DayPoint[]): string {
  const hot = hotterHalf(points);
  const sum = (f: (p: DayPoint) => number | null) => hot.reduce((s, p) => s + (f(p) ?? 0), 0);
  // Less GPU time on waiting work in the hotter half, although power caps lengthen GPU time.
  if (sum((p) => p.hs_wait_gpus) < sum((p) => p.base_wait_gpus) - NONE) {
    return "Watch one day: HeatShift moves work away from the hottest hours";
  }
  if (sum((p) => p.hs_kw) < sum((p) => p.base_kw)) {
    return "Watch one day: HeatShift draws less power in the hottest hours";
  }
  return "Watch one day, hour by hour";
}

/** The hottest and the coolest hour of a day. */
export function extremes(points: DayPoint[]): { hottest?: DayPoint; coolest?: DayPoint } {
  if (points.length === 0) return {};
  const byTemp = [...points].sort((a, b) => a.temp - b.temp);
  return { coolest: byTemp[0], hottest: byTemp[byTemp.length - 1] };
}

const COOLING_ORDER = ["free", "evaporative", "evaporative+chiller", "chiller"];
const COOLING_WEEK: Record<string, string> = {
  free: "outside air only",
  evaporative: "evaporative cooling",
  "evaporative+chiller": "evaporative cooling plus the chiller",
  chiller: "the chiller only",
};

/** Share of the week's hours in each cooling mode, from the cheapest mode to the dearest. */
export function coolingShares(rows: HourlyRow[]): { mode: string; share: number }[] {
  const week = inWeek(rows, "baseline");
  if (week.length === 0) return [];
  const counts = new Map<string, number>();
  for (const r of week) counts.set(r.cooling_mode, (counts.get(r.cooling_mode) ?? 0) + 1);
  const rank = (m: string) => {
    const i = COOLING_ORDER.indexOf(m);
    return i === -1 ? COOLING_ORDER.length : i;
  };
  return [...counts.entries()]
    .map(([mode, n]) => ({ mode, share: n / week.length }))
    .sort((a, b) => rank(a.mode) - rank(b.mode));
}

/** One sentence on how a site was cooled over the week. */
export function coolingWeek(shares: { mode: string; share: number }[]): string {
  if (shares.length === 0) return "";
  const phrase = (m: string) => COOLING_WEEK[m] ?? m;
  if (shares.length === 1) {
    return `Every hour of the week was cooled by ${phrase(shares[0]!.mode)}.`;
  }
  const parts = shares.map((s) => `${Math.round(s.share * 100)}% ${phrase(s.mode)}`);
  return `Cooling over the week's hours: ${parts.join(", ")}.`;
}

/** Carbon change at the grid's low and high bound; one number when both print the same. */
export function carbonChange(r: SummaryRow | undefined): string {
  const lo = pct(change(r, "carbon_low_kg"));
  const hi = pct(change(r, "carbon_high_kg"));
  return lo === hi ? lo : `${lo} to ${hi}`;
}

/** The policy with the largest facility-energy saving, if one is strictly ahead. */
export function bestPolicy(rows: SummaryRow[], policies: PolicyId[]): PolicyId | undefined {
  const scored = policies
    .map((p) => ({
      p,
      v: change(
        rows.find((r) => r.policy === p),
        "facility_kwh",
      ),
    }))
    .filter((s) => Number.isFinite(s.v))
    .sort((a, b) => a.v - b.v);
  const [first, second] = scored;
  if (!first) return undefined;
  if (second && pct(first.v) === pct(second.v)) return undefined;
  return first.p;
}

/** The "planned together" section's heading, checked on the site shown. */
export function togetherTitle(rows: SummaryRow[], policies: PolicyId[]): string {
  return bestPolicy(rows, policies) === "joint"
    ? "Planning both together saves the most"
    : "Which approach saves the most?";
}

/** "8.4% less", "1.2% more" or "about the same" for a change in percent. */
export function lessMore(v: number): string {
  const p = pct(v);
  if (p === "n/a") return p;
  if (p === pct(0)) return "about the same";
  return `${p.slice(1)} ${v < 0 ? "less" : "more"}`;
}

/** Planned separately and combined (stacked) against planned together (joint), in words. */
export function separateVsTogether(stacked: SummaryRow, joint: SummaryRow): string[] {
  const s = change(stacked, "facility_kwh");
  const j = change(joint, "facility_kwh");
  const out: string[] = [];
  if (pct(j) !== pct(s) && j < s) {
    out.push(
      `Against a normal data center, HeatShift uses ${lessMore(j)} electricity when both are planned together, and ${lessMore(s)} when they are planned separately and combined.`,
    );
  } else {
    out.push(
      `Here, planning separately does as well as planning together: ${lessMore(s)} electricity against ${lessMore(j)}.`,
    );
  }
  const lateS = rate(stacked.batch_late_pct);
  const lateJ = rate(joint.batch_late_pct);
  if (stacked.batch_late_pct > joint.batch_late_pct && lateS !== lateJ) {
    out.push(`Set separately, ${lateS} of the jobs that can wait finish late; together, ${lateJ}.`);
  } else {
    out.push(`Late jobs: ${lateS} set separately, ${lateJ} together.`);
  }
  return out;
}

const FOOTER: Record<ResultLabel["kind"], string> = {
  simulated: "Simulated results",
  provisional: "estimated GPU data until a real GPU is measured",
  synthetic_labels: "flexible jobs picked by rule",
};

/** The page footer's one line, from the labels the results carry. */
export function footerLine(labels: ResultLabel[]): string {
  const parts = labels.map((l) => FOOTER[l.kind] ?? l.short);
  const line = parts.join(" · ");
  return line.charAt(0).toUpperCase() + line.slice(1);
}

export const shareLabel = (s: number) => `${Math.round(s * 100)}% of the work`;
export const priceLabel = (p: number) => (p === 0 ? "No price" : `$${num(p)} per tonne`);

/**
 * Which combinations were simulated: the carbon-price sweep runs at the default flexible share,
 * the flexible-share grid at the default carbon price. Nothing between them is shown.
 */
export function simulated(
  share: number,
  price: number,
  defaultShare: number,
  defaultPrice: number,
): boolean {
  return share === defaultShare || price === defaultPrice;
}
