# Architecture

How the code is organised, how data moves through it, and where each kind of result and label
comes from. The model itself (equations, parameters, assumptions) is in [method.md](method.md);
decisions in [decisions.md](decisions.md); limits in [limitations.md](limitations.md).

## The pipeline

```mermaid
flowchart LR
    subgraph offline["Offline (needs .env keys and the network)"]
        sources["Public sources<br/>EIA, OpenEI, Open-Meteo,<br/>BurstGPT, Azure, Aqueduct"]
        ingest["ingestion<br/>make data"]
        db[("data/heatshift.duckdb<br/>+ processed/*.parquet")]
        sources --> ingest --> db
    end

    subgraph sim["Simulation (local, no network)"]
        engine["engine<br/>workload, GPU, cooling,<br/>planner, policies, simulator"]
        fc["forecasting + engine.rolling<br/>hourly re-planning"]
        bench["experiments<br/>make benchmark, make forecast"]
        db --> engine --> bench
        db --> fc --> bench
    end

    subgraph committed["Committed results (D54, D57)"]
        results["results/*.parquet<br/>meta.json, figures/"]
        docs["RESULTS.md<br/>README results block"]
    end

    subgraph serve["Serving (no keys, no data)"]
        api["api<br/>read-only FastAPI"]
        ui["ui<br/>React dashboard"]
    end

    bench --> results
    results -->|"make report"| docs
    results --> api --> ui

    profiler["profiler<br/>make profile (GPU machine)"] -.->|"measured profile,<br/>not yet run"| db
```

Each stage writes files the next one reads, so a stage can be rerun alone:

| Stage | Command | Reads | Writes | Needs |
| --- | --- | --- | --- | --- |
| Ingestion | `make data` | public sources (cached in `data/raw/`) | `data/processed/*.parquet`, `data/heatshift.duckdb` | `.env` keys, network |
| GPU profiling | `make profile` | a vLLM server on an NVIDIA GPU | `profiler_runs/<run>/` | GPU (not run yet) |
| Benchmark | `make benchmark` | DuckDB, `config/*.toml` | `results/summary.parquet`, `hourly.parquet`, `meta.json`, figures, RESULTS.md, README block, `ui/public/data/` | `make data` |
| Forecast runs | `make forecast` | DuckDB, `config/forecast.toml` | `results/forecast_*.parquet` (including the peak-margin sweep, `forecast_margin.parquet`), RESULTS.md section | `make data` |
| Report only | `make report` | `results/` | figures, RESULTS.md, README block, `ui/public/data/` | nothing |
| Static data | `make ui-data` | `results/` (through the API code) | `ui/public/data/*.json` (committed) | nothing |
| API | `make api` | `results/` | JSON over HTTP | nothing |
| Dashboard | `make ui-build` (static), `make dev`, `make demo` (with the API) | `ui/public/data/` or the API | a web page; on GitHub Pages from every push to `main` | Node 22+ |

Because `results/` is committed, everything from `make report` down runs on a fresh clone with
no keys and no downloads.

## The model

What the simulation computes, from inputs to results (the code layout is below):

```mermaid
flowchart TB
    subgraph inputs["Real public data"]
        trace["AI request trace<br/>BurstGPT, one week"]
        profile["GPU profile<br/>speed and watts<br/>per power cap<br/>(placeholder for now)"]
        weather["Hourly weather<br/>temperature,<br/>humidity"]
        prices["Prices and carbon<br/>electricity, water,<br/>grid carbon"]
    end

    subgraph models["Models"]
        workload["Workload<br/>urgent and<br/>flexible work"]
        gpu["GPU and<br/>server model"]
        cooling["Cooling model<br/>cooling energy and<br/>water per kWh"]
        cost["Hourly cost<br/>of 1 kWh<br/>of computing"]
        forecast["Forecasts<br/>day-ahead weather,<br/>traffic, carbon"]
    end

    planner["Planner<br/>linear program:<br/>power caps and timing"]
    sim["Simulator<br/>5-minute steps"]
    metrics["Metrics<br/>energy, water,<br/>cost, carbon,<br/>service quality"]
    report["Report, API<br/>and dashboard"]

    trace --> workload
    profile --> gpu
    weather --> cooling
    cooling --> cost
    prices --> cost
    workload --> planner
    gpu --> planner
    cost --> planner
    forecast -.->|"re-plan<br/>every hour"| planner
    planner -->|"5 policies,<br/>same inputs"| sim
    sim --> metrics
    cooling -->|"hourly<br/>PUE, WUE"| metrics
    metrics --> report

    classDef data fill:#eef2f7,stroke:#8a9bb0,color:#1b1b1b
    classDef model fill:#e6f2e7,stroke:#6f9a70,color:#1b1b1b
    classDef core fill:#fdebcf,stroke:#c98a2b,color:#1b1b1b
    classDef out fill:#efe6f6,stroke:#8f6fab,color:#1b1b1b
    class trace,profile,weather,prices data
    class workload,gpu,cooling,cost,forecast model
    class planner,sim core
    class metrics,report out
    style inputs fill:#f7f8fa,stroke:#c3ccd6,color:#1b1b1b
    style models fill:#f7f9f7,stroke:#b9cdb9,color:#1b1b1b
```

## Packages (`src/heatshift/`)

| Package | Role | Main modules |
| --- | --- | --- |
| `ingestion` | Download, clean, validate and load every input; each table carries `source` and `is_synthetic` | `weather.py`, `weather_forecast.py`, `tariffs.py`, `carbon.py`, `traces.py`, `sites.py`, `gpu_profile.py`, `validate.py`, `database.py`, `common.py` (HTTP without logging URLs) |
| `profiler` | GPU power-cap x batch sweep against a pinned vLLM image; always restores the power limit | `run_profile.py`, `gpu.py`, `server.py`, `loadgen.py`, `results.py` |
| `engine` | One scenario: workload, GPU and server power, cooling, the LP planner, five policies, the 5-minute simulator, metrics | `scenario.py` (entry point), `planner.py`, `policies.py`, `simulator.py` (`Stepper`), `cooling.py`, `psychro.py`, `rolling.py` |
| `forecasting` | What the planner may know at each hour: traffic (LightGBM, seasonal naive), carbon (seasonal naive), archived weather forecasts | `traffic.py`, `site.py` |
| `experiments` | Runs the grid, sensitivity runs, carbon sweep and forecast modes; writes results, figures and the generated documents | `benchmark.py`, `forecast_benchmark.py`, `report.py`, `forecast_report.py`, `figures.py`, `common.py` |
| `api` | Serves `results/` read-only, with labels | `app.py`, `store.py` |

Parameters live in `config/*.toml`, each value with its source or marked ASSUMPTION
([config/README.md](../config/README.md)). Paths can be redirected with `HEATSHIFT_DATA_DIR`,
`HEATSHIFT_CONFIG_DIR` and `HEATSHIFT_RESULTS_DIR` (`paths.py`).

## One scenario

`engine.scenario.run(Scenario)` loads a site's hourly inputs from DuckDB, builds the workload from
the trace, runs the cooling model for every hour, and computes the planner's cost of one IT kWh
per hour. Each planned policy solves one linear program (CVXPY + HiGHS) over the week plus a 24 h
lookahead; the simulator then serves the real traffic in 5-minute steps under that plan, and the
metrics module totals energy, water, cost, carbon and service. All five policies see identical
inputs, and the facility's cooling choice each hour is the same for all of them (D50).

The rolling variant (`engine.rolling`) solves the same LP over a 48 h window every hour, with
forecasts in place of the true inputs, and advances the simulator one hour at a time
(`Stepper`). A test checks that the window LP equals the full planner on the same inputs.

## Where numbers and labels come from

- **Numbers:** only from `results/`, written by `make benchmark` and `make forecast`. RESULTS.md,
  the README block between the generated markers, the figures, the API and the dashboard all read
  those files (the dashboard through the API, or through the API's responses saved as static
  files in `ui/public/data/`). Data-dependent sentences ("most of the saving comes from ...") are chosen by code
  from the numbers.
- **Labels:** every result row carries `simulated`, `gpu_profile_is_synthetic`,
  `cap_results_provisional` and `batch_labels_are_synthetic`. `experiments.common.result_labels`
  turns the flags of the rows being shown into the SIMULATED / PROVISIONAL / synthetic-labels
  text; figures stamp it in their footers and the API attaches it to every response, so a
  measured GPU profile removes PROVISIONAL everywhere without editing any text.

## API

| Endpoint | Returns |
| --- | --- |
| `GET /api/health` | status and version |
| `GET /api/meta` | sites, policies, metrics, default point, simulated carbon prices, GPU profiles, sources, labels |
| `GET /api/summary` | result rows, filtered by `run_group`, `run_name`, `site_id`, `policy`, `profile_id`, `load`, `batch_share`, `carbon_price` |
| `GET /api/default` | the default point at every site |
| `GET /api/carbon-sweep` | every simulated carbon price for a site |
| `GET /api/whatif` | one site at one simulated carbon price (404 for any other price) |
| `GET /api/hourly` | hour-by-hour rows of one run (grid and carbon sweep) |
| `GET /api/sensitivity` | sensitivity runs and the default point |
| `GET /api/forecast` | forecast-mode results, share of the saving kept, forecast accuracy |

OpenAPI documentation is served at `/api/docs`.

### Static export (D66)

`make ui-data` (`src/heatshift/api/export.py`) saves the API's responses to every request the
dashboard makes as JSON files in `ui/public/data/`: `meta.json`, `carbon-sweep.json`,
`sensitivity.json`, `forecast.json`, one `grid/<site>_<load>_<share>.json` per grid point and
one `hourly/<run id>.json` per carbon-sweep run. Each file is the response body byte for byte,
labels included, requested in-process (no server). `make benchmark`, `make forecast` and
`make report` rewrite the files, which are committed; `tests/test_static_export.py` fails if they
differ from `results/`, and the Pages workflow checks the same before it deploys.

## Dashboard (`ui/`)

The dashboard is one page that tells the results as a story, for readers who are not experts,
with every detailed chart still one click away. From the top:

1. **Headline results** for the chosen site: electricity, cooling water (with litres), cost and
   slow chat replies against a normal data center, with the labels the results carry.
2. **Watch one day:** the hottest day of the simulated week by default (any day can be picked),
   outside temperature above and server power below, an hour slider with a play button, and the
   hottest and coolest hour explained in words.
3. **Cities:** the same week at each site, how it was cooled, and what HeatShift changed there.
4. **Planned together:** each approach's electricity change, and planning separately against
   planning together, with late jobs and slow replies.
5. **Try it yourself:** how much work can wait and a carbon price. Only combinations that were
   simulated can be picked; each is its own simulated week.
6. **For experts:** every chart and table of the detailed dashboard (every policy, carbon price,
   the week hour by hour, the placeholder GPU curves, forecasts, sensitivity runs, sources),
   folded away; each loads its data when opened.

![HeatShift dashboard in dark mode: Phoenix, with the four headline results, the labels they carry and one day hour by hour](images/dashboard-overview.png)

![HeatShift dashboard in light mode: The Dalles, the whole page with the expert sections folded](images/dashboard-full.png)

Every number comes from the API's responses: the static files by default, or the live API when
the build sets `VITE_API_URL`. Sentences that make a claim are chosen from the data in
`src/lib/story.ts` (tested in `story.test.ts`): the headline, the day's heading and "planning
both together saves the most" are used only when the served results support them, with neutral
wording otherwise; an hour is described as running or holding work that can wait only when the
GPU counts make it clear (a power cap alone also lengthens GPU time). The labels (simulated,
provisional, synthetic batch labels) and the footer line come from the API's labels.

React + TypeScript (Vite), Tailwind CSS with shadcn/ui-style components on Radix, Recharts and
TanStack Query (D60). `src/lib/api.ts` types the API and maps each request to its static file
(`staticPath`), refusing any request that was not exported; `src/lib/queries.ts` holds the query hooks
(results never go stale while the page is open); `src/components/story/` holds the page's
sections and `src/components/` the expert charts. The site, carbon price and flexible share are
kept in the URL. Colours are fixed per policy and per site in `src/index.css` (light and dark
steps of the same validated palette as the figures).

## Tests and CI

- `make check` runs what CI runs: ruff, pytest (Python 3.11 and 3.12 in CI), and the dashboard's
  ESLint, Prettier, TypeScript and Vitest checks. CI also builds and smoke-tests both Docker
  images (`.github/workflows/ci.yml`).
- Tests check rules, never which policy wins: conservation, capacity, energy balance, no
  forecast reading the future, labels following flags, the API serving rows unchanged.
- Tests marked `data` need `make data` and skip in CI; `gpu` tests need an NVIDIA GPU.

## Deployment

The live demo is the static dashboard on GitHub Pages, https://ketki-mude.github.io/heatshift/,
published by `.github/workflows/pages.yml` on every push to `main` (base path `/heatshift/` from
`HEATSHIFT_BASE_PATH`). Optional: Docker images in `docker/` and hosting configs for Render, Cloud
Run, Vercel and Netlify, with the steps in [deploy.md](deploy.md); nothing is deployed to them.
