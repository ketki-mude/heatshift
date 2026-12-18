import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ReferenceLine,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { Meta, ResultLabel, SummaryRow } from "@/lib/api";
import { pct } from "@/lib/format";
import { POLICY_COLOR } from "@/lib/policies";
import { ChartCard } from "./ChartCard";
import { ChartTooltip } from "./ChartTooltip";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "./ui/table";

interface Props {
  meta: Meta;
  rows: SummaryRow[];
  labels: ResultLabel[];
  fetching: boolean;
  className?: string;
}

/** How much of the saving depends on the placeholder GPU curve's shape. */
export function ExponentChart({ meta, rows, labels, fetching, className }: Props) {
  const exponents = [...new Set(rows.map((r) => r.power_exponent))].sort((a, b) => a - b);
  const data = exponents.map((e) => {
    const point: Record<string, number | string> = { exponent: `Exponent ${e}` };
    for (const r of rows) {
      if (r.power_exponent === e && r.policy !== "baseline") {
        point[r.policy] = r.facility_kwh_vs_baseline_pct as number;
      }
    }
    return point;
  });

  const table = (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>Placeholder profile</TableHead>
          {meta.change_policies.map((p) => (
            <TableHead key={p} className="text-right">
              {meta.policy_names[p]}
            </TableHead>
          ))}
        </TableRow>
      </TableHeader>
      <TableBody>
        {data.map((d) => (
          <TableRow key={String(d.exponent)}>
            <TableCell>{d.exponent}</TableCell>
            {meta.change_policies.map((p) => (
              <TableCell key={p} className="text-right">
                {pct(d[p] as number)}
              </TableCell>
            ))}
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );

  return (
    <ChartCard
      className={className}
      title="How much rests on the placeholder GPU curve"
      description="Facility energy against the baseline for three placeholder GPU profiles: throughput grows with power raised to the exponent. A lower exponent means a power cap costs less speed. None of the three is measured."
      labels={labels}
      table={table}
      fetching={fetching}
    >
      <BarChart
        responsive
        style={{ width: "100%", height: 260 }}
        data={data}
        margin={{ top: 8, right: 16, bottom: 4, left: 0 }}
        barGap={2}
        accessibilityLayer
      >
        <CartesianGrid vertical={false} />
        <XAxis dataKey="exponent" tickLine={false} />
        <YAxis tickFormatter={(v: number) => pct(v, 0)} width={56} tickLine={false} />
        <ReferenceLine y={0} stroke="var(--axis)" />
        <Tooltip
          cursor={{ fill: "var(--wash)" }}
          content={(p) => (
            <ChartTooltip
              active={p.active}
              payload={p.payload}
              label={p.label}
              format={(v) => pct(v)}
            />
          )}
        />
        <Legend
          itemSorter={null}
          iconType="rect"
          wrapperStyle={{ fontSize: 12, color: "var(--ink-2)" }}
        />
        {meta.change_policies.map((p) => (
          <Bar
            key={p}
            dataKey={p}
            name={meta.policy_names[p]}
            fill={POLICY_COLOR[p]}
            radius={4}
            isAnimationActive={false}
          />
        ))}
      </BarChart>
    </ChartCard>
  );
}
