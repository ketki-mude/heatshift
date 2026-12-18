import { useState, type ComponentProps, type ReactNode } from "react";
import type { ResultLabel } from "@/lib/api";
import { doc, REPO } from "@/lib/links";
import { footerLine } from "@/lib/story";
import { cn } from "@/lib/utils";
import { WarningIcon } from "../LabelBanner";
import { ThemeToggle } from "../ThemeToggle";
import { Badge } from "../ui/badge";

const NAV = [
  { href: "#how", label: "How it works" },
  { href: "#cities", label: "Cities" },
  { href: "#try", label: "Try it" },
  { href: "#experts", label: "For experts" },
] as const;

function Logo() {
  return (
    <svg aria-hidden="true" viewBox="0 0 24 24" className="size-6">
      <circle cx="12" cy="12" r="9.5" fill="none" stroke="var(--temp-line)" strokeWidth="2.2" />
      <path
        d="M12 6.5V12l3.5 2.5"
        fill="none"
        stroke="var(--ink)"
        strokeWidth="2.2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

/** The top bar: name, the page's sections, the code and the theme. */
export function SiteNav() {
  return (
    <header className="sticky top-0 z-20 border-b border-border bg-surface/90 backdrop-blur">
      <div className="mx-auto flex h-14 max-w-6xl items-center justify-between gap-4 px-4 md:px-8">
        <a href="#top" className="flex items-center gap-2 text-base font-bold text-ink">
          <Logo />
          HeatShift
        </a>
        <nav aria-label="Sections" className="flex items-center gap-1 text-sm">
          {NAV.map((n) => (
            <a
              key={n.href}
              href={n.href}
              className="hidden rounded-md px-2.5 py-1.5 text-ink-2 hover:bg-wash hover:text-ink md:block"
            >
              {n.label}
            </a>
          ))}
          <a
            href={REPO}
            className="rounded-md px-2.5 py-1.5 font-medium text-accent-ink hover:bg-wash"
          >
            Code on GitHub
          </a>
          <ThemeToggle />
        </nav>
      </div>
    </header>
  );
}

/** A page section with its heading and a short plain-language lead. */
export function Section({
  id,
  title,
  lead,
  children,
  className,
}: {
  id: string;
  title: ReactNode;
  lead?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section
      id={id}
      aria-labelledby={`${id}-title`}
      className={cn("flex flex-col gap-5", className)}
    >
      <div className="flex flex-col gap-2">
        <h2
          id={`${id}-title`}
          className="text-2xl font-bold tracking-tight text-ink text-balance md:text-3xl"
        >
          {title}
        </h2>
        {lead && <p className="max-w-2xl text-base text-ink-2">{lead}</p>}
      </div>
      {children}
    </section>
  );
}

/** A white panel. */
export function Panel({ className, ...props }: ComponentProps<"div">) {
  return (
    <div className={cn("rounded-2xl border border-border bg-surface p-5", className)} {...props} />
  );
}

/** The labels the results carry, one line: badge plus a few plain words each. */
export function LabelChips({ labels }: { labels: ResultLabel[] }) {
  if (labels.length === 0) return null;
  const words: Record<ResultLabel["kind"], string> = {
    simulated: "a simulated data center, not measurements",
    provisional: "GPU power figures are an estimate until a real GPU is measured",
    synthetic_labels: "which jobs can wait is set by a rule",
  };
  return (
    <ul aria-label="Result labels" className="flex flex-wrap gap-x-5 gap-y-2 text-xs text-ink-2">
      {labels.map((l) => (
        <li key={l.kind} className="flex items-center gap-1.5">
          <Badge variant={l.kind === "provisional" ? "warning" : "default"}>
            {l.kind === "provisional" && <WarningIcon />}
            {l.short}
          </Badge>
          {words[l.kind] ?? l.text}
        </li>
      ))}
    </ul>
  );
}

/** One folded section: the content mounts (and loads its data) only when opened. */
export function Fold({
  title,
  hint,
  children,
}: {
  title: string;
  hint?: string;
  children: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  return (
    <details
      className="group rounded-2xl border border-border bg-surface"
      onToggle={(e) => setOpen(e.currentTarget.open)}
    >
      <summary className="flex cursor-pointer items-center justify-between gap-4 rounded-2xl px-5 py-4 hover:bg-wash">
        <span className="flex flex-col">
          <span className="text-sm font-semibold text-ink">{title}</span>
          {hint && <span className="text-xs text-ink-2">{hint}</span>}
        </span>
        <svg
          aria-hidden="true"
          viewBox="0 0 16 16"
          className="size-4 shrink-0 text-ink-2 transition-transform group-open:rotate-180"
        >
          <path
            d="M4 6l4 4 4-4"
            fill="none"
            stroke="currentColor"
            strokeWidth="1.8"
            strokeLinecap="round"
          />
        </svg>
      </summary>
      {open && <div className="border-t border-border px-5 py-5">{children}</div>}
    </details>
  );
}

/** The page footer: what the results are, from their labels. */
export function PageFooter({ labels }: { labels: ResultLabel[] }) {
  return (
    <footer className="border-t border-border bg-surface">
      <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3 px-4 py-6 text-sm text-ink-2 md:px-8">
        <p>{footerLine(labels)}</p>
        <p className="flex gap-4">
          <a className="underline underline-offset-2 hover:text-ink" href={doc("RESULTS.md")}>
            All results
          </a>
          <a className="underline underline-offset-2 hover:text-ink" href={doc("docs/method.md")}>
            Code and method
          </a>
        </p>
      </div>
    </footer>
  );
}
