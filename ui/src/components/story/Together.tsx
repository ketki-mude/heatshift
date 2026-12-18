import type { Meta, PolicyId, ResultLabel, Site, SummaryRow } from "@/lib/api";
import { pct, rate } from "@/lib/format";
import { PLAIN_NAME, POLICY_COLOR, POLICY_HELP } from "@/lib/policies";
import { change, separateVsTogether, togetherTitle } from "@/lib/story";
import { cn } from "@/lib/utils";
import { Stamp } from "../LabelBanner";
import { Panel, Section } from "./Frame";

interface Props {
  meta: Meta;
  site: Site;
  rows: SummaryRow[];
  labels: ResultLabel[];
}

/** Each approach's electricity change at one site, as plain bars (the saving grows to the right). */
function Bars({ rows, policies }: { rows: SummaryRow[]; policies: PolicyId[] }) {
  const items = policies
    .map((p) => ({
      p,
      v: change(
        rows.find((r) => r.policy === p),
        "facility_kwh",
      ),
    }))
    .filter((d) => Number.isFinite(d.v))
    .sort((a, b) => a.v - b.v);
  const widest = Math.max(1e-9, ...items.map((d) => Math.abs(d.v)));
  return (
    <ul className="flex flex-col gap-4">
      {items.map(({ p, v }) => (
        <li key={p} className="flex flex-col gap-1.5" title={POLICY_HELP[p]}>
          <div className="flex items-baseline justify-between gap-3 text-sm">
            <span className={cn("text-ink", p === "joint" && "font-semibold")}>
              {PLAIN_NAME[p]}
            </span>
            <span className="font-semibold text-ink tabular">{pct(v)}</span>
          </div>
          <div className="h-2.5 w-full rounded-full bg-wash">
            <div
              className="h-full rounded-full"
              style={{
                width: `${v < 0 ? (Math.abs(v) / widest) * 100 : 0}%`,
                background: p === "joint" ? POLICY_COLOR.joint : POLICY_COLOR.baseline,
                opacity: p === "joint" ? 1 : 0.55,
              }}
            />
          </div>
        </li>
      ))}
    </ul>
  );
}

function Stat({ title, row, accent }: { title: string; row: SummaryRow; accent?: boolean }) {
  return (
    <div
      className={cn("flex flex-col gap-2 rounded-xl p-4", accent ? "bg-accent-wash" : "bg-wash")}
    >
      <p className={cn("text-xs font-semibold", accent ? "text-accent-ink" : "text-ink-2")}>
        {title}
      </p>
      <dl className="grid grid-cols-3 gap-2 text-sm">
        {(
          [
            ["Electricity", pct(change(row, "facility_kwh"))],
            ["Late jobs", rate(row.batch_late_pct)],
            ["Slow replies", rate(row.interactive_miss_pct)],
          ] as const
        ).map(([label, value]) => (
          <div key={label} className="flex flex-col">
            <dt className="text-xs text-ink-2">{label}</dt>
            <dd className="text-lg font-bold text-ink tabular">{value}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

/** Lowering GPU power and moving jobs, alone, combined afterwards, and planned together. */
export function Together({ meta, site, rows, labels }: Props) {
  const policies = meta.change_policies;
  const stacked = rows.find((r) => r.policy === "stacked");
  const joint = rows.find((r) => r.policy === "joint");
  return (
    <Section
      id="together"
      title={togetherTitle(rows, policies)}
      lead="Lowering GPU power and moving jobs in time each help on their own. HeatShift decides both in one plan."
    >
      <div className="grid gap-4 lg:grid-cols-2">
        <Panel className="flex flex-col gap-4">
          <h3 className="text-sm font-semibold text-ink">
            Electricity against a normal data center · {site.name}
          </h3>
          <Bars rows={rows} policies={policies} />
          <Stamp labels={labels} />
        </Panel>
        <Panel className="flex flex-col gap-4">
          <h3 className="text-sm font-semibold text-ink">Why plan both together?</h3>
          <ol className="list-decimal space-y-1.5 pl-5 text-sm text-ink">
            <li>Moving jobs on its own plans for GPUs at full speed.</li>
            <li>Lowering GPU power on its own plans for jobs running as they arrive.</li>
            <li>
              Combined afterwards, the two plans do not fit each other: savings are missed, and a
              moved job can run slower than its plan assumed.
            </li>
          </ol>
          {stacked && joint && (
            <>
              <div className="grid gap-3">
                <Stat title={PLAIN_NAME.stacked} row={stacked} />
                <Stat title={PLAIN_NAME.joint} row={joint} accent />
              </div>
              <p className="text-sm text-ink-2">{separateVsTogether(stacked, joint).join(" ")}</p>
            </>
          )}
        </Panel>
      </div>
    </Section>
  );
}
