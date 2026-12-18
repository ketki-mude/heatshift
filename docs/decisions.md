# Decisions log

Project decisions agreed during review. Newest decisions are added at the end.

## 2026-12-17: Phase 0 kickoff

| # | Topic | Decision |
| --- | --- | --- |
| D1 | Licence | Apache-2.0. |
| D2 | Tooling | `uv` manages the environment and `uv.lock`. Python >= 3.11; local dev on 3.12; CI tests 3.11 and 3.12. |
| D3 | Layout | One installable package in `src/heatshift/`; `ui/`, `tests/`, `data/`, `docs/`, `config/`, `results/` at the root. |
| D4 | Config | Model parameters in commented TOML files in `config/`, read with the built-in `tomllib`. |
| D5 | Honesty | Every input table carries `source` and `is_synthetic` columns. Results carry them forward, and chart, `RESULTS.md` and UI labels are generated from them. README numbers are written by a generator between markers. |
| D6 | Dependencies | Core: numpy, pandas, pyarrow, duckdb, cvxpy, highspy, lightgbm, fastapi, uvicorn, httpx, matplotlib, python-dotenv. Extras: `profile` (nvidia-ml-py), `notebook` (jupyter). Dev group: ruff, pytest. |
| D7 | Sites | Phoenix, Arizona (hot, dry); The Dalles, Oregon (mild); Singapore (hot, humid). |
| D8 | Week | 15–21 July 2024 for all sites. BurstGPT is aligned to this calendar week by weekday and hour of day. |
| D9 | GPU | Profile on an A100 80GB SXM on a full VM with root (e.g. Lambda); L40S as fallback. The placeholder profile uses the A100 80GB power-cap range and idle watts, and both are configurable. |
| D10 | Grid carbon | EIA-930 through the EIA API (`EIA_API_KEY`). Singapore: a documented annual average. |
| D11 | Prices | Default carbon price is $0, so "cost" matches a real electricity + water bill. A separate scenario and What-if control use the US EPA social cost of carbon (about $190 per tonne CO2; citation added with the config). Water price = local commercial water rate x WRI Aqueduct stress weight. |
| D12 | Batch labels | First inspect BurstGPT's columns. If it separates API requests from conversation requests, draw the batch share from API requests first and document this; otherwise label randomly with a fixed seed. Either way the labels are marked synthetic. |
| D13 | Demand charges | Left out of the planner objective for now; peak facility kW is still reported. Recorded as a future scenario. |
| D14 | Trace scaling | The request rate is scaled so average utilisation at full power hits the target (45%, 65%, 75%) on a 64-GPU cluster, one Qwen3-8B instance per GPU. |
| D15 | Horizon | The planner looks 24 hours past the end of the week so deadlines can be met; metrics count only work that arrives during the week. |

## 2026-12-17: Phase 0 review

| # | Topic | Decision |
| --- | --- | --- |
| D16 | vLLM install | vLLM stays out of `uv.lock`. Putting it in the `profile` extra grew the lock from 53 to 223 packages (torch included) and its version pins held back core packages on every platform (numpy 2.5 -> 2.4). On the GPU machine, vLLM runs from the official `vllm/vllm-openai` Docker image at a pinned version tag. |
| D17 | Load generation | The profiler must not need vLLM in our environment. Load comes either from vLLM's benchmark client run inside the vLLM container, or from a small httpx client in `heatshift.profiler`. Chosen in Phase 2. |
| D18 | Power caps | Set with `nvidia-smi` on the host (needs root), not from inside the container. The profiler always restores the original power limit. |
| D19 | System libraries | LightGBM's OpenMP runtime is installed explicitly: `brew install libomp` on macOS, `libgomp1` in CI on Ubuntu. |

## 2026-12-17: Phase 1 (data pipeline), for review

| # | Topic | Decision |
| --- | --- | --- |
| D20 | BurstGPT file | `BurstGPT_1.csv` from release v2.0 (first 2 months), pinned by SHA-256. Failed requests are kept and flagged, not dropped. |
| D21 | Trace weekday | Inferred, not assumed: the two consecutive weekday slots with the lowest median daily *conversation* count are Saturday and Sunday. Result: trace day 0 is a Wednesday. |
| D22 | Trace week | The latest full Monday–Sunday week with 24 h of trace after it is mapped onto 15–21 July 2024 (trace days 47–53). This rule does not look at volume. The whole trace then covers 29 May – 28 July 2024. |
| D23 | Data window | Weather, prices and carbon cover 27 May – 31 July 2024 (site-local dates), so the earlier weeks can be used for forecasting in Phase 5. |
| D24 | Weather model | Open-Meteo with a fixed `era5` model (not "best match", which can change over time). |
| D25 | US tariffs | Phoenix: APS E-35 (Extra Large General Service TOU, Primary), the largest-customer TOU tariff in force on 15 July 2024. The Dalles: Northern Wasco County PUD Schedule 300 from URDB (see open question). Energy charges only. |
| D26 | Singapore tariff | SP Group regulated High Tension Large tariff for Q3 2024 (peak 07:00–23:00), before GST, at 1.336 SGD/USD (IRS 2024 average). |
| D27 | EIA timestamps | API hours are hour-ending (verified against the bulk files) and are shifted to hour-start. |
| D28 | Carbon method | Generation-based intensity per balancing authority, using EIA FAQ 2023 emission factors (coal 2.31, gas 0.96, petroleum 2.46 lb/kWh). Storage and unknown types are excluded; imports are ignored. Singapore: 2024 grid emission factor of 0.402 kg/kWh, constant. |
| D29 | Water prices | Published 2024 volume charges before tax: Phoenix High Season + environmental + WQARF; The Dalles commercial; Singapore PUB non-domestic total. One price per site. |
| D30 | Placeholder GPU | A100 80GB SXM: 400 W maximum and 100 W minimum power limit (cited), idle 75 W (preprint measurement). Caps 150–400 W; 100 W is excluded because the power^0.4 rule is not credible that low. Starting values are rough estimates from datasheet bandwidth and compute specs. All rows are labelled PLACEHOLDER. |
| D31 | Secrets in logs | The EIA and OpenEI keys travel as URL parameters, so httpx request logging is silenced. A test checks that a key never reaches the logs. |

## Open

- **The Dalles electricity price.** The URDB entry for Northern Wasco County PUD Schedule 300
  dates from 2013 ($0.0341/kWh). The PUD's own schedule for bills after 1 May 2024 is
  $0.03780/kWh (~11% higher). Keep URDB, as the brief specifies, or enter the 2024 published rate
  by hand with its citation? The rate is flat, so this changes costs at The Dalles but not the
  timing incentives.
- **Singapore water-stress weight.** Aqueduct's sub-basin value is "Low", but that sub-basin is
  mostly in Malaysia and ignores imported water, NEWater and desalination; WRI gives Singapore no
  country score. Options: use the Aqueduct value as is (with the caveat), or set a documented
  override for Singapore. Decide before Phase 3, where the stress weight is applied.
- **"Other" generation.** EIA's `OTH` fuel type is counted as zero-carbon; it reaches about 15% of
  AZPS generation in some hours. Alternative: give it the natural-gas factor as an upper bound.
- **Power exponent.** The brief's throughput ~ power^0.4 is kept. Published A100 inference
  measurements fit about 0.2–0.35, so the placeholder exaggerates the throughput lost to capping.
- **Commit `results/summary.parquet`? (decide in Phase 4).** Leaning towards committing a small
  summary file so the README charts are reproducible without rerunning the benchmark.
