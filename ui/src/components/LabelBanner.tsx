import type { ResultLabel } from "@/lib/api";
import { Badge } from "./ui/badge";

export function WarningIcon() {
  return (
    <svg aria-hidden="true" viewBox="0 0 16 16" className="size-3.5 shrink-0">
      <path d="M8 1.5 15 14H1L8 1.5Z" fill="var(--status-warning)" />
      <path d="M8 6v3.6M8 11.4v.1" stroke="#0b0b0b" strokeWidth="1.6" strokeLinecap="round" />
    </svg>
  );
}

/** The labels a set of results must carry, as served by the API (chosen from result flags). */
export function LabelBanner({ labels }: { labels: ResultLabel[] }) {
  if (labels.length === 0) return null;
  return (
    <ul aria-label="Result labels" className="flex flex-col gap-2">
      {labels.map((l) => (
        <li key={l.kind} className="flex items-start gap-2 text-sm text-ink">
          <Badge variant={l.kind === "provisional" ? "warning" : "default"}>
            {l.kind === "provisional" && <WarningIcon />}
            {l.short}
          </Badge>
          <span className="text-ink-2">{explain(l)}</span>
        </li>
      ))}
    </ul>
  );
}

function explain(l: ResultLabel): string {
  switch (l.kind) {
    case "simulated":
      return "Every number here comes from a simulation driven by real weather, prices, grid carbon and a real request trace. No real data center was measured.";
    case "provisional":
      return `Power-cap results rest on a placeholder GPU profile (${(l.profiles ?? []).join(", ")}), not on measurements. They will change once a measured profile exists.`;
    case "synthetic_labels":
      return "Which requests count as flexible (batch) work is assigned by a documented rule, not taken from the trace.";
    default:
      return l.text;
  }
}

/** One-line footer for a chart, from the labels of the rows it shows. */
export function Stamp({ labels }: { labels: ResultLabel[] }) {
  if (labels.length === 0) return null;
  return (
    <p className="flex items-start gap-1.5 text-xs text-ink-2">
      {labels.some((l) => l.kind === "provisional") && <WarningIcon />}
      <span>{labels.map((l) => l.text).join(" ")}</span>
    </p>
  );
}
