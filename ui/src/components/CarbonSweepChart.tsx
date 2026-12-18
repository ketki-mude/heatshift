import { useState } from "react";
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { Meta, ResultLabel, SummaryRow } from "@/lib/api";
import { carbonPrice, pct } from "@/lib/format";
import { POLICY_COLOR } from "@/lib/policies";
import { ChartCard } from "./ChartCard";
import { ChartTooltip } from "./ChartTooltip";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "./ui/table";
import { ToggleGroup, ToggleGroupItem } from "./ui/toggle-group";

const METRIC_IDS = ["carbon_high_kg", "facility_kwh", "bill_usd", "weighted_cost_usd"] as const;

interface Props {
  meta: Meta;
  rows: SummaryRow[];
  labels: ResultLabel[];
  price: number;
  fetching: boolean;
  className?: string;
}

export function CarbonSweepChart({ meta, rows, labels, price, fetching, className }: Props) {
  const [metric, setMetric] = useState<string>("carbon_high_kg");
  const metrics = meta.metrics.filter((m) => (METRIC_IDS as readonly string[]).includes(m.id));
  const metricName = metrics.find((m) => m.id === metric)?.name ?? metric;
  const col = `${metric}_vs_baseline_pct`;
  const data = meta.carbon_sweep_prices.map((p) => {
    const point: Record<string, number | string> = { price: carbonPrice(p) };
    for (const r of rows) {
      if (r.carbon_price_usd_per_t === p && r.policy !== "baseline") {
        point[r.policy] = r[col] as number;
      }
    }
    return point;
  });

  const table = (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>Carbon price</TableHead>
          {meta.change_policies.map((p) => (
            <TableHead key={p} className="text-right">
              {meta.policy_names[p]}
            </TableHead>
          ))}
        </TableRow>
      </TableHeader>
      <TableBody>
        {data.map((d) => (
          <TableRow key={String(d.price)}>
            <TableCell>{d.price}</TableCell>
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
      title="What if carbon had a price?"
      description={
        <>
          The carbon price is added to the planner's cost; the bill shown elsewhere does not include
          it. Each point is a separate simulated week (prices evenly spaced, not to scale); nothing
          between them was simulated. {metricName}, change against the baseline.
        </>
      }
      labels={labels}
      table={table}
      fetching={fetching}
      controls={
        <ToggleGroup
          type="single"
          aria-label="Metric"
          value={metric}
          onValueChange={(v) => v && setMetric(v)}
        >
          {metrics.map((m) => (
            <ToggleGroupItem key={m.id} value={m.id}>
              {m.name}
            </ToggleGroupItem>
          ))}
        </ToggleGroup>
      }
    >
      <LineChart
        responsive
        style={{ width: "100%", height: 280 }}
        data={data}
        margin={{ top: 8, right: 16, bottom: 4, left: 0 }}
        accessibilityLayer
      >
        <CartesianGrid vertical={false} />
        <XAxis dataKey="price" tickLine={false} />
        <YAxis tickFormatter={(v: number) => pct(v, 0)} width={56} tickLine={false} />
        <ReferenceLine y={0} stroke="var(--axis)" />
        <ReferenceLine
          x={carbonPrice(price)}
          stroke="var(--ink-2)"
          strokeDasharray="3 3"
          label={{ value: "selected", position: "insideTopRight", fill: "var(--ink-2)" }}
        />
        <Tooltip
          cursor={{ stroke: "var(--ink-2)", strokeWidth: 1 }}
          content={(p) => (
            <ChartTooltip
              active={p.active}
              payload={p.payload}
              label={p.label}
              title={(l) => `Carbon price ${String(l)}`}
              format={(v) => pct(v)}
            />
          )}
        />
        <Legend
          itemSorter={null}
          iconType="plainline"
          wrapperStyle={{ fontSize: 12, color: "var(--ink-2)" }}
        />
        {meta.change_policies.map((p) => (
          <Line
            key={p}
            dataKey={p}
            name={meta.policy_names[p]}
            stroke={POLICY_COLOR[p]}
            strokeWidth={2}
            dot={{ r: 4, strokeWidth: 2, stroke: "var(--surface)", fill: POLICY_COLOR[p] }}
            activeDot={{ r: 5, strokeWidth: 2, stroke: "var(--surface)" }}
            isAnimationActive={false}
          />
        ))}
      </LineChart>
    </ChartCard>
  );
}
