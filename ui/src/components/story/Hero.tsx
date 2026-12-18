import { useId, useState } from "react";
import type { Meta, ResultLabel, Site } from "@/lib/api";
import { num, pct, rate } from "@/lib/format";
import { doc } from "@/lib/links";
import { change, type Pair, weekRange } from "@/lib/story";
import { LabelBanner } from "../LabelBanner";
import { Choice } from "./Choice";
import { LabelChips } from "./Frame";

interface Props {
  meta: Meta;
  sites: Site[];
  siteId: string;
  onSite: (id: string) => void;
  pair: Pair | undefined;
  headline: string;
  labels: ResultLabel[];
}

/** Words for a change: lower, higher, or the same once rounded. */
const direction = (v: number, lower: string, higher: string, same: string) =>
  !Number.isFinite(v) ? "" : pct(v) === pct(0) ? same : v < 0 ? lower : higher;

function Tile({ label, value, detail }: { label: string; value: string; detail: string }) {
  return (
    <div className="flex flex-col gap-1 rounded-2xl border border-border bg-surface p-5">
      <dt className="text-sm font-medium text-ink">{label}</dt>
      <dd className="text-4xl font-bold tracking-tight text-accent-ink">{value}</dd>
      <dd className="text-sm text-ink-2">{detail}</dd>
    </div>
  );
}

function tiles({ base, hs }: Pair) {
  const energy = change(hs, "facility_kwh");
  const water = change(hs, "water_l");
  const bill = change(hs, "bill_usd");
  return [
    {
      label: "Electricity",
      value: pct(energy),
      detail: direction(
        energy,
        "less, for computing and cooling",
        "more, for computing and cooling",
        "about the same, for computing and cooling",
      ),
    },
    {
      label: "Cooling water",
      value: base.water_l > 0 ? pct(water) : "none",
      detail:
        base.water_l > 0
          ? `${num(hs.water_l)} litres instead of ${num(base.water_l)} this week`
          : "this cooling system uses no water",
    },
    {
      label: "Cost",
      value: pct(bill),
      detail: direction(
        bill,
        "lower electricity and water bill",
        "higher electricity and water bill",
        "about the same electricity and water bill",
      ),
    },
    {
      label: "Slow chat replies",
      value: rate(hs.interactive_miss_pct),
      detail: `over the response-time target (normal data center: ${rate(base.interactive_miss_pct)})`,
    },
  ];
}

/** First screen: what HeatShift is, the site, and its four headline results. */
export function Hero({ meta, sites, siteId, onSite, pair, headline, labels }: Props) {
  const [about, setAbout] = useState(false);
  const pickerId = useId();
  const aboutId = useId();
  const week = weekRange(meta.analysis_week.start, meta.analysis_week.days);
  const share = Math.round(meta.default.batch_share * 100);
  const load = Math.round(meta.default.peak_load * 100);
  return (
    <section id="top" aria-labelledby="hero-title" className="flex flex-col gap-6">
      <div className="flex flex-col gap-4">
        <p className="text-xs font-bold tracking-wider text-notice-ink uppercase">
          One simulated week · {week}
        </p>
        <h1
          id="hero-title"
          className="max-w-3xl text-4xl font-bold tracking-tight text-ink text-balance md:text-5xl"
        >
          {headline}
        </h1>
        <p className="max-w-2xl text-lg text-ink-2">
          HeatShift lowers GPU power when cooling is expensive, and runs jobs that can wait in
          cooler, cheaper hours. This is what it did in one simulated week.
        </p>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-3">
          <span id={pickerId} className="text-sm font-medium text-ink">
            Data center in
          </span>
          <Choice
            labelledBy={pickerId}
            value={siteId}
            onChange={onSite}
            options={sites.map((s) => ({ value: s.site_id, label: s.name }))}
          />
        </div>
        <button
          type="button"
          aria-expanded={about}
          aria-controls={aboutId}
          onClick={() => setAbout((a) => !a)}
          className="rounded-full border border-notice-border bg-notice-wash px-4 py-1.5 text-sm font-medium text-notice-ink hover:border-notice-ink"
        >
          Simulated · how we got these numbers
        </button>
      </div>

      {about && (
        <div
          id={aboutId}
          className="flex flex-col gap-3 rounded-2xl border border-notice-border bg-notice-wash p-5 text-sm text-ink"
        >
          <p>
            The weather, electricity prices, grid carbon, water prices and AI requests are real
            public data. The data center is a model: its servers and cooling are simulated hour by
            hour, once as a normal data center and once with HeatShift, on exactly the same inputs.
          </p>
          <LabelBanner labels={labels} />
          <p className="text-ink-2">
            More detail:{" "}
            <a className="text-ink underline underline-offset-2" href={doc("docs/method.md")}>
              method
            </a>
            ,{" "}
            <a className="text-ink underline underline-offset-2" href={doc("RESULTS.md")}>
              all results
            </a>
            ,{" "}
            <a className="text-ink underline underline-offset-2" href={doc("docs/limitations.md")}>
              limitations
            </a>
            .
          </p>
        </div>
      )}

      {pair ? (
        <dl className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {tiles(pair).map((t) => (
            <Tile key={t.label} {...t} />
          ))}
        </dl>
      ) : (
        <p className="text-sm text-ink-2">Loading results…</p>
      )}

      <div className="flex flex-col gap-3">
        <p className="text-sm text-ink-2">
          Compared with a normal data center that runs everything at full power as soon as it
          arrives. Same AI traffic in both: {share}% of the work can wait, and at the busiest moment
          the servers use {load}% of their safe capacity.
        </p>
        <LabelChips labels={labels} />
      </div>
    </section>
  );
}
