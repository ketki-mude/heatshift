import { useEffect, useState } from "react";
import type { Meta } from "@/lib/api";
import { carbonPrice } from "@/lib/format";
import {
  useCarbonSweep,
  useForecast,
  useGrid,
  useHourly,
  useMeta,
  useSensitivity,
  useWhatIf,
} from "@/lib/queries";
import { pick, readSelection, writeSelection } from "@/lib/selection";
import { CarbonPriceControl } from "./components/CarbonPriceControl";
import { CarbonSweepChart } from "./components/CarbonSweepChart";
import { ExponentChart } from "./components/ExponentChart";
import { ForecastPanel } from "./components/ForecastPanel";
import { KpiTiles } from "./components/KpiTiles";
import { LabelBanner } from "./components/LabelBanner";
import { PolicyChart } from "./components/PolicyChart";
import { SensitivityTable } from "./components/SensitivityTable";
import { SiteFilter } from "./components/SiteFilter";
import { Sources } from "./components/Sources";
import { ThemeToggle } from "./components/ThemeToggle";
import { WeekChart } from "./components/WeekChart";
import { Card, CardDescription, CardTitle } from "./components/ui/card";

const REPO = "https://github.com/ketki-mude/heatshift";

export default function App() {
  const meta = useMeta();
  return (
    <div className="mx-auto flex max-w-7xl flex-col gap-6 px-4 py-6 md:px-8">
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-ink">HeatShift</h1>
          <p className="mt-1 max-w-3xl text-sm text-ink-2">
            Heat-aware LLM inference: cap GPU power and shift flexible work to cool, cheap hours. A
            simulated inference cluster at three sites over one week, every policy run on the same
            traffic, weather, prices and grid carbon.
          </p>
        </div>
        <nav className="flex items-center gap-1">
          <a
            className="rounded-md px-2.5 py-1.5 text-sm text-ink-2 hover:bg-wash hover:text-ink"
            href={REPO}
          >
            Code and method
          </a>
          <ThemeToggle />
        </nav>
      </header>
      {meta.isPending && <p className="text-sm text-ink-2">Loading results…</p>}
      {meta.isError && (
        <Card role="alert">
          <CardTitle>The results could not be loaded</CardTitle>
          <CardDescription>{meta.error.message}</CardDescription>
        </Card>
      )}
      {meta.data && <Dashboard meta={meta.data} />}
    </div>
  );
}

function Dashboard({ meta }: { meta: Meta }) {
  const siteOrder = meta.grid?.sites ?? meta.sites.map((s) => s.site_id);
  const sites = siteOrder
    .map((id) => meta.sites.find((s) => s.site_id === id))
    .filter((s) => s !== undefined);
  const prices = meta.carbon_sweep_prices;
  const initial = readSelection();
  const [siteId, setSiteId] = useState(() => pick(initial.site, siteOrder, siteOrder[0] ?? ""));
  const [price, setPrice] = useState(() => pick(initial.carbon, prices, prices[0] ?? 0));
  useEffect(() => writeSelection({ site: siteId, carbon: price }), [siteId, price]);

  const site = meta.sites.find((s) => s.site_id === siteId);
  const whatif = useWhatIf(siteId, price);
  const sweep = useCarbonSweep(siteId);
  const hourly = useHourly(whatif.data?.run_id);
  const grid = useGrid(siteId, meta.default.peak_load, meta.default.batch_share);
  const sensitivity = useSensitivity();
  const forecast = useForecast(meta.forecast_available);

  return (
    <>
      <LabelBanner labels={meta.labels} />

      {/* Filters: one row, above everything they scope. */}
      <div className="sticky top-0 z-10 -mx-4 flex flex-wrap items-end gap-6 border-b border-border bg-page/95 px-4 py-3 backdrop-blur md:-mx-8 md:px-8">
        <SiteFilter sites={sites} value={siteId} onChange={setSiteId} />
        <CarbonPriceControl prices={prices} value={price} onChange={setPrice} />
      </div>

      <section aria-labelledby="kpi-title" className="flex flex-col gap-3">
        <div>
          <h2 id="kpi-title" className="text-base font-semibold text-ink">
            HeatShift against the baseline: {site?.name}, carbon price {carbonPrice(price)}
          </h2>
          <p className="text-sm text-ink-2">
            {site?.climate} climate. Busiest 5 minutes at {Math.round(meta.default.peak_load * 100)}
            % of safe capacity, {Math.round(meta.default.batch_share * 100)}% of the work flexible
            (default point of the benchmark).
          </p>
        </div>
        {whatif.isError && <p role="alert">{whatif.error.message}</p>}
        {whatif.data && <KpiTiles rows={whatif.data.rows} />}
      </section>

      <div className="grid gap-6 xl:grid-cols-2">
        {whatif.data && (
          <PolicyChart
            meta={meta}
            rows={whatif.data.rows}
            labels={whatif.data.labels}
            fetching={whatif.isPlaceholderData}
          />
        )}
        {sweep.data && (
          <CarbonSweepChart
            meta={meta}
            rows={sweep.data.rows}
            labels={sweep.data.labels}
            price={price}
            fetching={sweep.isPlaceholderData}
          />
        )}
      </div>

      {hourly.data && site && (
        <WeekChart
          meta={meta}
          rows={hourly.data.rows}
          labels={hourly.data.labels}
          siteName={site.name}
          fetching={hourly.isPlaceholderData}
        />
      )}

      <div className="grid gap-6 xl:grid-cols-2">
        {grid.data && (
          <ExponentChart
            meta={meta}
            rows={grid.data.rows}
            labels={grid.data.labels}
            fetching={grid.isPlaceholderData}
          />
        )}
        {forecast.data && (
          <ForecastPanel meta={meta} forecast={forecast.data} siteId={siteId} price={price} />
        )}
      </div>

      {sensitivity.data && (
        <SensitivityTable
          meta={meta}
          siteId={siteId}
          rows={sensitivity.data.rows}
          defaults={sensitivity.data.default}
          labels={sensitivity.data.labels}
        />
      )}

      <Sources meta={meta} />
    </>
  );
}
