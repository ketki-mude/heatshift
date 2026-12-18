import { useId } from "react";
import type { ResultLabel, Site, SummaryRow } from "@/lib/api";
import { num, pct, rate } from "@/lib/format";
import { carbonChange, change, pairOf, priceLabel, shareLabel, simulated } from "@/lib/story";
import { cn } from "@/lib/utils";
import { Stamp } from "../LabelBanner";
import { Choice } from "./Choice";
import { Panel, Section } from "./Frame";

interface Props {
  site: Site;
  shares: number[];
  prices: number[];
  defaultShare: number;
  defaultPrice: number;
  share: number;
  price: number;
  onShare: (s: number) => void;
  onPrice: (p: number) => void;
  rows: SummaryRow[] | undefined;
  labels: ResultLabel[];
  fetching: boolean;
}

/** Each option is its own simulated week: pick how much work can wait and a carbon price. */
export function TryIt(props: Props) {
  const { site, shares, prices, defaultShare, defaultPrice, share, price } = props;
  const shareId = useId();
  const priceId = useId();
  const pair = pairOf(props.rows);
  const isDefault = share === defaultShare && price === defaultPrice;
  const someDisabled =
    shares.some((s) => !simulated(s, price, defaultShare, defaultPrice)) ||
    prices.some((p) => !simulated(share, p, defaultShare, defaultPrice));
  const results = pair
    ? ([
        ["Electricity", pct(change(pair.hs, "facility_kwh"))],
        ["Water", pair.base.water_l > 0 ? pct(change(pair.hs, "water_l")) : "none used"],
        ["Carbon", carbonChange(pair.hs)],
        ["Cost", pct(change(pair.hs, "bill_usd"))],
      ] as const)
    : [];

  return (
    <Section
      id="try"
      title="Try it yourself"
      lead="Each option is its own simulated week, so nothing is guessed between them."
    >
      <Panel className="grid gap-6 lg:grid-cols-2">
        <div className="flex flex-col gap-5">
          <div className="flex flex-col gap-2">
            <span id={shareId} className="text-sm font-semibold text-ink">
              How much of the work can wait?
            </span>
            <Choice
              labelledBy={shareId}
              value={String(share)}
              onChange={(v) => props.onShare(Number(v))}
              options={shares.map((s) => ({
                value: String(s),
                label: shareLabel(s),
                disabled: !simulated(s, price, defaultShare, defaultPrice),
                title: simulated(s, price, defaultShare, defaultPrice)
                  ? undefined
                  : "Not simulated with a carbon price",
              }))}
            />
          </div>
          <div className="flex flex-col gap-2">
            <span id={priceId} className="text-sm font-semibold text-ink">
              Put a price on carbon?
            </span>
            <Choice
              labelledBy={priceId}
              value={String(price)}
              onChange={(v) => props.onPrice(Number(v))}
              options={prices.map((p) => ({
                value: String(p),
                label: priceLabel(p),
                disabled: !simulated(share, p, defaultShare, defaultPrice),
                title: simulated(share, p, defaultShare, defaultPrice)
                  ? undefined
                  : `Simulated only with ${shareLabel(defaultShare)} able to wait`,
              }))}
            />
            <p className="text-sm text-ink-2">
              A carbon price makes HeatShift prefer cleaner hours. It is not added to the bill.
            </p>
          </div>
          {someDisabled && (
            <p className="text-xs text-ink-2">
              Greyed-out options were not simulated together: a carbon price was simulated with{" "}
              {shareLabel(defaultShare)} able to wait.
            </p>
          )}
        </div>

        <div
          aria-live="polite"
          aria-busy={props.fetching}
          className={cn(
            "flex flex-col gap-4 rounded-xl bg-accent-wash p-5 transition-opacity",
            props.fetching && "opacity-60",
          )}
        >
          <p className="text-sm font-semibold text-accent-ink">
            {site.name} · {Math.round(share * 100)}% can wait ·{" "}
            {price === 0 ? "no carbon price" : `carbon at $${num(price)} per tonne`}
          </p>
          {pair ? (
            <>
              <dl className="grid grid-cols-2 gap-4">
                {results.map(([label, value]) => (
                  <div key={label} className="flex flex-col gap-0.5">
                    <dt className="text-xs text-ink-2">{label}</dt>
                    <dd className="text-2xl font-bold tracking-tight text-accent-ink">{value}</dd>
                  </div>
                ))}
              </dl>
              <p className="text-sm text-ink-2">
                Slow chat replies {rate(pair.hs.interactive_miss_pct)}, late jobs{" "}
                {rate(pair.hs.batch_late_pct)}.{" "}
                {isDefault
                  ? "Default setting. Change an option to see another simulated week."
                  : "Compared with a normal data center under the same settings."}
              </p>
              <Stamp labels={props.labels} />
            </>
          ) : (
            <p className="text-sm text-ink-2">Loading this simulated week…</p>
          )}
        </div>
      </Panel>
    </Section>
  );
}
