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

## Open

- **Commit `results/summary.parquet`? (decide in Phase 4).** Leaning towards committing a small
  summary file so the README charts are reproducible without rerunning the benchmark.
