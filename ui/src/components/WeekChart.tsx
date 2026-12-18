import { CartesianGrid, Line, LineChart, Tooltip, XAxis, YAxis } from "recharts";
import type { HourlyRow, Meta, ResultLabel } from "@/lib/api";
import { dayLabel, hourLabel, num } from "@/lib/format";
import { POLICY_COLOR } from "@/lib/policies";
import { ChartCard } from "./ChartCard";
import { ChartTooltip } from "./ChartTooltip";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "./ui/table";

interface Props {
  meta: Meta;
  rows: HourlyRow[];
  labels: ResultLabel[];
  siteName: string;
  fetching: boolean;
  className?: string;
}

interface Point {
  hour: number;
  base_kw: number;
  hs_kw: number;
  base_cap: number | null;
  hs_cap: number | null;
  temp: number;
  price: number;
}

function Panel({
  title,
  data,
  start,
  series,
  format,
  height = 150,
  showDays = false,
}: {
  title: string;
  data: Point[];
  start: string;
  series: { key: keyof Point; name: string; colour: string }[];
  format: (v: number) => string;
  height?: number;
  showDays?: boolean;
}) {
  const ticks = data.filter((d) => d.hour % 24 === 0).map((d) => d.hour);
  return (
    <figure className="flex flex-col gap-1">
      <figcaption className="text-xs font-medium text-ink-2">{title}</figcaption>
      <LineChart
        responsive
        style={{ width: "100%", height }}
        data={data}
        syncId="week"
        margin={{ top: 4, right: 12, bottom: 0, left: 0 }}
        accessibilityLayer
      >
        <CartesianGrid vertical={false} />
        <XAxis
          dataKey="hour"
          type="number"
          domain={[0, data.length - 1]}
          ticks={ticks}
          tickFormatter={(h: number) => (showDays ? dayLabel(start, h) : "")}
          tickLine={false}
          height={showDays ? 24 : 6}
        />
        <YAxis width={56} tickFormatter={(v: number) => num(v)} tickLine={false} />
        <Tooltip
          cursor={{ stroke: "var(--ink-2)", strokeWidth: 1 }}
          content={(p) => (
            <ChartTooltip
              active={p.active}
              payload={p.payload}
              label={p.label}
              title={(l) => hourLabel(start, Number(l))}
              format={(v) => format(v)}
            />
          )}
        />
        {series.map((s) => (
          <Line
            key={s.key}
            dataKey={s.key}
            name={s.name}
            stroke={s.colour}
            strokeWidth={s.key.startsWith("base") ? 1.5 : 2}
            dot={false}
            activeDot={{ r: 4, strokeWidth: 2, stroke: "var(--surface)" }}
            isAnimationActive={false}
            connectNulls={false}
          />
        ))}
      </LineChart>
    </figure>
  );
}

/** Hour by hour for one site and carbon price: what the facility drew and why. */
export function WeekChart({ meta, rows, labels, siteName, fetching, className }: Props) {
  const start = meta.analysis_week.start;
  const base = rows.filter((r) => r.policy === "baseline" && r.in_week);
  const hs = new Map(rows.filter((r) => r.policy === "joint").map((r) => [r.hour, r]));
  const data: Point[] = base.map((b) => {
    const h = hs.get(b.hour);
    return {
      hour: b.hour,
      base_kw: b.facility_kwh,
      hs_kw: h?.facility_kwh ?? NaN,
      base_cap: b.mean_busy_cap_w,
      hs_cap: h?.mean_busy_cap_w ?? null,
      temp: b.temp_c,
      price: b.price_usd_per_kwh * 100,
    };
  });
  const names = meta.policy_names;
  const pair = (b: keyof Point, h: keyof Point) => [
    { key: b, name: names.baseline, colour: POLICY_COLOR.baseline },
    { key: h, name: names.joint, colour: POLICY_COLOR.joint },
  ];

  const table = (
    <div className="max-h-96 overflow-y-auto">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Hour</TableHead>
            <TableHead className="text-right">Baseline kW</TableHead>
            <TableHead className="text-right">HeatShift kW</TableHead>
            <TableHead className="text-right">HeatShift mean cap W</TableHead>
            <TableHead className="text-right">Outdoor °C</TableHead>
            <TableHead className="text-right">Price ¢/kWh</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {data.map((d) => (
            <TableRow key={d.hour}>
              <TableCell>{hourLabel(start, d.hour)}</TableCell>
              <TableCell className="text-right">{num(d.base_kw)}</TableCell>
              <TableCell className="text-right">{num(d.hs_kw)}</TableCell>
              <TableCell className="text-right">{num(d.hs_cap)}</TableCell>
              <TableCell className="text-right">{num(d.temp, 1)}</TableCell>
              <TableCell className="text-right">{num(d.price, 2)}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );

  return (
    <ChartCard
      className={className}
      title={`The week, hour by hour: ${siteName}`}
      description="Site-local time. The 24 hours after the week, when late work can still finish, are not shown. Hover any panel to read all four at that hour."
      labels={labels}
      table={table}
      fetching={fetching}
    >
      <div className="mb-2 flex flex-wrap gap-4 text-xs text-ink-2" aria-hidden="true">
        {pair("base_kw", "hs_kw").map((s) => (
          <span key={s.name} className="flex items-center gap-1.5">
            <span className="inline-block h-0.5 w-4 rounded" style={{ background: s.colour }} />
            {s.name}
          </span>
        ))}
      </div>
      <div className="flex flex-col gap-3">
        <Panel
          title="Facility power (kW, hourly mean)"
          data={data}
          start={start}
          series={pair("base_kw", "hs_kw")}
          format={(v) => `${num(v)} kW`}
          height={180}
        />
        <Panel
          title="GPU power cap (W, mean over busy GPUs)"
          data={data}
          start={start}
          series={pair("base_cap", "hs_cap")}
          format={(v) => `${num(v)} W`}
        />
        <Panel
          title="Outdoor temperature (°C)"
          data={data}
          start={start}
          series={[{ key: "temp", name: "Temperature", colour: "var(--ink-2)" }]}
          format={(v) => `${num(v, 1)} °C`}
        />
        <Panel
          title="Electricity price (¢/kWh)"
          data={data}
          start={start}
          series={[{ key: "price", name: "Price", colour: "var(--ink-2)" }]}
          format={(v) => `${num(v, 2)} ¢/kWh`}
          showDays
        />
      </div>
    </ChartCard>
  );
}
