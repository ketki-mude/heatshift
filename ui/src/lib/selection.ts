// The dashboard's selection lives in the URL (?site=…&carbon=…) so a view can be shared.

export interface Selection {
  site?: string;
  carbon?: number;
}

export function readSelection(search: string = window.location.search): Selection {
  const q = new URLSearchParams(search);
  const carbon = q.get("carbon");
  return {
    site: q.get("site") ?? undefined,
    carbon:
      carbon !== null && carbon !== "" && Number.isFinite(Number(carbon))
        ? Number(carbon)
        : undefined,
  };
}

export function writeSelection(sel: Required<Selection>): void {
  const q = new URLSearchParams(window.location.search);
  q.set("site", sel.site);
  q.set("carbon", String(sel.carbon));
  window.history.replaceState(null, "", `${window.location.pathname}?${q.toString()}`);
}

/** A requested value if it is valid, otherwise the fallback. */
export function pick<T>(requested: T | undefined, valid: readonly T[], fallback: T): T {
  return requested !== undefined && valid.includes(requested) ? requested : fallback;
}
