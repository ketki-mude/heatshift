import { useEffect, useId, useState } from "react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { HourlyRow, Meta, ResultLabel, Site } from "@/lib/api";
import { niceTicks } from "@/lib/axis";
import { dayLabel, num } from "@/lib/format";
import { POLICY_COLOR } from "@/lib/policies";
import {
  clock,
  coolingNow,
  dayPoints,
  type DayPoint,
  dayTitle,
  extremes,
  hottestDay,
  hourAction,
  hourStory,
  longDay,
} from "@/lib/story";
import { cn } from "@/lib/utils";
import { ChartTooltip } from "../ChartTooltip";
import { Stamp } from "../LabelBanner";
import { Button } from "../ui/button";
import { Slider } from "../ui/slider";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "../ui/table";
import { Choice } from "./Choice";
import { Panel, Section } from "./Frame";

interface Props {
  meta: Meta;
  site: Site;
  rows: HourlyRow[];
  labels: ResultLabel[];
}

const TICKS = [0, 6, 12, 18, 23];
const NORMAL = "Normal data center";
const HEATSHIFT = "HeatShift";
const STEP_MS = 650;

function Legend() {
  const line = (colour: string, label: string) => (
    <span className="flex items-center gap-1.5">
      <span
        aria-hidden="true"
        className="inline-block h-0.5 w-4 rounded"
        style={{ background: colour }}
      />
      {label}
    </span>
  );
  return (
    <div className="flex flex-wrap gap-x-5 gap-y-1 text-xs text-ink-2">
      <span className="flex items-center gap-1.5">
        <span
          aria-hidden="true"
          className="inline-block h-2.5 w-4 rounded-sm"
          style={{ background: "var(--temp-fill)", border: "1.5px solid var(--temp-line)" }}
        />
        Outside temperature
      </span>
      {line(POLICY_COLOR.baseline, NORMAL)}
      {line(POLICY_COLOR.joint, HEATSHIFT)}
    </div>
  );
}

/** One day hour by hour: outside temperature above, server power below, a shared hour cursor. */
function DayChart({
  points,
  hour,
  onHour,
}: {
  points: DayPoint[];
  hour: number;
  onHour: (h: number) => void;
}) {
  const temps = points.map((p) => p.temp);
  const temp = niceTicks(Math.min(...temps), Math.max(...temps));
  const kw = niceTicks(0, Math.max(...points.flatMap((p) => [p.base_kw, p.hs_kw])));
  const click = (s: { activeLabel?: unknown }) => {
    const h = Number(s.activeLabel);
    if (Number.isFinite(h)) onHour(h);
  };
  const tooltip = (format: (v: number) => string) => (
    <Tooltip
      cursor={{ stroke: "var(--ink-2)", strokeWidth: 1, strokeDasharray: "3 3" }}
      content={(p) => (
        <ChartTooltip
          active={p.active}
          payload={p.payload}
          label={p.label}
          title={(l) => clock(Number(l))}
          format={(v) => format(v)}
        />
      )}
    />
  );
  const xAxis = (show: boolean) => (
    <XAxis
      dataKey="hour"
      type="number"
      domain={[0, 23]}
      ticks={TICKS}
      tickFormatter={(h: number) => (show ? clock(h) : "")}
      tickLine={false}
      height={show ? 24 : 4}
    />
  );
  return (
    <figure className="flex flex-col gap-2">
      <Legend />
      <figcaption className="sr-only">
        Outside temperature and server power for each hour of the day, a normal data center against
        HeatShift. The table view lists every hour.
      </figcaption>
      <p className="text-xs font-medium text-ink-2">
        Outside temperature, °C ({num(Math.min(...temps), 0)}–{num(Math.max(...temps), 0)} °C this
        day)
      </p>
      <AreaChart
        responsive
        style={{ width: "100%", height: 110 }}
        data={points}
        syncId="day"
        margin={{ top: 6, right: 12, bottom: 6, left: 0 }}
        onClick={click}
        accessibilityLayer
      >
        <CartesianGrid vertical={false} />
        {xAxis(false)}
        <YAxis domain={temp.domain} ticks={temp.ticks} width={44} tickLine={false} />
        {tooltip((v) => `${num(v, 1)} °C`)}
        <ReferenceLine x={hour} stroke="var(--ink)" strokeWidth={1.5} />
        <Area
          dataKey="temp"
          name="Outside temperature"
          stroke="var(--temp-line)"
          strokeWidth={2}
          fill="var(--temp-fill)"
          fillOpacity={1}
          baseValue={temp.domain[0]}
          isAnimationActive={false}
          activeDot={{ r: 4, strokeWidth: 2, stroke: "var(--surface)" }}
        />
      </AreaChart>
      <p className="mt-2 text-xs font-medium text-ink-2">
        Server power, kW (all of it becomes heat that the cooling must remove)
      </p>
      <LineChart
        responsive
        style={{ width: "100%", height: 200 }}
        data={points}
        syncId="day"
        margin={{ top: 4, right: 12, bottom: 0, left: 0 }}
        onClick={click}
        accessibilityLayer
      >
        <CartesianGrid vertical={false} />
        {xAxis(true)}
        <YAxis domain={kw.domain} ticks={kw.ticks} width={44} tickLine={false} />
        {tooltip((v) => `${num(v, 1)} kW`)}
        <ReferenceLine x={hour} stroke="var(--ink)" strokeWidth={1.5} />
        <Line
          dataKey="base_kw"
          name={NORMAL}
          stroke={POLICY_COLOR.baseline}
          strokeWidth={2}
          dot={false}
          activeDot={{ r: 4, strokeWidth: 2, stroke: "var(--surface)" }}
          isAnimationActive={false}
        />
        <Line
          dataKey="hs_kw"
          name={HEATSHIFT}
          stroke={POLICY_COLOR.joint}
          strokeWidth={2.5}
          dot={false}
          activeDot={{ r: 4, strokeWidth: 2, stroke: "var(--surface)" }}
          isAnimationActive={false}
        />
      </LineChart>
    </figure>
  );
}

function DayTable({ points }: { points: DayPoint[] }) {
  return (
    <div className="max-h-96 overflow-y-auto">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Hour</TableHead>
            <TableHead className="text-right">Outside °C</TableHead>
            <TableHead>Cooling</TableHead>
            <TableHead className="text-right">Normal kW</TableHead>
            <TableHead className="text-right">HeatShift kW</TableHead>
            <TableHead className="text-right">HeatShift GPU limit W</TableHead>
            <TableHead className="text-right">
              GPUs on jobs that can wait (normal / HeatShift)
            </TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {points.map((p) => (
            <TableRow key={p.hour}>
              <TableCell>{clock(p.hour)}</TableCell>
              <TableCell className="text-right">{num(p.temp, 1)}</TableCell>
              <TableCell>{coolingNow(p.cooling)}</TableCell>
              <TableCell className="text-right">{num(p.base_kw, 1)}</TableCell>
              <TableCell className="text-right">{num(p.hs_kw, 1)}</TableCell>
              <TableCell className="text-right">{num(p.hs_cap)}</TableCell>
              <TableCell className="text-right">
                {num(p.base_wait_gpus)} / {num(p.hs_wait_gpus)}
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}

function Callout({
  point,
  kind,
  onPick,
  active,
}: {
  point: DayPoint;
  kind: "hottest" | "coolest";
  onPick: (h: number) => void;
  active: boolean;
}) {
  return (
    <button
      type="button"
      onClick={() => onPick(point.hour)}
      aria-pressed={active}
      className={cn(
        "flex flex-col gap-1 rounded-xl border bg-surface p-4 text-left text-sm transition-colors hover:border-ink-2",
        active ? "border-accent-fill" : "border-border",
      )}
    >
      <span
        className={cn(
          "text-xs font-bold",
          kind === "hottest" ? "text-notice-ink" : "text-accent-ink",
        )}
      >
        {kind === "hottest" ? "Hottest hour" : "Coolest hour"}: {clock(point.hour)} ·{" "}
        {num(point.temp, 0)} °C
      </span>
      <span className="text-ink">{hourStory(point)}</span>
    </button>
  );
}

/** "Watch one day": the hottest day of the week by default, hour by hour, with a play button. */
export function DayStory({ meta, site, rows, labels }: Props) {
  const start = meta.analysis_week.start;
  const days = meta.analysis_week.days;
  const hottest = hottestDay(rows, days);
  const [day, setDay] = useState(hottest);
  const points = dayPoints(rows, day);
  const peak = extremes(points).hottest?.hour ?? 0;
  const [hour, setHour] = useState(peak);
  const [playing, setPlaying] = useState(false);
  const [table, setTable] = useState(false);
  const dayPickerId = useId();
  const sliderLabelId = useId();

  // Play: step one hour at a time; stop at the end of the day.
  useEffect(() => {
    if (!playing) return;
    const id = window.setTimeout(() => {
      if (hour >= 23) setPlaying(false);
      else setHour(hour + 1);
    }, STEP_MS);
    return () => window.clearTimeout(id);
  }, [playing, hour]);

  const pickDay = (d: number) => {
    setDay(d);
    setPlaying(false);
    setHour(extremes(dayPoints(rows, d)).hottest?.hour ?? 0);
  };
  const pickHour = (h: number) => {
    setPlaying(false);
    setHour(h);
  };

  const now = points.find((p) => p.hour === hour);
  const { hottest: hot, coolest: cool } = extremes(points);

  return (
    <Section
      id="how"
      title={points.length ? dayTitle(points) : "Watch one day, hour by hour"}
      lead={
        <>
          A normal data center runs everything at full power as it arrives. HeatShift lowers GPU
          power when cooling is expensive and runs the jobs that can wait when it is cool. Here is{" "}
          {longDay(start, day)} in {site.name}
          {day === hottest ? ", the hottest day of the simulated week" : ""}.
        </>
      }
    >
      <Panel className="flex flex-col gap-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-3">
            <span id={dayPickerId} className="text-sm font-medium text-ink">
              Day
            </span>
            <Choice
              labelledBy={dayPickerId}
              value={String(day)}
              onChange={(v) => pickDay(Number(v))}
              options={Array.from({ length: days }, (_, d) => ({
                value: String(d),
                label: `${dayLabel(start, d * 24)}${d === hottest ? " (hottest)" : ""}`,
              }))}
            />
          </div>
          <Button
            size="sm"
            variant="ghost"
            aria-pressed={table}
            onClick={() => setTable((t) => !t)}
          >
            {table ? "Show chart" : "Show table"}
          </Button>
        </div>

        {points.length === 0 ? (
          <p className="text-sm text-ink-2">No hourly results for this day.</p>
        ) : table ? (
          <DayTable points={points} />
        ) : (
          <DayChart points={points} hour={hour} onHour={pickHour} />
        )}

        <div className="flex flex-wrap items-center gap-4">
          <button
            type="button"
            onClick={() => {
              if (!playing && hour >= 23) setHour(0);
              setPlaying((p) => !p);
            }}
            className="min-h-10 rounded-lg bg-accent-fill px-4 text-sm font-semibold text-on-accent hover:opacity-90"
          >
            {playing ? "Pause" : "Play the day"}
          </button>
          <span id={sliderLabelId} className="text-sm font-medium text-ink">
            Hour of day
          </span>
          <Slider
            className="min-w-48 flex-1"
            thumbLabel="Hour of day"
            valueText={clock(hour)}
            min={0}
            max={23}
            step={1}
            value={[hour]}
            onValueChange={(v) => pickHour(v[0] ?? 0)}
          />
        </div>

        {now && (
          <div
            aria-live={playing ? "off" : "polite"}
            className="flex flex-wrap items-baseline gap-x-6 gap-y-1 rounded-xl bg-wash px-4 py-3 text-sm"
          >
            <span className="text-xl font-bold text-ink">
              {clock(now.hour)} · {num(now.temp, 0)} °C
            </span>
            <span className="text-ink-2">
              {NORMAL} <strong className="text-ink">{num(now.base_kw, 1)} kW</strong>
            </span>
            <span className="text-accent-ink">
              {HEATSHIFT} <strong>{num(now.hs_kw, 1)} kW</strong>
            </span>
            <span className="font-semibold text-ink">{hourAction(now)}</span>
          </div>
        )}

        {hot && cool && (
          <div className="grid gap-3 md:grid-cols-2">
            <Callout point={hot} kind="hottest" onPick={pickHour} active={hour === hot.hour} />
            <Callout point={cool} kind="coolest" onPick={pickHour} active={hour === cool.hour} />
          </div>
        )}

        <p className="text-xs text-ink-2">
          Site-local time; server power is the average over each hour. Pick an hour on the chart,
          the slider or a card.
        </p>
        <Stamp labels={labels} />
      </Panel>
    </Section>
  );
}
