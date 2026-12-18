import { Bar, BarChart, CartesianGrid, Tooltip, XAxis, YAxis } from "recharts";
import type { Forecast, Meta, ModeId } from "@/lib/api";
import { carbonPrice, pct, rate, share } from "@/lib/format";
import { POLICY_COLOR } from "@/lib/policies";
import { ChartCard } from "./ChartCard";
import { ChartTooltip } from "./ChartTooltip";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "./ui/table";

interface Props {
  meta: Meta;
  forecast: Forecast;
  siteId: string;
  price: number;
  className?: string;
}

/** How much of the perfect-forecast saving survives hourly re-planning with real forecasts. */
export function ForecastPanel({ meta, forecast, siteId, price, className }: Props) {
  // Forecast runs exist at a few carbon prices only; use the selected one when it was run.
  const fcPrice = forecast.carbon_prices.includes(price) ? price : 0;
  const kept = forecast.kept.filter(
    (k) =>
      k.metric === "facility_kwh" && k.site_id === siteId && k.carbon_price_usd_per_t === fcPrice,
  );
  const modes = Object.keys(forecast.mode_names) as ModeId[];
  const joint = modes
    .map((m) => kept.find((k) => k.mode === m && k.policy === "joint"))
    .filter((k) => k !== undefined);
  const data = joint.map((k) => ({
    mode: forecast.mode_names[k.mode],
    kept: k.kept === null ? null : k.kept * 100,
    miss: k.interactive_miss_pct,
  }));
  const realMisses = joint.filter(
    (k) => k.mode.startsWith("rolling_") && k.mode !== "rolling_perfect",
  );
  const worstMiss = Math.max(0, ...realMisses.map((k) => k.interactive_miss_pct));
  const perfectMiss = joint.find((k) => k.mode === "perfect")?.interactive_miss_pct ?? 0;

  const table = (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>Policy</TableHead>
          <TableHead>Planning</TableHead>
          <TableHead className="text-right">Facility energy</TableHead>
          <TableHead className="text-right">Kept</TableHead>
          <TableHead className="text-right">Latency misses</TableHead>
          <TableHead className="text-right">Late batch</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {meta.change_policies.flatMap((p) =>
          modes.map((m) => {
            const k = kept.find((x) => x.policy === p && x.mode === m);
            if (!k) return null;
            return (
              <TableRow key={`${p}-${m}`}>
                <TableCell>{meta.policy_names[p]}</TableCell>
                <TableCell>{forecast.mode_names[m]}</TableCell>
                <TableCell className="text-right">{pct(k.change)}</TableCell>
                <TableCell className="text-right">{share(k.kept)}</TableCell>
                <TableCell className="text-right">{rate(k.interactive_miss_pct)}</TableCell>
                <TableCell className="text-right">{rate(k.batch_late_pct)}</TableCell>
              </TableRow>
            );
          }),
        )}
      </TableBody>
    </Table>
  );

  return (
    <ChartCard
      className={className}
      title="With real forecasts"
      description={
        <>
          Re-planned every hour with what was known at that hour: archived day-ahead weather
          forecasts, a traffic forecast and the latest day's grid carbon. Share of HeatShift's
          perfect-forecast facility-energy saving that is kept, at a carbon price of{" "}
          {carbonPrice(fcPrice)}.
          {forecast.peak_margin !== null && forecast.peak_margin > 0 && (
            <>
              {" "}
              With real forecasts the planner keeps +{Math.round(forecast.peak_margin * 100)}% extra
              headroom for the forecast busiest 5 minutes, a safety margin for traffic peaks the
              forecast misses.
            </>
          )}
          {worstMiss > perfectMiss && (
            <>
              {" "}
              With real forecasts up to {rate(worstMiss)} of interactive tokens miss the latency
              target (perfect forecast: {rate(perfectMiss)}).
            </>
          )}
        </>
      }
      labels={forecast.labels}
      table={table}
    >
      <BarChart
        responsive
        style={{ width: "100%", height: 220 }}
        data={data}
        layout="vertical"
        margin={{ top: 4, right: 48, bottom: 4, left: 8 }}
        accessibilityLayer
      >
        <CartesianGrid horizontal={false} />
        <XAxis
          type="number"
          domain={[0, (max: number) => Math.max(100, Math.ceil(max / 10) * 10)]}
          tickFormatter={(v: number) => `${v}%`}
          tickLine={false}
        />
        <YAxis type="category" dataKey="mode" width={250} tickLine={false} axisLine={false} />
        <Tooltip
          cursor={{ fill: "var(--wash)" }}
          content={(p) => (
            <ChartTooltip
              active={p.active}
              payload={p.payload}
              label={p.label}
              format={(v) => `${v.toFixed(0)}% kept`}
            />
          )}
        />
        <Bar
          dataKey="kept"
          name={meta.policy_names.joint}
          fill={POLICY_COLOR.joint}
          radius={4}
          isAnimationActive={false}
          label={{
            position: "right",
            fill: "var(--ink)",
            fontSize: 12,
            formatter: (v: unknown) => (typeof v === "number" ? `${v.toFixed(0)}%` : ""),
          }}
        />
      </BarChart>
    </ChartCard>
  );
}
