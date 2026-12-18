import type { Meta } from "@/lib/api";

const REPO = "https://github.com/ketki-mude/heatshift";

/** Where every input comes from (meta.json, written by the benchmark from the sources table). */
export function Sources({ meta }: { meta: Meta }) {
  const seen = new Set<string>();
  const sources = meta.sources.filter((s) => {
    const key = s.title;
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
  return (
    <footer className="mt-4 border-t border-border pt-6 text-xs text-ink-2">
      <h2 className="mb-2 text-sm font-semibold text-ink">Sources</h2>
      <ul className="grid gap-1.5 md:grid-cols-2">
        {sources.map((s) => (
          <li key={`${s.dataset}-${s.source}`}>
            {s.url ? (
              <a className="text-ink underline underline-offset-2" href={s.url} rel="noreferrer">
                {s.title}
              </a>
            ) : (
              <span className="text-ink">{s.title}</span>
            )}
            {s.is_synthetic && <strong className="ml-1 text-ink">(placeholder)</strong>}
            {s.licence && <span>. {s.licence}</span>}
          </li>
        ))}
      </ul>
      <p className="mt-4">
        Method, decisions and limitations:{" "}
        <a
          className="text-ink underline underline-offset-2"
          href={`${REPO}/blob/main/docs/method.md`}
        >
          method
        </a>
        ,{" "}
        <a
          className="text-ink underline underline-offset-2"
          href={`${REPO}/blob/main/docs/decisions.md`}
        >
          decisions
        </a>
        ,{" "}
        <a
          className="text-ink underline underline-offset-2"
          href={`${REPO}/blob/main/docs/limitations.md`}
        >
          limitations
        </a>
        . Full results:{" "}
        <a className="text-ink underline underline-offset-2" href={`${REPO}/blob/main/RESULTS.md`}>
          RESULTS.md
        </a>
        .
      </p>
    </footer>
  );
}
