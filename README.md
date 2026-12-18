# 🌱 HeatShift

### Making AI more energy-efficient by choosing the right time and power to run it.

Every time we ask an AI chatbot a question, generate a summary, or process a document, computers in a data center consume electricity and produce heat.

Removing that heat requires additional electricity and, in many cases, water.

**What if we could reduce this consumption by intelligently deciding when to run AI tasks and how much power to use, without affecting the user experience?**

That's what we are building with HeatShift.

> 🚧 **Project Status:** The data pipeline, simulation engine, benchmark, forecast runs, API and dashboard are built. The GPU profiling tool is built but has not been run on a GPU yet, so power-cap results are **provisional**.
>
> Every result is **simulated**. Until real GPU measurements exist, results use a **placeholder** GPU profile and say so. Every number in this README is written by a script, never typed by hand.

---

## 1. Problem Statement

AI models run on powerful computer chips called GPUs (Graphics Processing Units).

These GPUs consume electricity and generate heat. To prevent overheating, data centers use cooling systems that consume additional electricity and sometimes water.

The challenge is that these conditions change throughout the day.

- 🌡️ Hotter weather can increase cooling requirements.
- ⚡ Electricity prices can change throughout the day.
- 💧 Cooling systems can consume large amounts of water.
- 🌍 Carbon emissions vary depending on how electricity is generated.
- ⏳ Some AI tasks need immediate responses, while others can wait.

Many systems run AI tasks as soon as they arrive without considering all these factors together.

This creates an opportunity to reduce unnecessary resource consumption.

---

## 2. Real-Life Example

Imagine a company running two AI tasks on a hot summer afternoon.

| Task | Requirement |
|------|-------------|
| Customer asking an AI chatbot a question | Needs an immediate response |
| Generating a summary of thousands of customer conversations | Needs to be ready by tomorrow morning |

Both tasks arrive at 2 PM, when the outside temperature is high and electricity may be expensive.

Does it make sense to run both tasks immediately?

What if we could answer the customer immediately and generate the summary later, when the weather is cooler and electricity is cheaper?

That's the idea behind **HeatShift**.

### Traditional Approach vs HeatShift

| Factor | Traditional Approach | HeatShift |
|--------|---------------------|-----------|
| AI task execution | Run immediately | Urgent tasks now; flexible tasks planned before their deadline |
| GPU power | Full power | Chosen every hour, together with timing |
| Weather and cooling | Ignored by the scheduler | Turned into an hourly cooling cost |
| Electricity prices | Ignored | Considered |
| Water use | Ignored | Considered, weighted by local water scarcity |
| Carbon emissions | Ignored | Always reported; steers the plan when a carbon price is set |
| Deadlines | Process tasks as they arrive | Plan around deadlines |

*The traditional approach represents our experimental baseline.*

---

## 3. Our Solution

HeatShift is a planning system designed to help AI data centers make smarter decisions about energy consumption.

It answers two important questions.

### 1. When should an AI task run?

HeatShift separates AI tasks into two categories.

| Immediate Tasks | Flexible Tasks |
|-----------------|----------------|
| Chatbot conversations | Document summarization |
| Customer support responses | Report generation |
| Real-time AI assistants | Bulk document processing |
| Live translation | Overnight data analysis |

Immediate tasks are processed right away and must meet response-time targets.

Flexible tasks can be scheduled during more favorable hours, as long as they finish before their deadlines.

### 2. How much power should the GPU use?

A GPU does not always need to operate at maximum power.

Reducing its power limit can reduce heat generation, but it can also slow down processing.

HeatShift considers the amount of work, available time and GPU performance to choose an appropriate power setting.

**The key idea is to make scheduling and power decisions together.**

### How does HeatShift know which hours are better?

It gives every hour a price. A cooling model takes the hour's outside temperature and humidity and works out how much cooling electricity and water each kWh of computing needs in that hour:

- On a cool night, outside air cools the servers almost for free.
- On a hot afternoon, evaporative coolers use water and a chiller (a large air conditioner) has to run.
- In humid air, outside air cannot be used and the chiller does all the work.

Adding electricity prices, water prices (weighted by how scarce water is locally) and, in a what-if scenario, a price on carbon gives the cost of computing in every hour. The planner then picks the timing and power settings with the lowest total cost that still meet every deadline and keep spare capacity for traffic peaks.

---

## 4. How HeatShift Works

```mermaid
flowchart TD
    A["AI request arrives"] --> B{"Is someone waiting<br/>for the answer?"}

    B -->|Yes| C["Urgent: runs now,<br/>within response-time targets"]
    B -->|No| D["Flexible: can wait<br/>until its deadline"]

    C --> E["HeatShift Planner"]
    D --> E

    F["Weather"] --> J["Cooling model:<br/>cooling energy and water per kWh"]
    J --> E
    G["Electricity and water prices"] --> E
    H["Grid carbon<br/>(when a carbon<br/>price is set)"] --> E
    I["GPU speed and power<br/>at each power limit"] --> E

    E --> K["Choose when<br/>flexible work runs"]
    E --> L["Choose GPU power limit each hour"]

    K --> M["Simulate the data center<br/>in 5-minute steps"]
    L --> M

    M --> N["Measure Results"]

    N --> O["Energy Consumption"]
    N --> P["Electricity and Water Cost"]
    N --> Q["Water Consumption"]
    N --> R["Carbon Emissions"]
    N --> S["Response Times and Deadlines"]
```

*In this simulation, the public traffic data does not say which requests are flexible, so a documented rule marks them.*

---

## 5. Step-by-Step Process

### Step 1 — Collect Data

We collect information from publicly available sources.

- AI workload and request patterns
- Outside temperature and humidity
- Electricity prices
- Carbon emissions from electricity generation
- Water prices and local water scarcity
- GPU power and performance characteristics

### Step 2 — Understand the AI Workload

The system identifies which tasks require immediate attention and which tasks can wait.

Since public AI request datasets do not specify which tasks are flexible, we use documented assumptions in our simulation.

### Step 3 — Find the Best Execution Plan

HeatShift evaluates different possibilities.

- Can the task run later?
- Will electricity be cheaper?
- Will the weather be cooler?
- Can we reduce GPU power?
- Can we still complete the task before its deadline?

The planner is a linear program, a standard optimisation method. It finds the schedule and power settings with the lowest total cost while meeting every deadline and response-time limit.

### Step 4 — Simulate the Data Center

We simulate how a data center would operate under the selected plan.

The simulation tracks changes every five minutes.

### Step 5 — Evaluate the Results

We compare different approaches to understand whether HeatShift can reduce resource consumption while maintaining service quality.

---

## 6. Why Decide Power and Timing Together?

Reducing GPU power and changing execution time are two common ways to manage energy consumption.

However, making these decisions independently can create problems.

For example, imagine a report that must be completed by 6 AM.

- The system delays the report until electricity becomes cheaper.
- It also reduces GPU power to save energy.
- The GPU now takes longer to complete the report.
- The report misses its deadline.

HeatShift makes both decisions in one plan, with every deadline as a fixed rule. The "combined separately" approach in our evaluation (section 10) tests exactly this situation.

---

## 7. What Are We Trying to Achieve?

The main goal of HeatShift is to explore whether AI infrastructure can operate more efficiently.

| Goal | Description |
|------|-------------|
| ⚡ Reduce electricity consumption | Use GPU power more efficiently |
| 🌡️ Reduce cooling requirements | Move flexible workloads to cooler hours |
| 💧 Reduce water consumption | Reduce the need for water-based cooling |
| 💰 Reduce operating costs | Take advantage of lower electricity prices |
| 🌍 Reduce carbon emissions | Schedule work during cleaner electricity periods (when a carbon price is set) |
| 🚀 Maintain performance | Keep AI responses fast |
| ⏰ Meet deadlines | Complete flexible tasks on time |

These are the goals of the project. What the simulation actually shows is in [Results](#12-results).

---

## 8. Where Does Our Data Come From?

HeatShift uses publicly available datasets to create realistic simulation conditions.

| Data | Source | Purpose |
|------|--------|---------|
| AI requests | BurstGPT | Real AI traffic patterns over one week |
| Weather | Open-Meteo (ERA5) | Estimate cooling requirements |
| Electricity prices | Utility rate schedules, OpenEI | Calculate electricity costs |
| Electricity grid data | EIA-930 (US sites); published grid emission factor (Singapore) | Estimate carbon emissions |
| Water prices | Local utilities | Calculate water costs |
| Water stress | WRI Aqueduct | Understand local water scarcity |
| GPU performance | NVIDIA A100 profiling (pending); placeholder estimates for now | Power consumption and processing speed |

We simulate three sites with different climates over the same week (15–21 July 2024): **Phoenix** (hot, dry), **The Dalles, Oregon** (mild) and **Singapore** (hot, humid).

More information is available in [Data Documentation](data/README.md).

---

## 9. What Is Real and What Is Simulated?

HeatShift is currently a simulation-based research project.

| Component | Status |
|-----------|--------|
| AI request data | Real public data |
| Weather data | Real public data |
| Electricity pricing | Real public data |
| Electricity grid data | Real public data |
| Water information | Public data |
| GPU performance | Temporary estimates, real measurements pending |
| Data center | Simulated |
| Cooling system | Simplified mathematical model |
| Task flexibility | Assumed using documented rules |

The temporary GPU estimates will be replaced by measurements from an NVIDIA A100 GPU once the profiling tool has been run on one.

---

## 10. How We Test HeatShift

We compare five different approaches using the same AI workloads and environmental conditions.

| Approach | How It Works |
|----------|--------------|
| Baseline | Run everything immediately at full power |
| Power Cap Only | Adjust GPU power without changing execution time |
| Time Shift Only | Change execution time without reducing GPU power |
| Combined Separately | Adjust power and scheduling independently |
| **HeatShift** | Optimize power and scheduling together |

HeatShift against the baseline shows the total saving. HeatShift against "combined separately" shows whether deciding both together matters.

### Evaluation Metrics

We measure the following factors.

- Total facility energy per million AI output tokens (computing + cooling + power losses)
- Cooling energy on its own
- Water consumption
- Cost: the electricity and water bill
- Carbon emissions, as a range (any claim uses the less favourable end)
- Peak power
- Share of urgent requests that missed their response-time target
- Share of flexible work that finished after its deadline

A saving only counts if the service holds.

Every approach runs for 3 sites × 3 load levels × 2 shares of flexible work (30% and 55%) × 3 placeholder GPU power curves, plus runs that change one assumption at a time: a wider humidity limit for outside-air cooling, a fixed cooling rule, other server idle power, another water-scarcity score for Singapore, a carbon price, a dry cooler that uses no water, random flexible-work labels and another way of setting the load. A carbon-price sweep feeds the dashboard's what-if control, and a separate run re-plans every hour with real forecasts.

---

## 11. How Do We Know the Answers Are Right?

A simulator can produce any number, so HeatShift relies on checks that do not depend on which approach wins.

1. **Automated rule checks.**
   - No work is created or lost: served + still waiting = arrived.
   - GPUs are never more than 100% busy.
   - Energy adds up every hour: facility = computing + cooling + power losses.
   - The baseline really runs at full power.
   - Cooling physics: cool, dry air cools for free with no water; humid air needs the chiller; the dry cooler never uses water.
   - Formulas reproduce published reference values (wet-bulb temperature against NCAR's worked example; chiller efficiency against the US federal (FEMP) minimum).

   They run on small synthetic cases on every push (GitHub Actions), and on the real data for all three sites wherever the data has been downloaded.
2. **Comparison with published figures.** The cooling model's PUE and WUE are set next to the figures Google, Meta, Microsoft and Lawrence Berkeley National Laboratory publish ([method, section 9](docs/method.md#9-sanity-check-against-published-figures)). Differences are expected and explained there: one hot summer week, not a yearly average across a fleet.
3. **Every input has a source.** Each parameter in [config/](config/) cites where it comes from or is marked as an assumption. Decisions are logged in [docs/decisions.md](docs/decisions.md).
4. **Honest labels.** Every result is flagged as simulated, and results that rest on the placeholder GPU profile or on assumed task flexibility say so in tables, charts and the dashboard.
5. **No hand-typed results.** Numbers in this README, the report and the charts are written by scripts.
6. **Realistic forecasts.** The main results let the planner know the coming traffic and weather exactly. A second run re-plans every hour with only what it could have known: archived day-ahead weather forecasts, a traffic forecast and yesterday's grid carbon. The results report how much of the saving survives, and what it costs in latency ([results](RESULTS.md#forecasts)).

---

## 12. Results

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
| The Dalles, Oregon | -8.4% | -21.1% (68 → 54) | -8.7% | -5.7% to -5.7% | -32.6% |
| Singapore | -8.4% | -8.4% (163 → 149) | -10.9% | -8.4% to -8.4% | -32.7% |

- **Where the saving comes from.** Moving work in time alone keeps 0% to 5% of the energy saving; the rest comes from power caps, and so from the placeholder GPU curves.
- **Service.** In the 97 runs where full power keeps up with demand, with HeatShift no urgent work missed its response-time target and no flexible work finished late (to two decimals). In 3 runs (Average utilisation 65% (brief's load basis)) the fleet is overloaded for every approach, the baseline included.
- **Carbon.** With no carbon price (the default), timing alone **raises** carbon (high bound) at Phoenix, Arizona +1.1%, The Dalles, Oregon +2.7%: the hours that are cheapest to run in are not the cleanest there.
- **Real forecasts.** Re-planned every hour with real day-ahead weather forecasts and a machine-learned traffic forecast, and with +175% spare capacity kept for traffic peaks the forecast misses, HeatShift keeps 50% to 51% of the energy saving and no urgent work misses its response-time target (to two decimals).

![Change against the baseline](results/figures/savings_default.png)

All results, sensitivity runs and charts: [RESULTS.md](RESULTS.md).

<!-- RESULTS:END -->

---

## 13. Technology Stack

| Technology | Purpose |
|------------|---------|
| Python | Core application and simulation |
| DuckDB | Data storage and analysis |
| Parquet | Efficient data storage |
| CVXPY | Mathematical optimization |
| HiGHS | Solver for the linear program |
| vLLM | Serving the AI model during GPU profiling |
| NVIDIA A100 | GPU performance testing (pending) |
| LightGBM | Traffic forecasting |
| FastAPI | Read-only API that serves the results |
| React, TypeScript | Interactive dashboard |
| Recharts, Tailwind CSS | Dashboard charts and styling |
| Docker | Container images for the API and the dashboard |

---

## 14. Project Architecture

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

| Part | What it does | Code |
| --- | --- | --- |
| Workload | Takes a week of real AI traffic, marks part of it as flexible, and scales it to a 64-GPU cluster | [workload.py](src/heatshift/engine/workload.py) |
| GPU model | For each power cap: how fast a GPU works and how many watts its server draws | [gpu.py](src/heatshift/engine/gpu.py), [profiler/](src/heatshift/profiler/) |
| Cooling model | From outside air: which cooling runs (outside air, evaporation, chiller), and the cooling energy and water per kWh | [cooling.py](src/heatshift/engine/cooling.py) |
| Planner | Chooses power caps and timing per hour at the lowest cost, within deadlines and response-time limits | [planner.py](src/heatshift/engine/planner.py) |
| Simulator | Runs the plan in 5-minute steps: serves the traffic, adds up energy, records missed response times and late work | [simulator.py](src/heatshift/engine/simulator.py) |
| Metrics | Energy, water, cost and carbon per token; peak power; service quality | [metrics.py](src/heatshift/engine/metrics.py) |
| Forecasts | Archived day-ahead weather forecasts, a traffic forecast and yesterday's grid carbon; the planner re-plans every hour with them | [forecasting/](src/heatshift/forecasting/), [rolling.py](src/heatshift/engine/rolling.py) |
| API and dashboard | Serve the generated results, with their labels, to an interactive dashboard | [api/](src/heatshift/api/), [ui/](ui/) |

More detail for engineers: [Architecture](docs/architecture.md).

### Dashboard

The dashboard shows every result next to the labels it carries. Choose a site and a carbon price; each price is a separate simulated week, so nothing on screen is interpolated.

![HeatShift dashboard: Phoenix at a carbon price of $0, with the labels, the summary tiles, every policy against the baseline and the carbon-price what-if](docs/images/dashboard-overview.png)

![HeatShift dashboard in dark mode: The Dalles at a carbon price of $100, with the week hour by hour](docs/images/dashboard-week-dark.png)

---

## 15. Project Roadmap

| Phase | Description | Status |
|-------|-------------|--------|
| Phase 0 | Project setup | ✅ Completed |
| Phase 1 | Data collection and processing | ✅ Completed |
| Phase 2 | GPU performance profiling tool | 🟡 Built; GPU measurement pending |
| Phase 3 | Simulation engine and planner | ✅ Completed |
| Phase 4 | Benchmarking and result visualization | ✅ Completed |
| Phase 5 | Forecasting and dynamic scheduling | ✅ Completed |
| Phase 6 | Backend API and interactive dashboard | ✅ Completed |
| Phase 7 | Final documentation and packaging | ✅ Completed |

---


## 16. Limitations

- The data center is simulated.
- GPU performance measurements are pending.
- The cooling model simplifies real-world cooling systems.
- Flexible AI tasks are identified using assumptions.
- The main results assume the planner knows the coming traffic and weather exactly. A separate run with real forecasts (see Results) shows how much survives. There the planner keeps a fixed safety margin for traffic peaks, chosen on the same week it is tested on, and that margin costs a large part of the saving.
- Real-world performance may vary across hardware, locations and workloads.
- Energy, cost and environmental savings have yet to be validated.

Read more in [Limitations](docs/limitations.md) and the full [Method](docs/method.md).

---

## 17. Terms Used

| Term | Meaning |
|------|---------|
| Token | A word or part of a word; AI models read and write text in tokens. |
| Power cap / power limit | A limit on how many watts a GPU may draw. |
| Urgent / flexible work | Requests a person is waiting for, versus bulk jobs with a deadline (24 hours here). |
| Response-time targets | First token within 2 seconds, then at most 0.1 seconds per token (MLPerf Inference benchmark). |
| PUE | Power usage effectiveness: total facility energy ÷ computing energy. 1.0 would mean no cooling or losses. |
| WUE | Water usage effectiveness: litres of water per kWh of computing energy. |
| Linear program | A standard optimisation method that finds the lowest-cost plan that satisfies all the rules. |

---

## 18. Research and References

HeatShift builds upon existing research in energy-efficient AI and sustainable computing. It does not claim a new idea: it combines published ideas into one open, reproducible system.

### GPU Power Management and LLM Serving

- Stojkovic, J., Zhang, C., Goiri, Í., Torrellas, J., Choukse, E. **DynamoLLM: Designing LLM Inference Clusters for Performance and Energy Efficiency.** IEEE HPCA 2025, pp. 1348–1362. [doi:10.1109/HPCA61900.2025.00102](https://doi.org/10.1109/HPCA61900.2025.00102). Reconfigures inference clusters, including GPU frequency, for energy under latency targets.
- Stojkovic, J., Zhang, C., Goiri, Í., Choukse, E., Qiu, H., Fonseca, R., Torrellas, J., Bianchini, R. **TAPAS: Thermal- and Power-Aware Scheduling for LLM Inference in Cloud Platforms.** ASPLOS 2025, pp. 1266–1281. [doi:10.1145/3676641.3716025](https://doi.org/10.1145/3676641.3716025). Uses temperature and power history to place and reconfigure inference work.
- Li, Y., Hu, Z., Choukse, E., Fonseca, R., Suh, G. E., Gupta, U. **EcoServe: Designing Carbon-Aware AI Inference Systems.** Preprint, [arXiv:2502.05043](https://arxiv.org/abs/2502.05043), 2025.
- Lu, Ge, Liang, Zhou, Wang. **ETCInfer: An Energy-efficient Thermal-aware Cooling-joint Scheduler for LLM Inference in AI Datacenters.** Preprint, [arXiv:2609.15230](https://arxiv.org/abs/2609.15230), 2026. Chooses cooling settings and GPU frequency together.
- Lu, Liang, Guan, Wang. **HeatCache: Thermal-aware Energy-efficient LLM Inference Scheduling for Chassis-level Liquid Cooling in Sustainable Edge Server Rooms.** Preprint, [arXiv:2609.12449](https://arxiv.org/abs/2609.12449), 2026.

### Carbon and Water-Aware Computing

- Li, B., Samsi, S., Gadepally, V., Tiwari, D. **Clover: Toward Sustainable AI with Carbon-Aware Machine Learning Inference Service.** SC 2023. [doi:10.1145/3581784.3607034](https://doi.org/10.1145/3581784.3607034).
- Li, P., Yang, J., Islam, M. A., Ren, S. **Making AI Less "Thirsty".** Communications of the ACM 68(7), 54–61, 2025. [doi:10.1145/3724499](https://doi.org/10.1145/3724499).
- Jiang, Y., Basu Roy, R., Kanakagiri, R., Tiwari, D. **WaterWise: Co-optimizing Carbon- and Water-Footprint Toward Environmentally Sustainable Cloud Computing.** PPoPP 2025, pp. 297–311. [doi:10.1145/3710848.3710891](https://doi.org/10.1145/3710848.3710891).

### Cooling-Aware Computing

- Liu, Z., Chen, Y., Bash, C., Wierman, A., Gmach, D., Wang, Z., Marwah, M., Hyser, C. **Renewable and Cooling Aware Workload Management for Sustainable Data Centers.** ACM SIGMETRICS 2012, pp. 175–186. [doi:10.1145/2254756.2254779](https://doi.org/10.1145/2254756.2254779). Schedules deferrable work against prices, renewables and cooling efficiency (outside air vs chiller), the closest earlier idea to HeatShift's timing.
- Xu, H., Feng, C., Li, B. **Temperature Aware Workload Management in Geo-distributed Datacenters.** USENIX ICAC 2013, pp. 303–314 ([paper](https://www.usenix.org/conference/icac13/technical-sessions/presentation/xu_hong)); extended in IEEE TPDS 26(6), 2015, [doi:10.1109/TPDS.2014.2325836](https://doi.org/10.1109/TPDS.2014.2325836).
- Lu, Wang. **A Thermal-Aware Workload Scheduler for High-Performance LLM Inference in Cooling-Regulated Datacenters.** ACM SIGEnergy Energy Informatics Review 5(2), 98–104, 2025. [doi:10.1145/3757892.3757906](https://doi.org/10.1145/3757892.3757906).

### AI Workload Datasets

- Wang, Chen, Li, Kang, Fang, Zhou, et al. **BurstGPT: A Real-World Workload Dataset to Optimize LLM Serving Systems.** KDD 2025, pp. 5831–5841. [doi:10.1145/3711896.3737413](https://doi.org/10.1145/3711896.3737413). The request trace HeatShift replays.
- Patel, P., Choukse, E., Zhang, C., Shah, A., Goiri, Í., Maleki, S., Bianchini, R. **Splitwise: Efficient Generative LLM Inference Using Phase Splitting.** ISCA 2024, pp. 118–132. [doi:10.1109/ISCA59077.2024.00019](https://doi.org/10.1109/ISCA59077.2024.00019). Source of the Azure LLM inference trace used for token sizes.

### Data Center Energy

- Shehabi, A., et al. **2024 United States Data Center Energy Usage Report.** Lawrence Berkeley National Laboratory, LBNL-2001637, 2024. [doi:10.71468/P1WC7Q](https://doi.org/10.71468/P1WC7Q). Source of the idle-to-busy server power ratio.

Every data source, with its licence, is listed in [data/README.md](data/README.md).

---

## 19. Future Vision

Imagine a future where AI data centers can automatically understand:

- When electricity is cheaper.
- When renewable energy is more available.
- When outside temperatures are lower.
- When water resources are limited.
- Which AI tasks can safely wait.
- How much computing power each task actually needs.

HeatShift is a step toward building that future.

Our vision is to make AI infrastructure more environmentally sustainable, more cost-effective and more efficient while maintaining the quality of service users expect.

---

## License

This project is licensed under the [Apache 2.0 License](LICENSE).

Individual datasets follow their respective licenses.

---

<p align="center">
  <strong>🌱 HeatShift — Smarter scheduling for a more sustainable AI future.</strong>
</p>
