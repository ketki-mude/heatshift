# Progress

A short record of each phase: what was built, the assumptions it rests on, and what is
provisional. Decisions are in [decisions.md](decisions.md); limits in
[limitations.md](limitations.md). Results numbers live only in [RESULTS.md](../RESULTS.md) and the
README block, both generated.

## Phases 0–3 (before this log)

- **Phase 0:** repository, tooling, CI, decisions D1–D20.
- **Phase 1:** data pipeline (`make data`): ERA5 weather, tariffs, EIA grid carbon, water prices
  and stress, BurstGPT trace, placeholder GPU profile; all into DuckDB with `source` and
  `is_synthetic` columns.
- **Phase 2:** GPU profiler (`make profile`), built and tested without a GPU; not run (no GPU
  access, D41).
- **Phase 3:** engine: cooling model, workload, LP planner, five policies, 5-minute simulator,
  metrics (D41–D49). Review answers added D50–D53: air path chosen by cost each hour, the A2
  dew-point sensitivity, idle host power below busy (LBNL 2024), provisional cap results.

## Phase 4: benchmark (2026-12-18)

**Built**

- `config/benchmark.toml` and `heatshift.experiments.benchmark` (`make benchmark`): the standard
  grid (3 sites x 3 peak loads x 2 flexible shares x 3 placeholder exponents x 5 policies), 9
  sensitivity runs at the default point, and a carbon-price sweep ($0–300/t) for the dashboard's
  what-if control. About 45 s on a laptop.
- `results/summary.parquet`, `results/hourly.parquet`, `results/meta.json`, committed (D54).
- `heatshift.experiments.report` and `figures` (`make report`): RESULTS.md, the README results
  block and seven figures, all generated from `results/`. Sentences whose truth depends on the
  data (for example whether most of the saving needs power caps) are chosen by the data.
  Footers and labels come from the result flags.
- Tests: run construction, change columns, marker replacement, label flags, agreement between
  the generated text and the data, energy balance in the committed results.

**Assumptions**

- The default point (peak load 80%, 30% flexible, exponent 0.4, carbon price $0) is a choice,
  not a typical data center; the grid and sensitivity runs show how results move.
- A run counts as "overloaded" when even the baseline misses more than 0.01% of interactive
  tokens; service claims are made only for the other runs, and the overloaded ones are listed.

**Provisional**

- Every power-cap result (caps only, caps + timing, HeatShift) rests on the placeholder GPU
  profile. RESULTS.md computes, and states, how much of the energy saving needs caps. A measured
  profile may change the headline a lot.
- Batch labels are synthetic.
- All results assume a perfect forecast until Phase 5.

## Phase 5: forecasts and rolling-horizon planning (2026-12-18)

**Built**

- `heatshift.ingestion.weather_forecast`: archived ECMWF IFS day-ahead forecasts from Open-Meteo's
  Previous Runs API (lead 1–7 days, same sites and window), validated by `make data`. No weather
  model is trained (D55).
- `heatshift.engine.rolling`: the planner's LP over a 48 h window, built for HiGHS and tested
  equal to the full planner; re-planned every hour from the current state. The simulator now
  advances one hour at a time (`Stepper`); the Phase 4 results are reproduced exactly.
- `heatshift.forecasting`: traffic (LightGBM against a seasonal-naive baseline, five series),
  grid carbon (seasonal naive), weather lead-day rule and the planner's cost per IT kWh from
  forecasts. Prices come from the tariff.
- `heatshift.experiments.forecast_benchmark` (`make forecast`, about 30 s): four planning modes
  at the default point and carbon prices $0 and $190/t; `forecast_report` adds the Forecasts
  section and figure to RESULTS.md and one line to the README block.
- Tests (`tests/test_rolling.py`): LP equivalence, conservation and capacity with perfect and
  wrong forecasts, plan completeness, no forecast ever uses future data, the validator requires
  every lead day the planner reads.

**Assumptions**

- 48 h window, re-planned hourly; a 12 h margin for a forecast run to be published (D56).
- LightGBM settings fixed before any run, not tuned on the analysis week; trained on about seven
  weeks of the trace with synthetic batch labels.
- The forecast run covers the default point only; the Phase 4 grid stays perfect-forecast.

**Provisional**

- Everything Phase 4 lists (placeholder GPU curves, synthetic labels).
- The planner keeps no headroom for forecast error, so real forecasts cause some latency misses
  and let some policies save more energy than with a perfect forecast. A safety margin is an open
  question in decisions.md, left for review because it trades energy against misses.

## Phase 6: API and dashboard (2026-12-18)

**Built**

- `heatshift.api` (`make api`): read-only FastAPI over `results/` with `/api/meta`, `summary`,
  `default`, `carbon-sweep`, `whatif`, `hourly`, `sensitivity`, `forecast`; OpenAPI docs at
  `/api/docs`. Every response carries its rows' labels (D58).
- `ui/`: the dashboard (React, TypeScript, Vite, Tailwind, shadcn/ui-style Radix components,
  Recharts, TanStack Query): label banner, site filter and the carbon-price what-if control in one
  row, summary tiles, every policy against the baseline, carbon price sweep, the week hour by
  hour, the placeholder-exponent sweep, forecasts, sensitivity runs and sources. Light and dark
  palettes, a table view for every chart, tooltips, the view kept in the URL.
- `make dev` (API + hot-reload dashboard), `make demo` (one command: install, build, serve at
  http://127.0.0.1:8000), `make check` (everything CI runs), `make screenshots`.
- Docker images for the API and the dashboard; CI jobs for the dashboard (lint, format,
  typecheck, tests, build) and for both images (build + smoke test). Deploy configs and
  [deploy.md](deploy.md); nothing deployed.
- Tests: API serves rows unchanged, hourly sums equal the summaries, labels follow the flags
  (a measured profile drops PROVISIONAL), unsimulated prices and unknown sites are refused, CORS
  only for configured origins, no secrets in responses; dashboard formatting, axis, URL state,
  labels from the API, the what-if control and the page against a mocked API.

**Assumptions**

- The dashboard shows the default point of the benchmark; the full grid is in RESULTS.md and
  `/api/summary`.
- Hosting: API on Render or Cloud Run, dashboard on Vercel or Netlify (configs only).

**Provisional**

- Everything Phases 4 and 5 list; the dashboard labels it from the result flags.
- Not deployed; the Docker images are built only in CI (Docker does not run on the development
  machine).

## Phase 7: documentation and packaging (2026-12-18)

**Built**

- [architecture.md](architecture.md): the pipeline, packages, where numbers and labels come from,
  the API endpoints, the dashboard, tests and CI.
- README: full citations for the related work (venues and DOIs checked; three are preprints and
  say so; authors' initials given only where confirmed), dashboard screenshots, current status,
  roadmap and wording brought up to date.
- `make demo` checked end to end on a clean build (install, build the dashboard, serve both at
  http://127.0.0.1:8000). `uv build` produces a clean wheel and sdist.

**Left for the project owner**

- GPU profiling (`make profile`, docs/profiling.md) and the four open Phase 2 questions in
  decisions.md. Until then every power-cap result stays PROVISIONAL.
- Deployment (docs/deploy.md): accounts, then the API and the dashboard.
- Rotate the EIA and OpenEI API keys.

## Phase 7 review follow-up (2026-12-18)

- **Safety margin for traffic peaks (D63).** New `peak_margin` in config/forecast.toml and
  `rolling.with_peak_margin`; `make forecast` sweeps the margin with both traffic forecasts
  (`results/forecast_margin.parquet`). RESULTS.md, Forecasts, has a figure and a table of saving
  against latency misses, and states the smallest margin that brings misses to 0.00%. The
  values first asked for (0-15%) were not enough, so the sweep goes up to +300%; the default is
  +175%, at a large cost in saving. The API serves the margin and the dashboard mentions it.
- **Overloaded runs.** RESULTS.md, Service, lists each run in which the baseline misses (the
  "average utilisation 65%" sensitivity run at each site) with its load, flexible share, how far
  the busiest 5 minutes exceed the headroom at full power, and every policy's misses, with a
  generated explanation. Two new scenario outputs back it (D64).
- **Absolute water.** Every water percentage in RESULTS.md, and the README results table, shows
  litres per billion tokens beside it (D64).
- D60 approved; `httpx2` noted as a future upgrade (decisions.md, Open).
- Tests: the margin (non-negative, changes only the peak forecast, conservation and capacity
  with a margin), the headroom load at peak and doubled traffic, the margin rule, the sweep
  repeating the main run at the default, the overload table, the water formatting and the API
  margin.

## README rewrite (2026-12-18)

- README shortened to about 150 lines for a general reader, in a fixed order: tagline, status,
  dashboard screenshot, the idea in 30 seconds, generated results, how it works, what is real
  and simulated, how it was checked, quick start, structure, terms, limitations, related work.
- Moved, not deleted: the full reference list to [references.md](references.md); the detailed
  model diagram, the dashboard description and the dark-mode screenshot to
  [architecture.md](architecture.md). The data-source, status and limitation lists are merged
  into one table; details stay in data/README.md, method.md and limitations.md.
- Results generator: the overloaded runs are described in plain words (sites, load, flexible
  share and why) instead of by their run label, and a carbon range whose bounds give the same
  change shows one number.

## Story-first dashboard (2026-12-18)

- The dashboard is redesigned as one page for a general reader, after the owner's mock-up (D65):
  headline results, one day hour by hour with a play button, the three cities, planning
  together, try it yourself, and every earlier chart folded under "For experts".
- Claims on the page are worded from the served results (`ui/src/lib/story.ts`), with neutral
  fallbacks; tests cover each rule. Only simulated combinations can be picked.
- Checked in light and dark mode and at phone width (390 px); screenshots regenerated with
  `make screenshots`.

## README reordered (2026-12-18)

- README in the owner's order: problem, solution, real-life example, how it works (with the
  terms used), what makes HeatShift different, results (with what is real and simulated, how it
  was checked and the limitations), dashboard, technical architecture, installation, references
  and licence. The status note is dropped; the labels stay in the generated results block and
  the real/simulated table. The results block is unchanged.
- The README's dashboard screenshot is now the dark theme; docs/architecture.md also shows the
  whole page in the light theme (`make screenshots`).

## Static dashboard on GitHub Pages (2026-12-18)

- The dashboard runs with no backend (D66): `make ui-data` exports the API's responses to
  `ui/public/data/` (committed), and the dashboard reads them unless `VITE_API_URL` is set.
  `make benchmark`, `make forecast` and `make report` keep the files in step with `results/`;
  tests on both sides check the files and the names.
- `.github/workflows/pages.yml` checks the static data, builds with base path `/heatshift/` and
  publishes to GitHub Pages on every push to `main`. Needs Settings > Pages > Source: GitHub
  Actions, once.
- `make dev` and `make demo` still use the API. The nginx image now serves the static data by
  default. docs/deploy.md and the README make GitHub Pages the live demo; Render, Cloud Run,
  Vercel and Netlify are optional.
