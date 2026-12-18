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
