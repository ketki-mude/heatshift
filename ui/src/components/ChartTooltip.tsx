import type { ReactNode } from "react";

interface Item {
  name?: string | number;
  value?: unknown;
  color?: string;
  stroke?: string;
  fill?: string;
  dataKey?: unknown;
}

interface Props {
  active?: boolean;
  payload?: readonly Item[];
  label?: string | number;
  title?: (label: string | number | undefined) => ReactNode;
  format: (value: number, item: Item) => string;
}

/** Tooltip: values lead, names follow, each keyed by a short stroke of its series colour. */
export function ChartTooltip({ active, payload, label, title, format }: Props) {
  if (!active || !payload || payload.length === 0) return null;
  return (
    <div className="rounded-lg border border-border bg-surface px-3 py-2 text-xs shadow-md">
      <div className="mb-1 text-ink-2">{title ? title(label) : label}</div>
      <ul className="flex flex-col gap-0.5">
        {payload.map((p, i) => {
          const colour = p.stroke ?? p.color ?? p.fill ?? "var(--ink-2)";
          const v = typeof p.value === "number" ? p.value : Number(p.value);
          return (
            <li key={`${String(p.dataKey)}-${i}`} className="flex items-center gap-2">
              <span
                aria-hidden="true"
                className="inline-block h-0.5 w-3 rounded"
                style={{ background: colour }}
              />
              <span className="font-semibold text-ink tabular">{format(v, p)}</span>
              <span className="text-ink-2">{p.name}</span>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
