import { ApiError, dataUrl, HOURLY_POLICIES, safeName, staticPath } from "./api";
import type { Meta, Rows } from "./api";

const HOURLY = [...HOURLY_POLICIES];

afterEach(() => vi.unstubAllEnvs());

describe("static export paths (D66)", () => {
  it("maps each request the dashboard makes to its file", () => {
    expect(staticPath("/meta")).toBe("meta.json");
    expect(staticPath("/carbon-sweep")).toBe("carbon-sweep.json");
    expect(staticPath("/sensitivity")).toBe("sensitivity.json");
    expect(staticPath("/forecast")).toBe("forecast.json");
    expect(
      staticPath("/summary", { run_group: "grid", site_id: "phoenix", load: 1, batch_share: 0.55 }),
    ).toBe("grid/phoenix_1_0.55.json");
    expect(
      staticPath("/hourly", { run_id: "carbon_sweep:carbon_0:phoenix:peak0.8", policy: HOURLY }),
    ).toBe("hourly/carbon_sweep_carbon_0_phoenix_peak0.8.json");
  });

  it("refuses requests that were not exported instead of serving the wrong file", () => {
    expect(() => staticPath("/carbon-sweep", { site_id: "phoenix" })).toThrow(ApiError);
    expect(() => staticPath("/summary", { run_group: "sensitivity" })).toThrow(
      "Not in the static export",
    );
    expect(() => staticPath("/hourly", { run_id: "x", policy: ["cap_only"] })).toThrow(ApiError);
    expect(() => staticPath("/whatif", { site_id: "phoenix", carbon_price: 0 })).toThrow(ApiError);
  });

  it("reads the static files unless an API URL was given at build time", () => {
    expect(dataUrl("/meta")).toBe("/data/meta.json");
    vi.stubEnv("VITE_API_URL", "https://api.example.org/");
    expect(dataUrl("/hourly", { run_id: "a:b", policy: HOURLY })).toBe(
      "https://api.example.org/api/hourly?run_id=a%3Ab&policy=baseline&policy=joint",
    );
    vi.stubEnv("VITE_API_URL", "/"); // the API on the same origin (make dev, make demo)
    expect(dataUrl("/meta")).toBe("/api/meta");
  });
});

// The committed export (written by src/heatshift/api/export.py) must hold every file this
// client can ask for: this catches the Python and TypeScript naming drifting apart.
const files = Object.keys(import.meta.glob("../../public/data/**/*.json")).map((k) =>
  k.replace("../../public/data/", ""),
);
const read = import.meta.glob<unknown>(
  ["../../public/data/meta.json", "../../public/data/carbon-sweep.json"],
  { eager: true, import: "default" },
);

describe("the committed static export", () => {
  const meta = read["../../public/data/meta.json"] as Meta;
  const sweep = read["../../public/data/carbon-sweep.json"] as Rows;

  it("has a file for every grid point and carbon-sweep run the dashboard can open", () => {
    const wanted = [
      staticPath("/meta"),
      staticPath("/carbon-sweep"),
      staticPath("/sensitivity"),
      ...(meta.forecast_available ? [staticPath("/forecast")] : []),
      ...meta.grid.sites.flatMap((site_id) =>
        meta.grid.peak_loads.flatMap((load) =>
          meta.grid.batch_shares.map((batch_share) =>
            staticPath("/summary", { run_group: "grid", site_id, load, batch_share }),
          ),
        ),
      ),
      ...[...new Set(sweep.rows.map((r) => r.run_id))].map((run_id) =>
        staticPath("/hourly", { run_id, policy: HOURLY }),
      ),
    ];
    expect([...files].sort()).toEqual([...new Set(wanted)].sort());
  });

  it("carries the labels with the rows", () => {
    expect(meta.labels.length).toBeGreaterThan(0);
    expect(sweep.labels.map((l) => l.kind)).toContain("simulated");
    expect(safeName("a:b c")).toBe("a_b_c");
  });
});
