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
| D12 | Batch labels | *Revised by D42.* First inspect BurstGPT's columns. If it separates API requests from conversation requests, draw the batch share from API requests first and document this; otherwise label randomly with a fixed seed. Either way the labels are marked synthetic. |
| D13 | Demand charges | Left out of the planner objective for now; peak facility kW is still reported. Recorded as a future scenario. |
| D14 | Trace scaling | *Revised by D43.* The request rate is scaled so average utilisation at full power hits the target (45%, 65%, 75%) on a 64-GPU cluster, one Qwen3-8B instance per GPU. |
| D15 | Horizon | The planner looks 24 hours past the end of the week so deadlines can be met; metrics count only work that arrives during the week. |

## 2026-12-17: Phase 0 review

| # | Topic | Decision |
| --- | --- | --- |
| D16 | vLLM install | vLLM stays out of `uv.lock`. Putting it in the `profile` extra grew the lock from 53 to 223 packages (torch included) and its version pins held back core packages on every platform (numpy 2.5 -> 2.4). On the GPU machine, vLLM runs from the official `vllm/vllm-openai` Docker image at a pinned version tag. |
| D17 | Load generation | The profiler must not need vLLM in our environment. Load comes either from vLLM's benchmark client run inside the vLLM container, or from a small httpx client in `heatshift.profiler`. Chosen in Phase 2: the httpx client (D36). |
| D18 | Power caps | Set with `nvidia-smi` on the host (needs root), not from inside the container. The profiler always restores the original power limit. |
| D19 | System libraries | LightGBM's OpenMP runtime is installed explicitly: `brew install libomp` on macOS, `libgomp1` in CI on Ubuntu. |

## 2026-12-17: Phase 1 (data pipeline), accepted in review

| # | Topic | Decision |
| --- | --- | --- |
| D20 | BurstGPT file | `BurstGPT_1.csv` from release v2.0 (first 2 months), pinned by SHA-256. Failed requests are kept and flagged, not dropped. |
| D21 | Trace weekday | Inferred, not assumed: the two consecutive weekday slots with the lowest median daily *conversation* count are Saturday and Sunday. Result: trace day 0 is a Wednesday. |
| D22 | Trace week | The latest full Monday–Sunday week with 24 h of trace after it is mapped onto 15–21 July 2024 (trace days 47–53). This rule does not look at volume. The whole trace then covers 29 May – 28 July 2024. |
| D23 | Data window | Weather, prices and carbon cover 27 May – 31 July 2024 (site-local dates), so the earlier weeks can be used for forecasting in Phase 5. |
| D24 | Weather model | Open-Meteo with a fixed `era5` model (not "best match", which can change over time). |
| D25 | US tariffs | Phoenix: APS E-35 (Extra Large General Service TOU, Primary), the largest-customer TOU tariff in force on 15 July 2024. The Dalles: Northern Wasco County PUD Schedule 300 (source changed by D32). Energy charges only. |
| D26 | Singapore tariff | SP Group regulated High Tension Large tariff for Q3 2024 (peak 07:00–23:00), before GST, at 1.336 SGD/USD (IRS 2024 average). |
| D27 | EIA timestamps | API hours are hour-ending (verified against the bulk files) and are shifted to hour-start. |
| D28 | Carbon method | Generation-based intensity per balancing authority, using EIA FAQ 2023 emission factors (coal 2.31, gas 0.96, petroleum 2.46 lb/kWh). Storage and unknown types are excluded; imports are ignored. Singapore: 2024 grid emission factor of 0.402 kg/kWh, constant. |
| D29 | Water prices | Published 2024 volume charges before tax: Phoenix High Season + environmental + WQARF; The Dalles commercial; Singapore PUB non-domestic total. One price per site. |
| D30 | Placeholder GPU | A100 80GB SXM: 400 W maximum and 100 W minimum power limit (cited), idle 75 W (preprint measurement). Caps 150–400 W; 100 W is excluded because the power^0.4 rule is not credible that low. Starting values are rough estimates from datasheet bandwidth and compute specs. All rows are labelled PLACEHOLDER. |
| D31 | Secrets in logs | The EIA and OpenEI keys travel as URL parameters, so httpx request logging is silenced. A test checks that a key never reaches the logs. |

## 2026-12-17: Phase 1 review

| # | Topic | Decision |
| --- | --- | --- |
| D32 | The Dalles price | **Deliberate deviation from the brief** (which takes US tariffs from OpenEI URDB). Use the utility's own 2024 rate: Northern Wasco County PUD Primary Service, Schedule 300, energy charge $0.03780/kWh "on all accounts billed after May 1, 2024" (rate schedule revised 5 Dec 2023, PDF page 12). The PUD's only URDB entries date from 2013; that entry (539fb7f0ec4f024bc1dc11c7, $0.0341/kWh) is kept in the docs for reference only. The rate is **flat** (no time-of-use periods): moving work between hours at The Dalles changes no energy price, but can still save cooling energy and water and change carbon. |
| D33 | Singapore water stress | Use WRI's country-level baseline water stress score for Singapore, **5.0 ("Extremely high (>80%)")**, not the sub-basin score. The sub-basin (`444055-SGP.3_1-2336`) is mostly southern Johor in Malaysia, and Aqueduct does not model inter-basin transfers, so it misses Singapore's imported water, NEWater and desalination. For a site, the sub-basin is normally the right level; Singapore is the documented exception. **Source correction:** Aqueduct 4.0 (2023) and 3.0 (2019) give Singapore NoData at country level (checked in the 4.0 rankings file: sheet `country_baseline`, every bws weighting -9999). The score therefore comes from the latest WRI country ranking that has one: Luo, Young & Reig (2015), *Aqueduct Projected Water Stress Country Rankings*, Table A2, "Country Water Stress Ranking for 2010 using Updated Aqueduct Global Maps 2.1": Singapore 5.00 (all sectors). This mixes Aqueduct versions (2.1 for Singapore, 4.0 sub-basins for the other sites). A sensitivity run uses the 4.0 sub-basin score ("Low", 0.0), kept in `sites.aqueduct_*`. |
| D34 | Carbon range | Grid carbon is a range. `kg_co2_per_kwh_low` counts EIA's "other" (`OTH`) as zero-carbon; `kg_co2_per_kwh_high` gives it the natural-gas factor. Both are reported, and **any carbon-saving claim uses the bound that gives the smaller saving**. What `OTH` is: EIA defines it only as "all other energy sources", also used to mask generation for confidentiality. In AZPS it is never negative, sits near 30 MWh at night and peaks at about 380 MWh at 19:00–20:00 local, just after solar falls. In 2024 no balancing authority reported storage separately in EIA-930; when AZPS switched to the new storage codes on 19 March 2025, its `OTH` fell to a flat ~30 MW and a battery series appeared (checked in EIA's 2025 Jan–Jun bulk file). So AZPS `OTH` in 2024 was mainly evening battery discharge on top of ~30 MW of steady other generation (an inference from EIA data; EIA does not state it). BPAT `OTH` is flat through the day (~140 MWh), which does not look like storage. |
| D35 | Power exponent | Keep throughput ~ power^0.4 as the placeholder default. It overstates the throughput lost to capping, so it understates capping savings: the conservative direction. Sensitivity variants at 0.2 and 0.3 are in the `gpu_profile` table (`profile_id` `placeholder_p0.2`, `placeholder_p0.3`; `is_default` marks 0.4), based on the exponents implied by Patel et al. (ASPLOS 2024) and Samsi et al. (arXiv 2310.03003). Real profiling (Phase 2) replaces all three. |

## 2026-12-17: Phase 2 (GPU profiler), proposed for review

| # | Topic | Decision |
| --- | --- | --- |
| D36 | Load generation | Resolves D17: a small closed-loop httpx client in `heatshift.profiler.loadgen`, not vLLM's benchmark client. It keeps exactly `batch size` requests in flight. It runs in the same process as the NVML sampler, so token timings and energy readings share one clock and one measurement window. It adds no second tool version to pin. Token counts come from vLLM's streamed `usage` (cumulative per chunk), not from counting chunks. |
| D37 | Workload | Each (cap, batch) point is run twice: `prefill` (1024 prompt tokens, 1 output token) for prefill throughput, and `mixed` (1024 prompt, 256 output) for decode throughput, TTFT, TPOT and power. Prompts are random token ids in [1256, 30000), fresh per request with a fixed seed; output length is forced (`min_tokens` = `max_tokens`, `ignore_eos`); prefix caching is off. Warm-up is discarded (prefill 5 s, mixed 15 s), then measured (20 s, 45 s). Caps run from highest to lowest; 30 s of idle power is recorded first. All values are in `config/profile.toml` and are assumptions, not measurements. |
| D38 | Power measurement | Average power = NVML total-energy-counter difference over the window / window length. Sampled power (`nvmlDeviceGetPowerUsage`, instantaneous on A100) is kept only as a cross-check. NVML is sampled every 100 ms for temperature, clocks, utilisation, the enforced limit and throttle reasons. vLLM's `/metrics` is polled every 0.5 s to cross-check the client's token counts. Only GPU board power is measured. |
| D39 | Server pin | `vllm/vllm-openai:v0.35.0`, pinned by digest (`sha256:626d4b15…`, in `config/profile.toml`). Models pinned by Hugging Face commit (Qwen3-8B `b968826d`, Nemotron Nano 9B v2 `6533e8de`; both ungated). The image needs NVIDIA driver ≥ 580 (CUDA 13.2.1), and `--check-only` checks it. Server: BF16, `--max-num-seqs 128`, `--max-model-len 4096`, `--gpu-memory-utilization 0.90`, prefix caching and access logging off. Nemotron adds `--trust-remote-code --mamba-ssm-cache-dtype float32` (brief, model card). vLLM's Nemotron recipe lists H100/H200/B200 as verified, not A100: hence the smoke sweep first. |
| D40 | Output and safety | Each run writes `profiler_runs/<run_id>/` (git-ignored) after every point: `summary`, `samples`, `requests`, `server_metrics` Parquet files and `metadata.json`, plus `gpu_profile.parquet` for complete runs. Measured rows have `is_synthetic = False`, `profile_id = measured_<run_id>`, `source = heatshift_profiler:<run_id>`. The power limit is restored on normal exit, errors, SIGINT, SIGTERM and SIGHUP; a state file plus `--restore` covers hard kills, and a new sweep will not start while that file exists. |

## 2026-12-17: Phase 3 (engine)

D42 and D43 were chosen by the project owner during Phase 3; the rest are proposed for review.
The method is written up in [method.md](method.md).

| # | Topic | Decision |
| --- | --- | --- |
| D41 | No GPU for now | Work continues on a Mac only; no GPU is rented. The placeholder profile (`placeholder_p0.4`) stays the default for the engine and for every result until a measured profile exists. The Phase 2 open questions below are deferred until then. Every result states that it rests on the placeholder (`gpu_profile_is_synthetic`). |
| D42 | Batch labels | **Revises D12.** "Burst-aware" labels: API requests first; within each 5-minute step, API requests in random order, and those whose running API-token total in their step is above a threshold common to all steps become batch, until the batch share of the week's tokens is reached (never above it). Conversation requests only if API requests cannot reach the share. The week and the lookahead are labelled separately; batch work arriving in the lookahead is dropped (it belongs to the next window). Reason: BurstGPT's API traffic comes in large bursts. Random labels left the bursts as interactive traffic, so even the baseline missed latency targets in the burst steps at every load level. Treating bursts of API calls as scripted bulk jobs is an assumption; the labels stay synthetic. The D12 rule is kept as `labelling = "random"`. |
| D43 | Load level | **Revises D14.** The trace is scaled so the week's busiest 5-minute step of interactive demand at full power uses 60%, 80% or 100% of the latency headroom (max interactive utilisation x capacity). The average utilisation that results is reported as an output. Reason: scaled to the brief's average utilisation (45/65/75%), the busiest steps need several times the fleet's capacity, so latency results would measure overload rather than policies. Consequence: average utilisation is well below the brief's targets. The brief's definition stays available as `load_basis = "average"`. |
| D44 | Cooling model | Air-side economiser + direct evaporative + chiller with cooling tower (brief), plus a `dry_cooler` facility type. Stull wet-bulb, Magnus dew point (WMO constants). Supply 25 °C and server temperature rise 11 K (ASSUMPTIONS). Outside air only up to a 17 °C dew point (ASHRAE A1 allowable maximum), and evaporation may not push supply air above it. Evaporative effectiveness 0.85, cycles of concentration 3 (also applied to the evaporative media, as the brief says). Chiller COP = 0.57 x Carnot between 12.8 °C chilled water and condenser water (wet-bulb + 3.9 K, or dry-bulb + 11.1 K), capped at 10; 0.57 reproduces the FEMP minimum chiller efficiency at AHRI rating conditions. Fans from 0.5 W/cfm; tower and dry-cooler auxiliaries from ACEEE 2026; UPS 95%. Outputs are per kWh of IT energy per hour, so the planner stays linear. Sources in `config/cooling.toml`. |
| D45 | Planner | One LP per policy (CVXPY + HiGHS) over the week + 24 h lookahead with a perfect forecast. Variables: interactive cap shares y[t, c], batch x[a, t, c] for cohorts a (arrival hours) inside their deadline window, late[a], capacity slack s[t]. Interactive headroom is sized from the busiest 5-minute step of each hour. Cost per kWh of IT energy = PUE x price + WUE x water price x stress weight + PUE x carbon x carbon price (high carbon bound). Penalties in USD per GPU-second at the highest cap (ASSUMPTIONS): headroom 1.0 > late 0.1 > delay 0.001 per hour; the delay penalty applies only to "run now" policies, so they use the same solver. |
| D46 | Policies | baseline: highest cap, run now. cap_only: any cap, run now. shift_only: highest cap, shift. joint: any cap, shift. stacked: shift_only's timing with cap_only's caps for each hour (batch work takes cap_only's batch cap mix weighted by work, or its interactive mix when cap_only ran no batch work that hour). Caps whose TTFT or TPOT break the targets never serve interactive traffic. |
| D47 | Simulator | 5-minute steps, fluid model. Interactive first (backlog carried if demand exceeds the fleet); latency misses = share of a step's demand above max interactive utilisation x capacity. Batch work uses the room left after the interactive headroom, earliest deadline first, at its planned cap; planned-late work is released at the deadline at the highest cap. IT energy = busy GPU-seconds x busy watts + idle GPU-seconds x idle watts. Metrics count the week's arrivals: all IT energy in week steps plus only the extra (busy minus idle) energy of the week's batch work in the lookahead. |
| D48 | Metrics and costs | `bill_usd` = electricity + water at local prices (what a bill shows); `weighted_cost_usd` adds the water-stress weight and the carbon price (what the planner minimises). Stress weight = 1 + Aqueduct score (0–5) (ASSUMPTION). Per-token figures divide by the week's arrived tokens, the same for every policy. Carbon at both bounds (D34). The EPA social cost of carbon ($190/t, 2023 report) stays a what-if price only: Executive Order 14154 (Jan 2025) withdrew the interagency estimates and OMB M-25-27 (May 2025) says there is no uniform federal estimate. |
| D49 | Servers and latency | Host power 267 W per GPU, from "GPU power constitutes on average 60% of server-level power" (Patel et al., ASPLOS 2024) at 400 W. The same host power busy or idle (ASSUMPTION: no published idle figure found), which is conservative. Latency targets from MLPerf Inference v5.1 Llama 3.1 8B Server: TTFT 2 s, TPOT 100 ms (p99), checked against the profile's medians; max interactive utilisation 0.85 (brief). |

### Sensitivity runs agreed so far (to implement in Phase 4)

- Singapore water stress: sub-basin score (0.0, "Low") instead of the country score (D33).
- GPU power exponent: 0.2 and 0.3 instead of 0.4 (D35). Part of the standard grid since D53.
- Grid carbon: every result at both bounds (D34); claims use the less favourable one.
- Carbon price: EPA social cost of carbon (D11).
- Proposed in Phase 3: random batch labels (D12 rule, D42); the brief's average-utilisation
  load levels (D43); the dry-cooler facility (D44).
- Phase 3 review: the A2 dew-point limit, 21 °C (D51); the `fixed_rule` air path (D50);
  idle host power at 20% and 100% of busy (D52).

### Phase 4 grid (as revised by D43)

3 sites x peak load 0.6 / 0.8 / 1.0 x batch share 30% / 55% x power exponent 0.2 / 0.3 / 0.4
(D53) x 5 policies, every point on the same traces and inputs.

## 2026-12-18: Phase 3 review answers

Chosen by the project owner when approving Phase 3.

| # | Topic | Decision |
| --- | --- | --- |
| D50 | Air path | **Revises D44.** Each hour the facility runs outside air (economiser plus as much direct evaporation as the limits allow) or recirculation (chiller only), whichever costs less at that hour's electricity price plus water x water price x stress weight, limited to what the facility has (no outside air above the dew-point limit; a dry-cooler site has no evaporation). Carbon is left out, so the choice is part of the facility, identical for every policy, and not a HeatShift knob. The Phase 3 rule (outside air whenever it lowers the chiller's load) stays as the `fixed_rule` sensitivity run. Within the outside-air path, maximum evaporation is always the cheaper setting (method.md section 4), so only the two paths are compared. |
| D51 | Dew-point limit | 17 °C (ASHRAE A1 allowable) stays the default; 21 °C (A2 allowable) is a sensitivity run. |
| D52 | Host idle power | **Revises D49.** Idle host power is 36% of busy host power (267 W -> 96 W per GPU): Shehabi et al., "2024 United States Data Center Energy Usage Report" (LBNL-2001637, p. 26): "conventional servers idle at 51% of their maximum power in 2014, dropping to 36% in 2023". ASSUMPTION: a whole-server ratio applied to the host part only (no DGX/HGX A100 host idle figure was found in Patel et al. 2024, Splitwise, TAPAS or NVIDIA's datasheet). Idle below busy is the conservative choice for power caps, because capped GPUs keep their hosts busy for longer. Sensitivity runs: 20% (the report's SPEC figure, "idle power fractions at 20-25% in recent years") and 100% (constant host power, the Phase 3 rule). |
| D53 | Provisional cap results | Every power-cap result is provisional until a measured GPU profile exists. Figures, RESULTS.md, the README and the UI say so, driven by the profile's `is_synthetic` flag (`cap_results_provisional` in the results). RESULTS.md states, from computed numbers, how much of the saving comes from the placeholder curves. The power-exponent sweep (0.2, 0.3, 0.4) is part of the standard benchmark, not only a sensitivity run. |
| D54 | Committed results | **Resolves the Phase 4 open question.** `results/summary.parquet`, `results/hourly.parquet` (grid and carbon sweep only), `results/meta.json` and `results/figures/` are committed (about 2 MB), so the report, the README, the API and the dashboard can be rebuilt and deployed without the API keys or the data pipeline. `make benchmark` regenerates them from the data; `make report` rebuilds the text and figures from them. `meta.json` keeps source URLs without their query strings. |
| D55 | Forecasts (Phase 5) | **Revises the brief.** No weather model is trained. Weather forecasts are real archived day-ahead forecasts from Open-Meteo's Previous Runs API (ECMWF IFS 0.25°, `previous_dayN` = issued 24 x N hours before the valid time), for the same sites and week. Electricity prices are known from the tariff (no forecast). Traffic: LightGBM against a seasonal-naive baseline; carbon: seasonal-naive baseline. The planner re-plans every hour (rolling horizon), and the results report how much of the perfect-forecast saving survives. |

## 2026-12-18: Phase 5 (forecasts)

| # | Topic | Decision |
| --- | --- | --- |
| D56 | Rolling-horizon details | The planner re-plans at the start of every hour over a 48 h window (the 24 h batch deadline + 24 h, so every cohort known or arriving in the next 24 h has its whole deadline inside the plan) and carries out only that hour. Weather: the archived run issued N = min(7, floor((L + 12) / 24) + 1) days before the valid hour; the 12 h margin for computing and publishing a run is an ASSUMPTION. The baseline needs no plan, so every mode shares one baseline run. Caps + timing (separate) combines the executed plans of the rolling caps-only and timing-only controllers, each on its own trajectory, as in Phase 3. LightGBM settings are fixed in `config/forecast.toml` before any run and not tuned on the analysis week; the traffic forecast is the same at every site because the trace is. The simulator now advances one hour at a time (`Stepper`); the full-week `simulate` is the same loop and reproduces the committed Phase 4 results exactly. |
| D57 | Forecast results committed | `results/forecast_summary.parquet`, `forecast_hourly.parquet` (default point) and `forecast_accuracy.parquet` are committed with the Phase 4 results (D54), so the report and the dashboard can show them without the data pipeline. `make forecast` regenerates them (needs `make data`). |

## 2026-12-18: Phase 6 (API and dashboard)

| # | Topic | Decision |
| --- | --- | --- |
| D58 | API | Read-only FastAPI over the committed results (D54, D57); it never simulates, so it needs no data and no API keys. Every response with result rows also carries the labels those rows need, chosen from their flags by one shared function (`experiments.common.result_labels`), the same one the figures use. CORS is off unless `HEATSHIFT_CORS_ORIGINS` lists origins. The API serves a built dashboard at `/` when one exists (`make demo`). |
| D59 | Carbon-price what-if | The dashboard's control moves only between the simulated sweep prices ($0-300/t, config/benchmark.toml); the API refuses other prices. Nothing is interpolated: each position is a full simulated week. |
| D60 | Dashboard packages | **Approved in review (2026-12-18).** The pre-approved stack (React, TypeScript, Vite, Tailwind CSS, shadcn/ui-style components on Radix, Recharts, TanStack Query, ESLint, Prettier, Vitest, React Testing Library) plus only the packages those tools need to work: `@radix-ui/react-slider`, `@radix-ui/react-toggle-group`, `clsx`, `tailwind-merge`, `class-variance-authority` (shadcn/ui's own dependencies), `react-is` (a Recharts peer), `@vitejs/plugin-react`, `@tailwindcss/vite`, `typescript-eslint`, `@eslint/js`, `eslint-plugin-react-hooks`, `eslint-plugin-react-refresh`, `globals`, `eslint-config-prettier`, `jsdom`, `@testing-library/dom`, `@testing-library/jest-dom`, `@testing-library/user-event`, `@types/react`, `@types/react-dom`, `@types/node`. No icon library (inline SVG instead of lucide-react). TypeScript stays on 6.0 because typescript-eslint supports TypeScript < 6.1. |
| D61 | Images and hosting | `docker/api.Dockerfile` (Python 3.12, uv, non-root) and `docker/ui.Dockerfile` (Node build, nginx), base images pinned by digest. CI builds and smoke-tests both and pushes nothing. Hosting configs for Render, Cloud Run, Vercel and Netlify are written but not used (docs/deploy.md). |
| D62 | Screenshots | README screenshots come from `make screenshots` (headless Chrome's own `--screenshot` flag against the built dashboard), so no browser-automation package is added. |

## 2026-12-18: Phase 7 review answers

| # | Topic | Decision |
| --- | --- | --- |
| D63 | Safety margin for traffic peaks | Resolves the open question on headroom for forecast error. With real traffic forecasts the planner keeps latency headroom for (1 + `peak_margin`) x the forecast busiest 5-minute step of each hour (`rolling.with_peak_margin`; `config/forecast.toml`). The perfect-forecast modes use no margin. Not tuned to one value: `make forecast` sweeps 0, 5, 10, 15, 25, 50, 75, 100, 125, 150, 175, 200, 250 and 300% with both traffic forecasts at the default point and carbon price $0 (`results/forecast_margin.parquet`; RESULTS.md, Forecasts, has the figure and table). Rule, fixed before the sweep: the default is the smallest swept margin at which every planned policy at every site misses the latency target for 0.00% of interactive tokens (< 0.005%) with the LightGBM traffic forecast; the report computes it and says whether the config matches. Outcome at the time of the decision (current numbers: RESULTS.md, Forecasts): 0-15%, the values first asked for, barely reduce LightGBM's misses, so the sweep was extended upwards; misses first reach 0.00% at **+175%**, which is the default. The cost is large: with LightGBM, HeatShift keeps roughly half of its perfect-forecast saving instead of nearly all of it. The seasonal-naive forecast needs a larger margin. Caveats: chosen in-sample (on the week it is evaluated on) and on the swept grid, so zero misses on another week are not guaranteed. A quantile (for example 90th-percentile) peak forecast was the other option; the multiplicative margin was simpler on the existing forecasts and is what was swept. |
| D64 | Overloaded runs and absolute water | RESULTS.md lists every run in which the baseline misses more than 0.01% (the three "average utilisation 65%" sensitivity runs, D14's load basis), with each policy's misses and two new per-run columns from `engine.scenario`: `peak_step_headroom_pct` (busiest 5-minute step of interactive demand at full power, as % of the latency headroom) and `steps_over_headroom_pct` (share of the week's steps above 100%). Every water percentage in RESULTS.md (and the README results table) now shows litres per billion tokens beside it, so a large percentage of a small baseline (The Dalles) can be read against the absolute amount. |

## 2026-12-18: Story-first dashboard

| # | Decision | Detail |
| --- | --- | --- |
| D65 | Dashboard layout | The dashboard becomes one story-first page for a general reader, following the owner's mock-up ("HeatShift story-first dashboard"): headline results, one day hour by hour, the cities, planning together, try it yourself, and every earlier chart folded under "For experts" (loaded when opened). No new package: system font instead of the mock-up's display face, native `<details>` for the folds, inline SVG. Where the mock-up's wording would claim more than the results show, the page words it from the data instead (`ui/src/lib/story.ts`): the headline and section headings are used only when the served results support them; the mock-up's "late jobs, set separately [X]%" panel shows the served late-job and slow-reply rates of both plans, because at the default point planning separately makes no job late; an hour is called "running" or "holding" work that can wait only when one plan has (almost) no GPUs on that work and the other has some; the day shown is a real day of the simulated week (the hottest by default), not an illustrative one; "Try it yourself" offers only simulated combinations (a carbon price at the default flexible share, the other flexible share at the default price). The mock-up's "a real A100" in the footer reads "a real GPU". |

## 2026-12-18: Static dashboard on GitHub Pages

| # | Decision | Detail |
| --- | --- | --- |
| D66 | Hosting the dashboard | The live demo is the dashboard as a static site on GitHub Pages (free, no backend), at https://ketki-mude.github.io/heatshift/. `src/heatshift/api/export.py` saves the API's response to each request the dashboard makes as a JSON file in `ui/public/data/`, byte for byte, so the static site shows the same numbers and labels as the API; nothing is recomputed. The files are committed (a few MB) rather than built in CI, so any static host and the nginx image work with `npm run build` alone; `make benchmark`, `make forecast` and `make report` rewrite them, a pytest test fails if they differ from `results/`, and the Pages workflow checks the same before it deploys. The dashboard reads the static files unless `VITE_API_URL` is set at build time (`/` means the API on the same origin, used by `make dev` and `make demo`); it refuses requests that were not exported instead of guessing a file. The base path comes from `HEATSHIFT_BASE_PATH` (`/heatshift/` on Pages, `/` elsewhere). The API is kept for local use; Render, Cloud Run, Vercel and Netlify stay optional. No new package (httpx's ASGI transport runs the API in-process). |

## Deviations from the brief

- **D32:** The Dalles' electricity price comes from the utility's own 2024 rate schedule, not
  OpenEI URDB, because URDB's only entries for the utility date from 2013.
- **D33:** Singapore's water-stress weight comes from an older Aqueduct version (2.1, country
  level) because Aqueduct 4.0 gives Singapore no country score and its sub-basin score does not
  describe Singapore's water supply.
- **D42:** Batch labels take API bursts first instead of a random draw of API requests.
- **D43:** Load levels are set by the busiest 5-minute step (share of the latency headroom)
  instead of average utilisation; the brief's definition is kept as an option.

## Open

- **Future upgrade: `httpx2` for the API tests.** Starlette warns that using `httpx` with its
  test client (`fastapi.testclient.TestClient`, used by `tests/test_api.py`) is deprecated and
  asks for the `httpx2` package. Left as is in review (2026-12-18): the tests pass and adding a
  package needs approval. Revisit when Starlette drops `httpx` support or the warning becomes an
  error.
- **How measured profiles enter the `gpu_profile` table (decide when a run exists).**
  Proposal: `make data` adds the `gpu_profile.parquet` of each chosen run from
  `profiler_runs/`. The measured Qwen3-8B profile becomes the default (`is_default`) and the
  placeholder exponents become sensitivity runs only.
- **Commit measured summaries? (decide when a run exists).** Leaning towards committing the
  small files of each final run (`metadata.json`, `summary.parquet`, `gpu_profile.parquet`,
  kilobytes) so results can be rebuilt without renting a GPU, and not the large raw files
  (`samples`, `requests`, `server_metrics`).
- **Measure the 100 W cap?** The placeholder leaves out 100 W because its formula is not
  credible that low (D30). A measurement there would be real data and adds about 9 minutes of
  measurement per model (`--caps` accepts it). Default grid: 150–400 W, matching the placeholder.
- **Nemotron `--max-num-seqs`.** Its model card suggests 64; the sweep needs 128 for batch
  128. Keep 128 unless the smoke sweep shows problems, then drop batch 128 for Nemotron.


