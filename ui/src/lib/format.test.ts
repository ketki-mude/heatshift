import { dayLabel, hourLabel, num, pct, rate, share } from "./format";

describe("pct", () => {
  it("signs changes with a true minus and a plus", () => {
    expect(pct(-8.64)).toBe("−8.6%");
    expect(pct(2.31)).toBe("+2.3%");
  });
  it("never shows a signed zero", () => {
    expect(pct(-0.04)).toBe("0.0%");
    expect(pct(0.04)).toBe("0.0%");
  });
  it("marks missing values", () => {
    expect(pct(null)).toBe("n/a");
    expect(pct(Number.NaN)).toBe("n/a");
  });
});

describe("other formats", () => {
  it("formats shares, rates and numbers", () => {
    expect(share(0.974)).toBe("97%");
    expect(rate(0.3)).toBe("0.30%");
    expect(num(12345.6)).toBe("12,346");
    expect(num(-3.25, 1)).toBe("−3.3");
  });
  it("labels hours of the analysis week from its start", () => {
    expect(dayLabel("2024-07-15", 0)).toBe("Mon 15");
    expect(dayLabel("2024-07-15", 24 * 6 + 23)).toBe("Sun 21");
    expect(hourLabel("2024-07-15", 38)).toBe("Tue 16, 14:00");
  });
});
