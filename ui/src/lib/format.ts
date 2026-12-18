// Number formatting. Every value shown comes from the API; nothing here computes a result
// beyond unit conversion.

const MINUS = "−";

/** Signed percentage change, e.g. "−8.6%", "+1.1%"; values that round to zero show "0.0%". */
export function pct(v: number | null | undefined, digits = 1): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return "n/a";
  const s = Math.abs(v).toFixed(digits);
  if (Number(s) === 0) return `${(0).toFixed(digits)}%`;
  return `${v < 0 ? MINUS : "+"}${s}%`;
}

/** Unsigned share, e.g. "97%". */
export function share(v: number | null | undefined, digits = 0): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return "n/a";
  return `${(v * 100).toFixed(digits)}%`;
}

/** A plain number with thousands separators. */
export function num(v: number | null | undefined, digits = 0): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return "n/a";
  const s = v.toLocaleString("en-US", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
  return s.replace(/^-/, MINUS);
}

/** A rate in percent without a sign, e.g. "0.30%". */
export function rate(v: number | null | undefined, digits = 2): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return "n/a";
  return `${v.toFixed(digits)}%`;
}

export function usd(v: number | null | undefined): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return "n/a";
  return `$${num(v)}`;
}

export function carbonPrice(v: number): string {
  return `$${num(v)}/t`;
}

const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

/** "Mon 15" for hour h of a week starting on `start` (YYYY-MM-DD, site-local midnight). */
export function dayLabel(start: string, hour: number): string {
  const [y, m, d] = start.split("-").map(Number) as [number, number, number];
  const date = new Date(Date.UTC(y, m - 1, d) + hour * 3600 * 1000);
  return `${DAYS[date.getUTCDay()]} ${date.getUTCDate()}`;
}

/** "Mon 15, 14:00" for hour h of the analysis week. */
export function hourLabel(start: string, hour: number): string {
  const hh = String(hour % 24).padStart(2, "0");
  return `${dayLabel(start, hour)}, ${hh}:00`;
}
