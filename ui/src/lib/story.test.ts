import type { SummaryRow } from "./api";
import {
  bestPolicy,
  carbonChange,
  clock,
  coolingShares,
  coolingWeek,
  type DayPoint,
  dayPoints,
  dayTitle,
  footerLine,
  HEADLINE,
  headline,
  hottestDay,
  hourAction,
  hourStory,
  lessMore,
  longDay,
  NEUTRAL_HEADLINE,
  separateVsTogether,
  simulated,
  togetherTitle,
  waitAction,
  weekRange,
} from "./story";
import { hourly, LABELS, summaryRows } from "../test/fixtures";

const row = (over: Partial<SummaryRow>) =>
  ({ ...summaryRows("alpha", 0)[4], ...over }) as SummaryRow;

const point = (over: Partial<DayPoint>): DayPoint => ({
  hour: 15,
  temp: 30,
  cooling: "chiller",
  base_kw: 20,
  hs_kw: 18,
  base_cap: 400,
  hs_cap: 400,
  base_wait_gpus: 0,
  hs_wait_gpus: 0,
  ...over,
});

describe("dates and times", () => {
  it("words the week, a day and an hour", () => {
    expect(weekRange("2024-07-15", 7)).toBe("15–21 July 2024");
    expect(weekRange("2024-07-29", 7)).toBe("29 July – 4 August 2024");
    expect(longDay("2024-07-15", 2)).toBe("Wednesday 17 July");
    expect([0, 3, 12, 15, 23].map(clock)).toEqual(["12 AM", "3 AM", "12 PM", "3 PM", "11 PM"]);
  });
});

describe("claims are checked against the data", () => {
  const base = row({ policy: "baseline", interactive_miss_pct: 0 });
  it("uses the headline only when it holds at every site", () => {
    expect(headline([{ base, hs: row({}) }])).toBe(HEADLINE);
    expect(headline([{ base, hs: row({ interactive_miss_pct: 0.5 }) }])).toBe(NEUTRAL_HEADLINE);
    expect(headline([{ base, hs: row({ water_l_vs_baseline_pct: 1 }) }])).toBe(NEUTRAL_HEADLINE);
    expect(headline([])).toBe(NEUTRAL_HEADLINE);
  });

  it("calls HeatShift the best approach only when it is strictly ahead", () => {
    const rows = summaryRows("alpha", 0);
    const policies = ["joint", "cap_only", "shift_only", "stacked"] as const;
    expect(bestPolicy(rows, [...policies])).toBe("joint");
    expect(togetherTitle(rows, [...policies])).toBe("Planning both together saves the most");
    const tie = rows.map((r) =>
      r.policy === "stacked" ? { ...r, facility_kwh_vs_baseline_pct: -10.01 } : r,
    );
    expect(bestPolicy(tie, [...policies])).toBeUndefined();
    expect(togetherTitle(tie, [...policies])).toBe("Which approach saves the most?");
  });

  it("words a change as less, more or about the same", () => {
    expect(lessMore(-8.44)).toBe("8.4% less");
    expect(lessMore(1.21)).toBe("1.2% more");
    expect(lessMore(-0.04)).toBe("about the same");
  });

  it("mentions late jobs only when planning separately makes more of them late", () => {
    const joint = row({ batch_late_pct: 0 });
    expect(separateVsTogether(row({ policy: "stacked", batch_late_pct: 0 }), joint)[1]).toBe(
      "Late jobs: 0.00% set separately, 0.00% together.",
    );
    expect(separateVsTogether(row({ policy: "stacked", batch_late_pct: 1.5 }), joint)[1]).toBe(
      "Set separately, 1.50% of the jobs that can wait finish late; together, 0.00%.",
    );
  });

  it("only says HeatShift runs or holds waiting work when the GPU counts make it clear", () => {
    expect(waitAction(point({ base_wait_gpus: 0, hs_wait_gpus: 20 }))).toBe("running");
    expect(waitAction(point({ base_wait_gpus: 10, hs_wait_gpus: 0 }))).toBe("holding");
    // Both busy: a power cap alone lengthens GPU time, so no claim is made.
    expect(waitAction(point({ base_wait_gpus: 10, hs_wait_gpus: 14 }))).toBeNull();
    expect(hourAction(point({}))).toBe("Same as a normal data center");
    expect(hourAction(point({ hs_cap: 150 }))).toBe("GPUs limited to 150 W");
    expect(hourAction(point({ hs_wait_gpus: 20, hs_cap: 150 }))).toBe(
      "Running jobs that can wait, GPUs at 150 W",
    );
  });

  it("titles the day by what happened in its hotter half", () => {
    const hot = (o: Partial<DayPoint>) => point({ temp: 35, ...o });
    const cool = (o: Partial<DayPoint>) => point({ temp: 15, hour: 3, ...o });
    expect(dayTitle([hot({ base_wait_gpus: 10 }), cool({ hs_wait_gpus: 20 })])).toBe(
      "Watch one day: HeatShift moves work away from the hottest hours",
    );
    expect(dayTitle([hot({}), cool({})])).toBe(
      "Watch one day: HeatShift draws less power in the hottest hours",
    );
    expect(dayTitle([hot({ hs_kw: 25 }), cool({})])).toBe("Watch one day, hour by hour");
  });
});

describe("served values, worded", () => {
  it("builds a day from the baseline and HeatShift hours of that day only", () => {
    const rows = hourly().rows;
    expect(hottestDay(rows, 7)).toBe(1);
    const day = dayPoints(rows, 1);
    expect(day).toHaveLength(24);
    expect(day[3]).toMatchObject({ hour: 3, base_wait_gpus: 0, hs_wait_gpus: 20, hs_cap: 200 });
  });

  it("tells one hour with its own numbers", () => {
    const s = hourStory(point({ base_wait_gpus: 0, hs_wait_gpus: 20, hs_cap: 150, hs_kw: 30 }));
    expect(s).toBe(
      "The chiller runs. HeatShift's servers draw 30.0 kW, a normal data center's 20.0 kW. HeatShift runs jobs that can wait now, on 20 GPUs. Its GPUs are limited to 150 W instead of 400 W.",
    );
  });

  it("shares the week's hours between cooling modes", () => {
    const shares = coolingShares(hourly().rows);
    expect(shares.reduce((s, x) => s + x.share, 0)).toBeCloseTo(1);
    expect(shares.map((s) => s.mode)).toEqual(["free", "chiller"]);
    expect(coolingWeek([{ mode: "chiller", share: 1 }])).toBe(
      "Every hour of the week was cooled by the chiller only.",
    );
    expect(
      coolingWeek([
        { mode: "free", share: 0.38 },
        { mode: "evaporative", share: 0.37 },
        { mode: "evaporative+chiller", share: 0.25 },
      ]),
    ).toBe(
      "Cooling over the week's hours: 38% outside air only, 37% evaporative cooling, 25% evaporative cooling plus the chiller.",
    );
  });

  it("shows one carbon number when both bounds print the same", () => {
    expect(carbonChange(row({}))).toBe("−2.0% to −4.0%");
    expect(
      carbonChange(
        row({ carbon_low_kg_vs_baseline_pct: -5.71, carbon_high_kg_vs_baseline_pct: -5.68 }),
      ),
    ).toBe("−5.7%");
  });

  it("words the footer from the labels the results carry", () => {
    expect(footerLine(LABELS)).toBe(
      "Simulated results · estimated GPU data until a real GPU is measured",
    );
    expect(footerLine(LABELS.slice(0, 1))).toBe("Simulated results");
  });

  it("allows only the combinations that were simulated", () => {
    expect(simulated(0.3, 50, 0.3, 0)).toBe(true);
    expect(simulated(0.55, 0, 0.3, 0)).toBe(true);
    expect(simulated(0.55, 50, 0.3, 0)).toBe(false);
  });
});
