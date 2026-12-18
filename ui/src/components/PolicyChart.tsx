import { useState } from "react";
import { Bar, BarChart, CartesianGrid, Cell, ReferenceLine, Tooltip, XAxis, YAxis } from "recharts";
import type { Meta, PolicyId, ResultLabel, SummaryRow } from "@/lib/api";
import { changeAxis } from "@/lib/axis";
import { pct, rate } from "@/lib/format";
import { POLICY_COLOR, POLICY_HELP } from "@/lib/policies";
import { ChartCard } from "./ChartCard";
import { ChartTooltip } from "./ChartTooltip";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "./ui/table";
import { ToggleGroup, ToggleGroupItem } from "./ui/toggle-group";

const METRIC_IDS = [
  "facility_kwh",
  "water_l",
  "bill_usd",
  "carbon_high_kg",
  "weighted_cost_usd",
  "peak_facility_kw",
] as const;

interface Props {
  meta: Meta;
  rows: SummaryRow[];
  labels: ResultLabel[];
  fetching: boolean;
  className?: string;
}

interface BarLabelProps {
  x?: number | string;
  y?: number | string;
  width?: number | string;
  height?: number | string;
  value?: unknown;
}

function BarValue({ x = 0, y = 0, width = 0, height = 0, value }: BarLabelProps) {
  const v = Number(value);
  const [x0, w, y0, h] = [Number(x), Number(width), Number(y), Number(height)];
  const left = Math.min(x0, x0 + w);
  const right = Math.max(x0, x0 + w);
  const neg = v < 0;
  return (
    <text
      x={neg ? left - 6 : right + 6}
      y={y0 + h / 2}
      dy="0.35em"
      textAnchor={neg ? "end" : "start"}
      fontSize={12}
      fill="var(--ink)"
      className="tabular"
    >
      {pct(v)}
    </text>
  );
}

export function PolicyChart({ meta, rows, labels, fetching, className }: Props) {
  const [metric, setMetric] = useState<string>("facility_kwh");
  const metrics = meta.metrics.filter((m) => (METRIC_IDS as readonly string[]).includes(m.id));
  const metricName = metrics.find((m) => m.id === metric)?.name ?? metric;
  const data = meta.change_policies
    .map((p) => rows.find((r) => r.policy === p))
    .filter((r): r is SummaryRow => !!r)
    .map((r) => ({
      policy: r.policy,
      name: meta.policy_names[r.policy],
      value: r[`${metric}_vs_baseline_pct`] as number,
      miss: r.interactive_miss_pct,
      late: r.batch_late_pct,
    }));
  const values = data.map((d) => d.value).filter(Number.isFinite);
  const { domain, ticks } = changeAxis(values);

  const table = (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>Policy</TableHead>
          {metrics.map((m) => (
            <TableHead key={m.id} className="text-right">
              {m.name}
            </TableHead>
          ))}
          <TableHead className="text-right">Latency misses</TableHead>
          <TableHead className="text-right">Late batch</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {meta.change_policies.map((p) => {
          const r = rows.find((x) => x.policy === p);
          if (!r) return null;
          return (
            <TableRow key={p}>
              <TableCell>
                <div className="font-medium">{meta.policy_names[p]}</div>
                <div className="text-xs text-ink-2">{POLICY_HELP[p]}</div>
              </TableCell>
              {metrics.map((m) => (
                <TableCell key={m.id} className="text-right">
                  {pct(r[`${m.id}_vs_baseline_pct`] as number)}
                </TableCell>
              ))}
              <TableCell className="text-right">{rate(r.interactive_miss_pct)}</TableCell>
              <TableCell className="text-right">{rate(r.batch_late_pct)}</TableCell>
            </TableRow>
          );
        })}
      </TableBody>
    </Table>
  );

  return (
    <ChartCard
      className={className}
      title="Every policy against the baseline"
      description="Change over the week against running everything on arrival at full GPU power. Negative is a saving."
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
      <BarChart
        responsive
        style={{ width: "100%", height: 240 }}
        data={data}
        layout="vertical"
        margin={{ top: 4, right: 16, bottom: 4, left: 8 }}
        barCategoryGap={10}
        accessibilityLayer
      >
        <CartesianGrid horizontal={false} />
        <XAxis
          type="number"
          domain={domain}
          ticks={ticks}
          tickFormatter={(v: number) => pct(v, 0)}
          tickLine={false}
        />
        <YAxis type="category" dataKey="name" width={170} tickLine={false} axisLine={false} />
        <ReferenceLine x={0} stroke="var(--axis)" />
        <Tooltip
          cursor={{ fill: "var(--wash)" }}
          content={(p) => (
            <ChartTooltip
              active={p.active}
              payload={p.payload}
              label={p.label}
              format={(v) => `${pct(v)} ${metricName.toLowerCase()}`}
            />
          )}
        />
        <Bar
          dataKey="value"
          name="Change"
          radius={4}
          isAnimationActive={false}
          label={(props: BarLabelProps) => <BarValue {...props} />}
        >
          {data.map((d) => (
            <Cell key={d.policy} fill={POLICY_COLOR[d.policy as PolicyId]} />
          ))}
        </Bar>
      </BarChart>
    </ChartCard>
  );
}
