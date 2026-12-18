# Config

All model parameters are TOML files in this folder (read with Python's built-in `tomllib`).
Each value has a comment that gives its source or marks it as an assumption.

| File | Contents | Used by |
| --- | --- | --- |
| `data.toml` | Data window, analysis week, download sources and pins | ingestion (Phase 1) |
| `sites.toml` | The three sites: location, time zone, grid region, tariff, water price and water stress | ingestion (Phase 1) |
| `gpu_placeholder.toml` | **PLACEHOLDER** GPU profile (not measured) | ingestion (Phase 1) |
| `profile.toml` | GPU profiler sweep: vLLM image pin, models, caps, batch sizes | profiler (Phase 2) |
| `cooling.toml` | Cooling model: psychrometrics, air, evaporative, chiller, auxiliaries, UPS | engine (Phase 3) |
| `simulation.toml` | Cluster, workload labels and load levels, latency targets, host power, planner penalties | engine (Phase 3) |
| `economics.toml` | Carbon price and scenarios, water-stress weight | engine (Phase 3) |
| `benchmark.toml` | Benchmark grid, default point, sensitivity runs, carbon-price sweep | experiments (Phase 4) |
| `forecast.toml` | Rolling window, weather publication margin, traffic models and LightGBM settings, forecast runs | forecasting, experiments (Phase 5) |

How the values are used: [docs/method.md](../docs/method.md).
