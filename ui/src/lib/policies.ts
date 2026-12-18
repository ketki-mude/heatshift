import type { PolicyId } from "./api";

/** Series colour per policy: fixed by entity, never by rank (CSS variables in index.css). */
export const POLICY_COLOR: Record<PolicyId, string> = {
  joint: "var(--series-joint)",
  cap_only: "var(--series-cap-only)",
  shift_only: "var(--series-shift-only)",
  stacked: "var(--series-stacked)",
  baseline: "var(--series-baseline)",
};

/** One-line explanation of each policy, for legends and tables. */
export const POLICY_HELP: Record<PolicyId, string> = {
  baseline: "Everything runs on arrival at full GPU power.",
  cap_only: "Plans GPU power caps; flexible work still runs on arrival.",
  shift_only: "Moves flexible work to cheaper, cooler hours; full GPU power.",
  stacked: "Timing plan and cap plan made separately, then combined.",
  joint: "Plans power caps and timing together (HeatShift).",
};

/** Plain names for the story page (the expert charts keep the API's names). */
export const PLAIN_NAME: Record<PolicyId, string> = {
  joint: "HeatShift (both, planned together)",
  stacked: "Both, planned separately",
  cap_only: "Lower GPU power only",
  shift_only: "Move jobs in time only",
  baseline: "Normal data center",
};

/** Marker colour per site (always beside the site's name): fixed by site, never by order. */
export function siteColor(siteId: string): string {
  const known: Record<string, string> = {
    phoenix: "var(--site-phoenix)",
    the_dalles: "var(--site-the-dalles)",
    singapore: "var(--site-singapore)",
  };
  return known[siteId] ?? "var(--ink-2)";
}
