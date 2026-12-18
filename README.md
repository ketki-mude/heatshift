# HeatShift

Heat-aware AI inference: lower GPU power when cooling is expensive, and run flexible AI jobs in cooler, cheaper hours, without slowing down users.

**Live demo:** [ketki-mude.github.io/heatshift](https://ketki-mude.github.io/heatshift/), the dashboard as a static site.

## 1. Problem Statement

AI models run on powerful chips called GPUs. GPUs turn electricity into heat, and removing that heat takes more electricity and often water. How much depends on the hour:

- **Weather:** a hot afternoon needs chillers and water; a cool night can use outside air almost for free.
- **Electricity prices** change through the day.
- **Water** for cooling is scarce in some places.
- **Carbon** depends on how the grid's electricity is made at that hour.
- **Urgency:** some AI work needs an answer now; other work only needs to be ready by tomorrow.

Most systems ignore all of this and run every job at full power the moment it arrives.

## 2. Our Solution

HeatShift is a planner for an AI data center. It makes two decisions for every hour:

1. **When flexible jobs run.** Work a person is waiting for (a chat reply, a live translation) runs at once. Work with a deadline (summaries, reports, bulk processing) moves to cooler, cheaper hours and still finishes on time.
2. **How much power the GPUs may draw** (their power limit). Less power means less heat, but slower work.

It makes both decisions in one plan, with every deadline as a fixed rule, because a job that is both delayed and slowed down can miss its deadline.

To know which hours are better, HeatShift gives every hour a price: a cooling model turns the hour's weather into the cooling electricity and water each unit of computing needs, and local electricity and water prices (water weighted by how scarce it is) turn that into money. A carbon price can be added as a what-if.

## 3. Real-Life Example

Two AI tasks arrive at 2 PM on a hot summer afternoon, when cooling is working hardest and electricity may be expensive.

| Task | Traditional | HeatShift |
| --- | --- | --- |
| A customer asks a chatbot a question | Answered at once, GPUs at full power | Answered at once and within the response-time target, possibly at a lower power limit |
| A summary of thousands of conversations, due tomorrow morning | Runs at once, at full power, in the hottest hours | Waits for cooler, cheaper hours and finishes before the deadline |

## 4. How It Works

```mermaid
flowchart LR
    weather["Weather"] --> cooling["Cooling model"] --> cost["Hourly cost<br/>of computing"]
    prices["Electricity and<br/>water prices"] --> cost
    traffic["AI traffic"] --> planner["Planner"]
    curves["GPU curves"] --> planner
    cost --> planner
    planner --> sim["Simulator"] --> results["Results"]
```

- **Cooling model:** turns each hour's temperature and humidity into the cooling electricity and water needed per unit of computing. Cool, dry air cools the servers almost for free; hot air needs evaporative cooling (water) and a chiller; humid air leaves it all to the chiller.
- **Planner:** chooses power limits and timing for every hour at the lowest total cost (electricity, water weighted by local water scarcity and, as a what-if, a carbon price), while meeting every deadline and keeping spare capacity for traffic peaks.
- **Forecasts:** the main results let the planner know the week ahead exactly. A second run re-plans every hour with only what it could have known: archived weather forecasts, a traffic forecast and yesterday's grid carbon.
- **Evaluation:** five approaches on the same traffic and weather: the baseline (everything at once, full power), power limits only, timing only, both decided separately, and HeatShift (both together). Three sites with different climates (Phoenix, The Dalles in Oregon, Singapore), the same week, simulated in 5-minute steps. Measured: energy, cooling, water, bill, carbon (as a range), peak power, and service (missed response times, late jobs). A saving only counts if the service holds.

More: [method](docs/method.md), [all results](RESULTS.md).

### Terms used

| Term | Meaning |
| --- | --- |
| Token | A word or part of a word; AI models read and write text in tokens. |
| Power cap / power limit | A limit on how many watts a GPU may draw. |
| Urgent / flexible work | Requests a person is waiting for (chat, live translation), versus bulk jobs with a deadline, such as summaries and reports (24 hours here). Also called interactive and batch. |
| Response-time targets | First token within 2 seconds, then at most 0.1 seconds per token (MLPerf Inference benchmark). |
| PUE | Power usage effectiveness: total facility energy ÷ computing energy. 1.0 would mean no cooling or losses. |
| WUE | Water usage effectiveness: litres of water per kWh of computing energy. |
| Linear program | A standard optimisation method that finds the lowest-cost plan that satisfies all the rules. |
| Baseline | The traditional approach: every job runs as soon as it arrives, with GPUs at full power. |
| Carbon range | Grid carbon per kWh is uncertain, so carbon is shown as a low and a high bound; claims use the less favourable end. |
| Safe capacity / headroom | The share of GPU capacity urgent work may use so responses stay fast; the rest is spare for bursts. |

## 5. What Makes HeatShift Different

| | Traditional | HeatShift |
| --- | --- | --- |
| When work runs | As soon as it arrives | Urgent work at once; flexible work planned before its deadline |
| GPU power | Always full | Chosen every hour, together with timing |
| Weather and cooling | Ignored | Turned into an hourly cooling cost |
| Electricity prices | Ignored | Part of the hourly cost |
| Water | Ignored | Part of the hourly cost, weighted by local water scarcity |
| Carbon | Ignored | Always reported; steers the plan when a carbon price is set |

- **Power and timing in one plan.** The evaluation also runs both decisions made separately and then combined, so the results show what deciding them together adds.
- **Water counts, not only electricity,** weighted by how scarce water is where the data center stands, and reported in litres as well as percentages.
- **The climate matters.** The same traffic and week are simulated in three very different climates, hour by hour.
- **Honest by construction.** Every result in this README is written by a script, not typed by hand. Results that rest on placeholder GPU data or on assumed flexible jobs are labelled as such in tables, charts and the dashboard.

None of these ideas is new on its own: HeatShift combines published work (see [References](#10-references-and-license)).

## 6. Results

<!-- RESULTS:START (generated by `make benchmark`; do not edit by hand) -->

> **SIMULATED.** Every result below comes from a simulation driven by real weather, prices, grid carbon and an LLM traffic trace. None is a measurement of a real data center.
>
> **PROVISIONAL: power-cap results.** How fast a GPU runs at each power cap comes from a placeholder profile (`placeholder_p0.4`: PLACEHOLDER: throughput ~ power^0.4, anchors estimated from A100 specs (not measured)), not from measurements. Every result that involves power caps (caps only, caps + timing, HeatShift) is provisional until a measured GPU profile replaces it.
>
> **Synthetic flexibility.** Which requests are flexible (batch) is an assumption: the traffic trace does not say.

HeatShift (power and timing planned together) against running everything at full power as it arrives, over one week of July 2024. Default setting: the busiest 5 minutes use 80% of the safe capacity and 30% of the work can wait up to 24 hours.

| Site | Energy | Water (litres per billion tokens) | Bill | Carbon (range) | Peak power |
| --- | ---: | ---: | ---: | ---: | ---: |
| Phoenix, Arizona | -8.6% | -10.1% (156 → 140) | -9.3% | -7.3% to -7.4% | -32.7% |
| The Dalles, Oregon | -8.4% | -21.1% (68 → 54) | -8.7% | -5.7% | -32.6% |
| Singapore | -8.4% | -8.4% (163 → 149) | -10.9% | -8.4% | -32.7% |

- **Where the saving comes from.** Moving work in time alone keeps 0% to 5% of the energy saving; the rest comes from power caps, and so from the placeholder GPU curves.
- **Service.** In the 97 runs where full power keeps up with demand, with HeatShift no urgent work missed its response-time target and no flexible work finished late (to two decimals). In 3 runs the fleet is overloaded for every approach, the baseline included: at all 3 sites with 30% flexible work, when the load is set by average GPU use (65% at full power) instead of by the busiest 5 minutes. The traffic is bursty, so the busiest 5 minutes then need 319% of the safe capacity even at full power.
- **Carbon.** With no carbon price (the default), timing alone **raises** carbon (high bound) at Phoenix, Arizona +1.1%, The Dalles, Oregon +2.7%: the hours that are cheapest to run in are not the cleanest there.
- **Real forecasts.** Re-planned every hour with real day-ahead weather forecasts and a machine-learned traffic forecast, and with +175% spare capacity kept for traffic peaks the forecast misses, HeatShift keeps 50% to 51% of the energy saving and no urgent work misses its response-time target (to two decimals).

![Change against the baseline](results/figures/savings_default.png)

All results, sensitivity runs and charts: [RESULTS.md](RESULTS.md).

<!-- RESULTS:END -->

### What's real and what's simulated

| Part | Status | Source |
| --- | --- | --- |
| AI requests | Real public data, one week | BurstGPT trace; Azure LLM inference trace for token sizes |
| Weather | Real public data | Open-Meteo (ERA5); archived ECMWF forecasts for the forecast run |
| Electricity prices | Real public data | Utility rate schedules (OpenEI, the utilities, SP Group) |
| Grid carbon | Real public data, shown as a range | EIA-930 (US sites); published grid emission factor (Singapore) |
| Water prices and scarcity | Real public data | Local water utilities; WRI Aqueduct |
| GPU speed and power at each power limit | **Placeholder** estimate; results that use it are **provisional** | Estimated from NVIDIA A100 specifications; to be measured with the [profiler](docs/profiling.md) |
| Which jobs are flexible | **Assumed**, by a documented rule | The trace does not say ([decisions](docs/decisions.md)) |
| Cooling system | Simplified model | Published equipment and weather formulas ([method](docs/method.md)) |
| Data center and results | **Simulated**, not measured | Written by `make benchmark` and `make forecast` |

Every source, with its licence: [data/README.md](data/README.md).

### How we checked it

- **Automated checks** on every push: no work is created or lost, GPUs are never more than fully busy, energy adds up every hour, the baseline really runs at full power, the cooling physics behave, and formulas reproduce published reference values ([method, section 10](docs/method.md#10-what-the-tests-check)). The checks test rules, never which approach wins.
- **Comparison with published figures:** the cooling model's PUE and WUE sit next to figures from Google, Meta, Microsoft and Lawrence Berkeley National Laboratory, with the differences explained ([method, section 9](docs/method.md#9-sanity-check-against-published-figures)).
- **Every input has a source:** each parameter in [config/](config/) cites where it comes from or is marked as an assumption; decisions are logged in [docs/decisions.md](docs/decisions.md).
- **Honest labels:** every result is marked simulated, and results that rest on the placeholder GPU curves or the assumed flexible jobs say so in tables, charts and the dashboard. No result is typed by hand.

### Limitations

- The main results assume the planner knows the week ahead exactly. With real forecasts it needs a large safety margin for traffic peaks, chosen on the same week it is tested on, and that margin costs a large part of the saving (see the results above).
- Savings from power limits rest on placeholder GPU curves until a real GPU is measured.
- One week, three sites and one traffic trace: results may differ for other hardware, places, seasons and workloads.
- Nothing has been validated in a real data center.

More in [docs/limitations.md](docs/limitations.md).

## 7. Dashboard

![HeatShift dashboard in dark mode: Phoenix, with the four headline results, the labels they carry and one day hour by hour](docs/images/dashboard-overview.png)

The dashboard tells the results as one page, for readers who are not experts:

- **Headline results** for the chosen site: electricity, cooling water, cost and slow chat replies against a normal data center.
- **Watch one day:** outside temperature and server power hour by hour, with a play button, and the hottest and coolest hour explained in words.
- **Cities:** how each site was cooled over the week and what HeatShift changed there.
- **Planning together:** each approach's electricity change, and planning separately against planning together.
- **Try it yourself:** how much work can wait and a carbon price; only combinations that were simulated can be picked.
- **For experts:** every detailed chart and table, folded away.

**Open it at [ketki-mude.github.io/heatshift](https://ketki-mude.github.io/heatshift/).** It is a static site on GitHub Pages with no backend: it reads the committed results, exported as JSON files that are exactly what the API would return. Every number comes from those results, and every label (simulated, provisional, assumed flexible jobs) comes with the results it describes. To run it locally with the API, use `make demo` (see [Installation](#9-installation)). More: [docs/architecture.md](docs/architecture.md#dashboard-ui).

## 8. Technical Architecture

```mermaid
flowchart LR
    sources["Public data<br/>weather, prices, carbon,<br/>water, AI traffic"] --> ingest["Ingestion<br/>make data"]
    ingest --> engine["Engine<br/>planner + simulator"]
    engine --> results["Results files<br/>(committed)"]
    results --> report["RESULTS.md and<br/>this README"]
    results --> api["API"] --> ui["Dashboard"]
    results --> static["Static JSON<br/>make ui-data"] --> ui
```

| Part | What it does | Code |
| --- | --- | --- |
| Workload | Takes a week of real AI traffic, marks part of it as flexible, and scales it to a 64-GPU cluster | [workload.py](src/heatshift/engine/workload.py) |
| GPU model | For each power cap: how fast a GPU works and how many watts its server draws | [gpu.py](src/heatshift/engine/gpu.py), [profiler/](src/heatshift/profiler/) |
| Cooling model | From outside air: which cooling runs (outside air, evaporation, chiller), and the cooling energy and water per kWh | [cooling.py](src/heatshift/engine/cooling.py) |
| Planner | Chooses power caps and timing per hour at the lowest cost, within deadlines and response-time limits | [planner.py](src/heatshift/engine/planner.py) |
| Simulator | Runs the plan in 5-minute steps: serves the traffic, adds up energy, records missed response times and late work | [simulator.py](src/heatshift/engine/simulator.py) |
| Metrics | Energy, water, cost and carbon per token; peak power; service quality | [metrics.py](src/heatshift/engine/metrics.py) |
| Forecasts | Archived day-ahead weather forecasts, a traffic forecast and yesterday's grid carbon; the planner re-plans every hour with them | [forecasting/](src/heatshift/forecasting/), [rolling.py](src/heatshift/engine/rolling.py) |
| API and dashboard | Serve the generated results, with their labels, to an interactive dashboard; the same responses are exported as static files for GitHub Pages | [api/](src/heatshift/api/), [ui/](ui/) |

Built with Python, DuckDB and Parquet; CVXPY and the HiGHS solver for the planner; LightGBM for traffic forecasts; vLLM on an NVIDIA GPU for measuring GPU speed and power; FastAPI for the read-only API; React, TypeScript, Recharts and Tailwind CSS for the dashboard; Docker images for both.

More: [architecture](docs/architecture.md) (the full pipeline and model diagrams), [method](docs/method.md), [decisions](docs/decisions.md).

## 9. Installation

Requirements: [uv](https://docs.astral.sh/uv/) and Node 22+ (on macOS also `brew install libomp`, for LightGBM).

```bash
make demo
```

This installs everything, builds the dashboard and serves it with the API at http://127.0.0.1:8000. The results are committed, so no API keys or downloads are needed.

| Command | What it does |
| --- | --- |
| `make dev` | API and dashboard with live reload while you edit |
| `make check` | Everything CI checks: lint and tests for the Python code and the dashboard |
| `make report` | Rebuilds RESULTS.md, the figures, this README's results and the dashboard's static data from `results/` |
| `make ui-build` | Builds the static dashboard (the GitHub Pages site) into `ui/dist` |
| `make help` | Lists every command |

To recompute every result from the raw data, copy `.env.example` to `.env`, add the free EIA and OpenEI API keys, and run `make data`, `make benchmark` and `make forecast`.

- Measuring a real GPU: [docs/profiling.md](docs/profiling.md).
- Deploying: the live demo is published to GitHub Pages on every push to `main`; hosting the API or the dashboard elsewhere (Render, Cloud Run, Vercel, Netlify) is optional. See [docs/deploy.md](docs/deploy.md).

## 10. References and License

HeatShift combines published ideas and does not claim a new one. The closest influences are DynamoLLM and TAPAS (GPU power and thermal-aware scheduling for AI inference), Making AI Less "Thirsty" and WaterWise (the water footprint of computing), and Liu et al. 2012 (moving deferrable work to hours with cheaper energy and more efficient cooling). Full citations: [docs/references.md](docs/references.md).

License: [Apache 2.0](LICENSE); each dataset keeps its own licence ([data/README.md](data/README.md)).
