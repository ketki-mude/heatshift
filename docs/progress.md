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
