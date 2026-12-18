import { changeAxis } from "./axis";

describe("changeAxis", () => {
  it.each([[[-8.6, -5.6, -0.3, -7.1]], [[-0.4, 1.1, 2.7]], [[0, 0, 0]], [[-33, 12]]])(
    "covers %j with even ticks that include zero",
    (values) => {
      const { domain, ticks } = changeAxis(values);
      expect(domain[0]).toBeLessThanOrEqual(Math.min(0, ...values));
      expect(domain[1]).toBeGreaterThanOrEqual(Math.max(0, ...values));
      expect(ticks).toContain(0);
      const steps = ticks.slice(1).map((t, i) => t - (ticks[i] ?? 0));
      expect(new Set(steps.map((s) => s.toFixed(6))).size).toBe(1);
      expect(ticks[0]).toBe(domain[0]);
      expect(ticks[ticks.length - 1]).toBe(domain[1]);
    },
  );
});
