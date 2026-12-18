import type { Meta, ResultLabel, SummaryRow } from "@/lib/api";
import { pct, rate } from "@/lib/format";
import { Stamp } from "./LabelBanner";
import { Card, CardDescription, CardFooter, CardHeader, CardTitle } from "./ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "./ui/table";

interface Props {
  meta: Meta;
  siteId: string;
  rows: SummaryRow[];
  defaults: SummaryRow[];
  labels: ResultLabel[];
  className?: string;
}

const COLUMNS = [
  ["facility_kwh", "Facility energy"],
  ["water_l", "Water"],
  ["bill_usd", "Bill"],
  ["carbon_high_kg", "Carbon (high)"],
] as const;

/** HeatShift (joint) against each run's own baseline, at the default point. */
export function SensitivityTable({ meta, siteId, rows, defaults, labels, className }: Props) {
  const find = (rs: SummaryRow[], policy: string) =>
    rs.find((r) => r.policy === policy && r.site_id === siteId);
  const base = find(defaults, "joint");
  const baseBaseline = find(defaults, "baseline");
  const runs = Object.entries(meta.sensitivity)
    .map(([name, info]) => {
      const run = rows.filter((r) => r.run_name === name);
      return { name, info, row: find(run, "joint"), baseline: find(run, "baseline") };
    })
    .filter((r) => r.row);
  const misses = (hs?: SummaryRow, b?: SummaryRow) =>
    `${rate(hs?.interactive_miss_pct)} (${rate(b?.interactive_miss_pct)})`;
  return (
    <Card className={className}>
      <CardHeader>
        <div>
          <CardTitle>Sensitivity: change one assumption at a time</CardTitle>
          <CardDescription>
            HeatShift against the baseline of the same run. Decision numbers refer to the project's
            decision log. A run where even the baseline misses the latency target is overloaded: its
            savings are not comparable. n/a: the baseline uses none (a dry cooler uses no water).
          </CardDescription>
        </div>
      </CardHeader>
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Run</TableHead>
            {COLUMNS.map(([, name]) => (
              <TableHead key={name} className="text-right">
                {name}
              </TableHead>
            ))}
            <TableHead className="text-right">Latency misses (baseline)</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {base && (
            <TableRow className="font-medium">
              <TableCell>Default assumptions</TableCell>
              {COLUMNS.map(([col]) => (
                <TableCell key={col} className="text-right">
                  {pct(base[`${col}_vs_baseline_pct`] as number)}
                </TableCell>
              ))}
              <TableCell className="text-right">{misses(base, baseBaseline)}</TableCell>
            </TableRow>
          )}
          {runs.map(({ name, info, row, baseline }) => (
            <TableRow key={name}>
              <TableCell>
                {info.label} <span className="text-xs text-ink-2">({info.decision})</span>
              </TableCell>
              {COLUMNS.map(([col]) => (
                <TableCell key={col} className="text-right">
                  {pct(row?.[`${col}_vs_baseline_pct`] as number)}
                </TableCell>
              ))}
              <TableCell className="text-right">{misses(row, baseline)}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
      <CardFooter>
        <Stamp labels={labels} />
      </CardFooter>
    </Card>
  );
}
