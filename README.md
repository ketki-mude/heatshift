# 🌱 HeatShift

### Making AI more energy-efficient by choosing the right time and power to run it.

Every time we ask an AI chatbot a question, generate a summary, or process a document, computers in a data center consume electricity and produce heat.

Removing that heat requires additional electricity and, in many cases, water.

**What if we could reduce this consumption by intelligently deciding when to run AI tasks and how much power to use, without affecting the user experience?**

That's what we are building with HeatShift.

> 🚧 **Project Status:** Under development. The simulation engine is built and under review. GPU measurements and performance benchmarking are pending.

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
| AI task execution | Run immediately | Run based on urgency |
| GPU power | Full power | Adjust based on workload |
| Weather | Ignored | Considered |
| Electricity prices | Ignored | Considered |
| Carbon emissions | Ignored | Considered |
| Cooling requirements | Ignored by scheduler | Considered |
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

Immediate tasks are processed right away.

Flexible tasks can be scheduled during more favorable hours, as long as they finish before their deadlines.

### 2. How much power should the GPU use?

A GPU does not always need to operate at maximum power.

Reducing its power limit can reduce heat generation, but it can also slow down processing.

HeatShift considers the amount of work, available time and GPU performance to choose an appropriate power setting.

**The key idea is to make scheduling and power decisions together.**

---

## 4. How HeatShift Works

```mermaid
flowchart TD
    A["AI Task Arrives"] --> B{"Does it need an immediate response?"}

    B -->|Yes| C["Prioritize immediate execution"]
    B -->|No| D["Check available time and deadline"]

    C --> E["HeatShift Planner"]
    D --> E

    F["Weather and Temperature"] --> E
    G["Electricity Prices"] --> E
    H["Carbon Emissions"] --> E
    I["GPU Performance"] --> E
    J["Cooling and Water Requirements"] --> E

    E --> K["Choose Execution Time"]
    E --> L["Choose GPU Power Limit"]

    K --> M["Simulate AI Task Execution"]
    L --> M

    M --> N["Measure Results"]

    N --> O["Energy Consumption"]
    N --> P["Electricity and Cooling Cost"]
    N --> Q["Water Consumption"]
    N --> R["Carbon Emissions"]
    N --> S["Response Time and Deadlines"]
```

---

## 5. Step-by-Step Process

### Step 1 — Collect Data

We collect information from publicly available sources.

- AI workload and request patterns
- Outside temperature and weather conditions
- Electricity prices
- Carbon emissions from electricity generation
- Water prices and availability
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

The planner chooses a schedule and power setting based on these conditions.

### Step 4 — Simulate the Data Center

We simulate how a data center would operate under the selected plan.

The simulation tracks changes every five minutes.

### Step 5 — Evaluate the Results

We compare different approaches to understand whether HeatShift can reduce resource consumption while maintaining service quality.

---

## 6. What Makes HeatShift Different?

Reducing GPU power and changing execution time are two common ways to manage energy consumption.

However, making these decisions independently can create problems.

For example, imagine a report that must be completed by 6 AM.

- The system delays the report until electricity becomes cheaper.
- It also reduces GPU power to save energy.
- The GPU now takes longer to complete the report.
- The report misses its deadline.

HeatShift considers both decisions together to avoid this situation.

```mermaid
flowchart TD
    A["AI Workload"] --> B["Analyze Available Time"]
    A --> C["Analyze GPU Performance"]
    A --> D["Analyze Environmental Conditions"]

    B --> E["HeatShift Planner"]
    C --> E
    D --> E

    E --> F["Select Schedule and Power"]

    F --> G{"Can the task finish on time?"}

    G -->|No| E
    G -->|Yes| H["Use Selected Plan"]

    H --> I["Evaluate Cost and Resource Usage"]
```

---

## 7. What Are We Trying to Achieve?

The main goal of HeatShift is to explore whether AI infrastructure can operate more efficiently.

| Goal | Description |
|------|-------------|
| ⚡ Reduce electricity consumption | Use GPU power more efficiently |
| 🌡️ Reduce cooling requirements | Move flexible workloads to cooler hours |
| 💧 Reduce water consumption | Reduce the need for water-based cooling |
| 💰 Reduce operating costs | Take advantage of lower electricity prices |
| 🌍 Reduce carbon emissions | Schedule work during cleaner electricity periods |
| 🚀 Maintain performance | Keep AI responses fast |
| ⏰ Meet deadlines | Complete flexible tasks on time |

These are the goals of the project. Actual improvements will be measured through benchmarking.

---

## 8. Where Does Our Data Come From?

HeatShift uses publicly available datasets to create realistic simulation conditions.

| Data | Source | Purpose |
|------|--------|---------|
| AI requests | BurstGPT | Understand AI usage patterns |
| AI workloads | Azure LLM Inference Trace 2023 | Understand real-world AI workloads |
| Weather | Open-Meteo | Estimate cooling requirements |
| Electricity prices | OpenEI and utility tariffs | Calculate electricity costs |
| Electricity grid data | EIA-930 | Estimate carbon emissions |
| Water stress | WRI Aqueduct | Understand local water scarcity |
| GPU performance | NVIDIA A100 profiling | Measure power consumption and processing speed |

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

We will replace temporary GPU estimates with actual measurements from an NVIDIA A100 GPU.

---

## 10. How We Will Test HeatShift

We will compare five different approaches using the same AI workloads and environmental conditions.

| Approach | How It Works |
|----------|--------------|
| Baseline | Run everything immediately at full power |
| Power Cap Only | Adjust GPU power without changing execution time |
| Time Shift Only | Change execution time without reducing GPU power |
| Combined Separately | Adjust power and scheduling independently |
| **HeatShift** | Optimize power and scheduling together |

### Evaluation Metrics

We will measure the following factors.

- Total electricity consumption (kWh)
- Electricity and cooling costs
- Water consumption
- Carbon emissions
- GPU performance
- AI response time
- Number of missed deadlines

---

## 11. Results

<!-- RESULTS:START (generated by `make benchmark`; do not edit by hand) -->

Benchmarking has not been completed yet.

Results will be published after running the experiments and validating the GPU measurements.

<!-- RESULTS:END -->

---

## 12. Technology Stack

| Technology | Purpose |
|------------|---------|
| Python | Core application and simulation |
| DuckDB | Data storage and analysis |
| Parquet | Efficient data storage |
| CVXPY | Mathematical optimization |
| HiGHS | Finding efficient execution plans |
| vLLM | Running AI models |
| NVIDIA A100 | GPU performance testing |
| LightGBM | Forecasting |
| FastAPI | Backend API (planned) |
| React | User interface (planned) |
| TypeScript | Frontend development (planned) |

---

## 13. Project Architecture

```mermaid
flowchart TD
    A["Public Data Sources"] --> B["Data Collection"]
    B --> C["Data Cleaning and Validation"]
    C --> D["DuckDB Database"]

    D --> E["AI Workload Model"]
    D --> F["Weather and Cooling Model"]
    D --> G["Electricity and Carbon Model"]

    H["GPU Performance Testing"] --> I["GPU Model"]

    E --> J["HeatShift Planner"]
    F --> J
    G --> J
    I --> J

    J --> K["Simulation Engine"]

    K --> L["Performance Evaluation"]
    L --> M["Reports and Charts"]

    M --> N["Dashboard - Planned"]
```

---

## 14. Project Roadmap

| Phase | Description | Status |
|-------|-------------|--------|
| Phase 0 | Project setup | ✅ Completed |
| Phase 1 | Data collection and processing | ✅ Completed |
| Phase 2 | GPU performance profiling tool | 🟡 Built, testing pending |
| Phase 3 | Simulation engine and planner | 🟡 Built, under review |
| Phase 4 | Benchmarking and result visualization | ⏳ Planned |
| Phase 5 | Forecasting and dynamic scheduling | ⏳ Planned |
| Phase 6 | Backend API and interactive dashboard | ⏳ Planned |
| Phase 7 | Final documentation and packaging | ⏳ Planned |

---

## 15. Getting Started

### Prerequisites

- Python 3.11+
- [uv](https://docs.astral.sh/uv/)
- OpenMP runtime

### Install Dependencies

For macOS:

```bash
brew install libomp
```

For Ubuntu or Debian:

```bash
sudo apt-get install libgomp1
```

### Set Up the Project

```bash
make install
make test
make lint
```

### Configure Environment Variables

```bash
cp .env.example .env
```

Add your OpenEI and EIA API keys to the `.env` file.

### Download and Process Data

```bash
make data
```

### Run a Simulation

```bash
uv run python -m heatshift.engine --site phoenix --load 0.8 --batch-share 0.30
```

This example simulates a data center in Phoenix with an 80% load setting and a 30% flexible workload share.

To explore more options:

```bash
uv run python -m heatshift.engine --help
```

### GPU Profiling

On a supported GPU machine:

```bash
make profile
```

Refer to the [GPU Profiling Guide](docs/profiling.md) for detailed instructions.

---

## 16. Project Structure

```text
HeatShift/
├── src/heatshift/
│   ├── ingestion/       # Data collection and cleaning
│   ├── profiler/        # GPU performance testing
│   ├── engine/          # Simulation and optimization
│   ├── experiments/     # Benchmarking
│   ├── forecasting/     # Future workload predictions
│   └── api/             # Backend API
├── config/              # Configuration settings
├── data/                # Datasets
├── docs/                # Documentation
├── notebooks/           # Data analysis and visualization
├── results/             # Experiment results
├── tests/               # Automated tests
├── ui/                  # Frontend dashboard
└── README.md
```

---

## 17. Limitations

- The data center is simulated.
- GPU performance measurements are pending.
- The cooling model simplifies real-world cooling systems.
- Flexible AI tasks are identified using assumptions.
- Real-world performance may vary across hardware, locations and workloads.
- Energy, cost and environmental savings have yet to be validated.

Read more in [Limitations](docs/limitations.md).

---

## 18. Research and References

HeatShift builds upon existing research in energy-efficient AI and sustainable computing.

### GPU Power Management

- DynamoLLM
- TAPAS
- EcoServe
- ETCInfer
- HeatCache

### Carbon and Water-Aware Computing

- Clover
- Making AI Less Thirsty
- WaterWise

### Cooling-Aware Computing

- Liu et al. (2012)
- Xu, Feng and Li (2013)
- TAWS

### AI Workload Datasets

- BurstGPT
- Azure LLM Inference Trace (Splitwise)

Complete research citations will be added during the final documentation phase.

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
