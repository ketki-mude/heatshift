import { useEffect, useState } from "react";
import type { Meta, Site, SummaryRow } from "@/lib/api";
import { useCarbonSweepAll, useGrid, useHourlyMany, useMeta } from "@/lib/queries";
import { pick, readSelection, writeSelection } from "@/lib/selection";
import { coolingShares, headline, type Pair, pairOf, simulated } from "@/lib/story";
import { Cities } from "./components/story/Cities";
import { DayStory } from "./components/story/DayStory";
import { Experts } from "./components/story/Experts";
import { PageFooter, SiteNav } from "./components/story/Frame";
import { Hero } from "./components/story/Hero";
import { Together } from "./components/story/Together";
import { TryIt } from "./components/story/TryIt";
import { Card, CardDescription, CardTitle } from "./components/ui/card";

function Problem({ title, message }: { title: string; message: string }) {
  return (
    <Card role="alert">
      <CardTitle>{title}</CardTitle>
      <CardDescription>{message}</CardDescription>
    </Card>
  );
}

export default function App() {
  const meta = useMeta();
  return (
    <div className="flex min-h-screen flex-col">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-30 focus:rounded-md focus:bg-surface focus:px-3 focus:py-2 focus:text-sm focus:text-ink focus:shadow"
      >
        Skip to content
      </a>
      <SiteNav />
      <main
        id="main"
        className="mx-auto flex w-full max-w-6xl flex-1 flex-col gap-16 px-4 py-10 md:px-8 md:py-14"
      >
        {meta.isPending && <p className="text-sm text-ink-2">Loading results…</p>}
        {meta.isError && (
          <Problem title="The results could not be loaded" message={meta.error.message} />
        )}
        {meta.data && <Story meta={meta.data} />}
      </main>
      <PageFooter labels={meta.data?.labels ?? []} />
    </div>
  );
}

/** Rows of one carbon price, grouped by site. */
function bySite(rows: SummaryRow[], price: number): Map<string, SummaryRow[]> {
  const out = new Map<string, SummaryRow[]>();
  for (const r of rows) {
    if (r.carbon_price_usd_per_t !== price) continue;
    out.set(r.site_id, [...(out.get(r.site_id) ?? []), r]);
  }
  return out;
}

function Story({ meta }: { meta: Meta }) {
  const siteOrder = meta.grid?.sites ?? meta.sites.map((s) => s.site_id);
  const sites = siteOrder
    .map((id) => meta.sites.find((s) => s.site_id === id))
    .filter((s): s is Site => s !== undefined);
  const prices = meta.carbon_sweep_prices;
  const defaultShare = meta.default.batch_share;
  const shares = meta.grid?.batch_shares?.length ? meta.grid.batch_shares : [defaultShare];
  const defaultPrice = prices.includes(0) ? 0 : (prices[0] ?? 0);

  // The view opens on the URL's selection when it was simulated, otherwise on the default.
  const [initial] = useState(() => {
    const s = readSelection();
    const share = pick(s.share, shares, defaultShare);
    const price = pick(s.carbon, prices, defaultPrice);
    return {
      site: pick(s.site, siteOrder, siteOrder[0] ?? ""),
      share,
      price: simulated(share, price, defaultShare, defaultPrice) ? price : defaultPrice,
    };
  });
  const [siteId, setSiteId] = useState(initial.site);
  const [share, setShare] = useState(initial.share);
  const [price, setPrice] = useState(initial.price);
  useEffect(() => writeSelection({ site: siteId, carbon: price, share }), [siteId, price, share]);

  // The story uses the default runs (default carbon price and flexible share) at every site.
  const sweep = useCarbonSweepAll();
  const sweepRows = sweep.data?.rows ?? [];
  const labels = sweep.data?.labels ?? meta.labels;
  const defaults = bySite(sweepRows, defaultPrice);
  const pairs = new Map<string, Pair>();
  for (const s of sites) {
    const p = pairOf(defaults.get(s.site_id));
    if (p) pairs.set(s.site_id, p);
  }
  const runOf = (id: string) => defaults.get(id)?.[0]?.run_id;
  const hourly = useHourlyMany(sites.map((s) => runOf(s.site_id)).filter((x) => x !== undefined));
  const cooling = new Map(
    sites.map((s) => {
      const run = runOf(s.site_id);
      const h = run ? hourly.get(run) : undefined;
      return [s.site_id, h ? coolingShares(h.rows) : []] as const;
    }),
  );

  // Try it yourself: the sweep (default share) or the flexible-share grid (default price).
  const otherShare = share !== defaultShare;
  const grid = useGrid(otherShare ? siteId : undefined, meta.default.peak_load, share);
  const tryRows = otherShare
    ? grid.data?.rows.filter(
        (r) =>
          r.site_id === siteId &&
          r.profile_id === meta.default.profile &&
          r.carbon_price_usd_per_t === defaultPrice,
      )
    : sweepRows.filter((r) => r.site_id === siteId && r.carbon_price_usd_per_t === price);

  const site = sites.find((s) => s.site_id === siteId);
  const siteRun = runOf(siteId);
  const siteHourly = siteRun ? hourly.get(siteRun) : undefined;

  if (sweep.isError) {
    return <Problem title="The results could not be loaded" message={sweep.error.message} />;
  }
  if (!sweep.data || !site) return <p className="text-sm text-ink-2">Loading results…</p>;

  return (
    <>
      <Hero
        meta={meta}
        sites={sites}
        siteId={siteId}
        onSite={setSiteId}
        pair={pairs.get(siteId)}
        headline={headline([...pairs.values()])}
        labels={labels}
      />
      {siteHourly ? (
        <DayStory
          key={siteId}
          meta={meta}
          site={site}
          rows={siteHourly.rows}
          labels={siteHourly.labels}
        />
      ) : (
        <p className="text-sm text-ink-2">Loading the hour-by-hour results…</p>
      )}
      <Cities sites={sites} siteId={siteId} onSite={setSiteId} pairs={pairs} cooling={cooling} />
      <Together meta={meta} site={site} rows={defaults.get(siteId) ?? []} labels={labels} />
      <TryIt
        site={site}
        shares={shares}
        prices={prices}
        defaultShare={defaultShare}
        defaultPrice={defaultPrice}
        share={share}
        price={price}
        onShare={setShare}
        onPrice={setPrice}
        rows={tryRows}
        labels={otherShare ? (grid.data?.labels ?? labels) : labels}
        fetching={otherShare && grid.isFetching}
      />
      <Experts
        meta={meta}
        site={site}
        price={otherShare ? defaultPrice : price}
        sweep={sweepRows.filter((r) => r.site_id === siteId)}
        labels={labels}
      />
    </>
  );
}
