/** An axis in even steps that includes zero, with room for the value labels at the bar ends. */
export function changeAxis(values: number[]): { domain: [number, number]; ticks: number[] } {
  const extent = Math.max(1, ...values.map(Math.abs));
  const step = [1, 2, 5, 10, 20, 50, 100].find((s) => extent / s <= 4) ?? 100;
  const pad = extent * 0.3;
  const lo = Math.floor((Math.min(0, ...values) - pad) / step) * step;
  const hi = Math.ceil((Math.max(0, ...values) + pad / 2) / step) * step;
  const ticks: number[] = [];
  for (let v = lo; v <= hi + 1e-9; v += step) ticks.push(Math.round(v * 1e6) / 1e6);
  return { domain: [lo, hi], ticks };
}

/** Round, evenly spaced ticks covering [lo, hi] (steps of 1, 1.5, 2, 2.5, 3, 4, 5 × 10^n). */
export function niceTicks(
  lo: number,
  hi: number,
  count = 4,
): { domain: [number, number]; ticks: number[] } {
  const raw = Math.max(hi - lo, 1e-9) / Math.max(1, count - 1);
  const mag = 10 ** Math.floor(Math.log10(raw));
  // Whole-number steps whenever the range allows (no 27.5 °C ticks).
  const step = [1, 1.5, 2, 2.5, 3, 4, 5, 10]
    .map((m) => m * mag)
    .filter((st) => raw < 1 || Number.isInteger(st))
    .find((st) => st >= raw - 1e-12)!;
  const a = Math.floor(lo / step + 1e-9) * step;
  const b = Math.ceil(hi / step - 1e-9) * step;
  const ticks: number[] = [];
  for (let v = a; v <= b + step / 2; v += step) ticks.push(Math.round(v * 1e6) / 1e6);
  return { domain: [ticks[0] ?? a, ticks.at(-1) ?? b], ticks };
}
