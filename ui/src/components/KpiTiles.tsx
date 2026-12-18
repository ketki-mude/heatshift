import type { SummaryRow } from "@/lib/api";
import { num, pct, rate, usd } from "@/lib/format";

interface Tile {
  label: string;
  value: string;
  detail: string;
}

function tiles(base: SummaryRow, hs: SummaryRow): Tile[] {
  const ch = (col: string) => hs[`${col}_vs_baseline_pct`] as number;
  return [
    {
      label: "Facility energy",
      value: pct(ch("facility_kwh")),
      detail: `${num(base.facility_kwh / 1000, 1)} → ${num(hs.facility_kwh / 1000, 1)} MWh`,
    },
    {
      label: "Water",
      value: pct(ch("water_l")),
      detail: `${num(base.water_l / 1000, 1)} → ${num(hs.water_l / 1000, 1)} m³`,
    },
    {
      label: "Electricity + water bill",
      value: pct(ch("bill_usd")),
      detail: `${usd(base.bill_usd)} → ${usd(hs.bill_usd)}`,
    },
    {
      label: "Grid carbon (high bound)",
      value: pct(ch("carbon_high_kg")),
      detail: `low bound ${pct(ch("carbon_low_kg"))}; the grid's carbon intensity is a range`,
    },
    {
      label: "Peak facility power",
      value: pct(ch("peak_facility_kw")),
      detail: `${num(base.peak_facility_kw)} → ${num(hs.peak_facility_kw)} kW`,
    },
    {
      label: "Service",
      value: `${rate(hs.interactive_miss_pct)} missed`,
      detail: `interactive tokens over the latency target (baseline ${rate(base.interactive_miss_pct)}); late batch ${rate(hs.batch_late_pct)}`,
    },
  ];
}

/** HeatShift against the baseline for one site and carbon price, as served by the API. */
export function KpiTiles({ rows }: { rows: SummaryRow[] }) {
  const base = rows.find((r) => r.policy === "baseline");
  const hs = rows.find((r) => r.policy === "joint");
  if (!base || !hs) return null;
  return (
    <dl className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
      {tiles(base, hs).map((t) => (
        <div key={t.label} className="rounded-xl border border-border bg-surface p-4">
          <dt className="text-xs font-medium text-ink-2">{t.label}</dt>
          <dd className="mt-1 text-2xl font-semibold text-ink">{t.value}</dd>
          <dd className="mt-1 text-xs text-ink-2">{t.detail}</dd>
        </div>
      ))}
    </dl>
  );
}
