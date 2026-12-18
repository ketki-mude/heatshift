import type { Meta, ResultLabel, Site, SummaryRow } from "@/lib/api";
import { carbonPrice } from "@/lib/format";
import { useForecast, useGrid, useHourly, useSensitivity } from "@/lib/queries";
import { shareLabel } from "@/lib/story";
import { CarbonSweepChart } from "../CarbonSweepChart";
import { ExponentChart } from "../ExponentChart";
import { ForecastPanel } from "../ForecastPanel";
import { PolicyChart } from "../PolicyChart";
import { SensitivityTable } from "../SensitivityTable";
import { Sources } from "../Sources";
import { WeekChart } from "../WeekChart";
import { Fold, Section } from "./Frame";

interface Props {
  meta: Meta;
  site: Site;
  price: number;
  /** The carbon-price sweep at this site (every policy, every price). */
  sweep: SummaryRow[];
  labels: ResultLabel[];
}

// Inside a fold the chart's own card frame is dropped: the fold is the frame.
const FLUSH = "border-0 bg-transparent p-0";
const loading = <p className="text-sm text-ink-2">Loading…</p>;

function Week({ meta, site, runId }: { meta: Meta; site: Site; runId: string | undefined }) {
  const hourly = useHourly(runId);
  if (!hourly.data) return loading;
  return (
    <WeekChart
      className={FLUSH}
      meta={meta}
      rows={hourly.data.rows}
      labels={hourly.data.labels}
      siteName={site.name}
      fetching={hourly.isPlaceholderData}
    />
  );
}

function Exponents({ meta, site }: { meta: Meta; site: Site }) {
  const grid = useGrid(site.site_id, meta.default.peak_load, meta.default.batch_share);
  if (!grid.data) return loading;
  return (
    <ExponentChart
      className={FLUSH}
      meta={meta}
      rows={grid.data.rows}
      labels={grid.data.labels}
      fetching={grid.isPlaceholderData}
    />
  );
}

function Forecasts({ meta, site, price }: { meta: Meta; site: Site; price: number }) {
  const forecast = useForecast(meta.forecast_available);
  if (!meta.forecast_available) {
    return <p className="text-sm text-ink-2">No forecast results in this build.</p>;
  }
  if (!forecast.data) return loading;
  return (
    <ForecastPanel
      className={FLUSH}
      meta={meta}
      forecast={forecast.data}
      siteId={site.site_id}
      price={price}
    />
  );
}

function Sensitivity({ meta, site }: { meta: Meta; site: Site }) {
  const s = useSensitivity();
  if (!s.data) return loading;
  return (
    <SensitivityTable
      className={FLUSH}
      meta={meta}
      siteId={site.site_id}
      rows={s.data.rows}
      defaults={s.data.default}
      labels={s.data.labels}
    />
  );
}

/** Every chart and table of the detailed dashboard, folded away; each loads when opened. */
export function Experts({ meta, site, price, sweep, labels }: Props) {
  const atPrice = sweep.filter((r) => r.carbon_price_usd_per_t === price);
  const runId = atPrice[0]?.run_id;
  const context = `${site.name}, carbon price ${carbonPrice(price)}, ${shareLabel(meta.default.batch_share)} able to wait`;
  return (
    <Section
      id="experts"
      title="For experts"
      lead={
        <>
          Every chart and table of the detailed dashboard, folded away. They show {context}: change
          the city at the top of the page and the carbon price in Try it yourself.
        </>
      }
    >
      <div className="flex flex-col gap-3">
        <Fold title="Every approach against a normal data center" hint={context}>
          <PolicyChart
            className={FLUSH}
            meta={meta}
            rows={atPrice}
            labels={labels}
            fetching={false}
          />
        </Fold>
        <Fold title="What if carbon had a price?" hint={`${site.name}, every simulated price`}>
          <CarbonSweepChart
            className={FLUSH}
            meta={meta}
            rows={sweep}
            labels={labels}
            price={price}
            fetching={false}
          />
        </Fold>
        <Fold title="The week, hour by hour" hint={context}>
          <Week meta={meta} site={site} runId={runId} />
        </Fold>
        <Fold
          title="How much rests on the estimated GPU data"
          hint="Three placeholder GPU curves, none of them measured"
        >
          <Exponents meta={meta} site={site} />
        </Fold>
        <Fold
          title="With real forecasts instead of perfect knowledge"
          hint="Re-planned every hour with what was known at that hour"
        >
          <Forecasts meta={meta} site={site} price={price} />
        </Fold>
        <Fold title="Change one assumption at a time" hint={`${site.name}, every sensitivity run`}>
          <Sensitivity meta={meta} site={site} />
        </Fold>
        <Fold title="Sources and licences" hint="Where every input comes from">
          <Sources meta={meta} />
        </Fold>
      </div>
    </Section>
  );
}
