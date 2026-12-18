import type { Site } from "@/lib/api";
import { pct } from "@/lib/format";
import { siteColor } from "@/lib/policies";
import { change, coolingWeek, type Pair } from "@/lib/story";
import { cn } from "@/lib/utils";
import { Section } from "./Frame";

interface Props {
  sites: Site[];
  siteId: string;
  onSite: (id: string) => void;
  pairs: Map<string, Pair>;
  cooling: Map<string, { mode: string; share: number }[]>;
}

const sentenceCase = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

/** The same traffic and week at each site: how it was cooled and what HeatShift changed there. */
export function Cities({ sites, siteId, onSite, pairs, cooling }: Props) {
  return (
    <Section
      id="cities"
      title="Climate decides where the savings come from"
      lead="The same AI traffic, the same week, in very different places. Pick one to update the whole page."
    >
      <ul className="grid gap-4 md:grid-cols-3">
        {sites.map((s) => {
          const hs = pairs.get(s.site_id)?.hs;
          const selected = s.site_id === siteId;
          const shares = cooling.get(s.site_id) ?? [];
          return (
            <li
              key={s.site_id}
              className={cn(
                "relative flex flex-col gap-3 rounded-2xl border bg-surface p-5 transition-colors",
                selected
                  ? "border-accent-fill ring-1 ring-accent-fill"
                  : "border-border hover:border-ink-2",
              )}
            >
              <div className="flex flex-col gap-0.5">
                <h3 className="flex items-center gap-2 text-lg font-bold text-ink">
                  <span
                    aria-hidden="true"
                    className="inline-block size-2.5 rounded-full"
                    style={{ background: siteColor(s.site_id) }}
                  />
                  {/* The whole card is the button (stretched over it). */}
                  <button
                    type="button"
                    aria-pressed={selected}
                    onClick={() => onSite(s.site_id)}
                    className="text-left after:absolute after:inset-0 after:rounded-2xl after:content-['']"
                  >
                    {s.name}
                  </button>
                </h3>
                <p className="text-sm font-medium text-ink-2">{sentenceCase(s.climate)}</p>
              </div>
              <p className="text-sm text-ink">{shares.length ? coolingWeek(shares) : " "}</p>
              {hs && (
                <dl className="mt-auto flex flex-wrap gap-x-4 gap-y-1 text-sm">
                  {(
                    [
                      ["Electricity", "facility_kwh"],
                      ["Water", "water_l"],
                      ["Cost", "bill_usd"],
                    ] as const
                  ).map(([label, col]) => (
                    <div key={col} className="flex gap-1">
                      <dt className="text-ink-2">{label}</dt>
                      <dd className="font-semibold text-ink tabular">{pct(change(hs, col))}</dd>
                    </div>
                  ))}
                </dl>
              )}
            </li>
          );
        })}
      </ul>
    </Section>
  );
}
