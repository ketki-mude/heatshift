// The dashboard's selection lives in the URL (?site=…&carbon=…&share=…) so a view can be shared.

export interface Selection {
  site?: string;
  carbon?: number;
  /** Share of the work that can wait (batch share), e.g. 0.3. */
  share?: number;
}

function numberParam(q: URLSearchParams, key: string): number | undefined {
  const v = q.get(key);
  return v !== null && v !== "" && Number.isFinite(Number(v)) ? Number(v) : undefined;
}

export function readSelection(search: string = window.location.search): Selection {
  const q = new URLSearchParams(search);
  return {
    site: q.get("site") ?? undefined,
    carbon: numberParam(q, "carbon"),
    share: numberParam(q, "share"),
  };
}

export function writeSelection(sel: Required<Selection>): void {
  const q = new URLSearchParams(window.location.search);
  q.set("site", sel.site);
  q.set("carbon", String(sel.carbon));
  q.set("share", String(sel.share));
  window.history.replaceState(
    null,
    "",
    `${window.location.pathname}?${q.toString()}${window.location.hash}`,
  );
}

/** A requested value if it is valid, otherwise the fallback. */
export function pick<T>(requested: T | undefined, valid: readonly T[], fallback: T): T {
  return requested !== undefined && valid.includes(requested) ? requested : fallback;
}
