# Limitations

HeatShift is a simulation. Read every result with these limits in mind. This list grows as the
project is built; each item says where it applies.

## Model of the facility

- **Simplified single-facility cooling model.** One air-side economiser + evaporative cooling +
  chiller system per site. No rack-level airflow, hot spots or cooling lag: cooling responds to
  heat within the same hour.
- **Simulation, not a real data center.** No measurements from a real facility are used. Published
  PUE and WUE values are used only as sanity checks.

## Model of the workload and the servers

- **Latency is approximated** by keeping spare capacity (headroom) in the simulator, not by
  simulating individual request queues.
- **Trace scaling.** Request rates are scaled to a 64-GPU cluster at a target utilisation. Real
  traffic at that scale could have a different shape.
- **Trace and model mismatch.** BurstGPT records requests to GPT-family models on Azure OpenAI;
  HeatShift serves them with Qwen3-8B (and Nemotron Nano 9B v2) GPU profiles.
- **Calendar alignment.** The trace is mapped onto 15–21 July 2024 by weekday and hour of day,
  not by its real dates.
- **Synthetic batch labels.** Which requests are deferrable batch work is not in the trace; it is
  assigned by a documented rule and marked synthetic.
- **Placeholder GPU profile** until real profiling exists (Phase 2). Results that depend on it are
  labelled.

## Model of costs

- **No demand charges.** Tariffs' $/kW demand charges are left out of the planner objective;
  peak facility kW is reported separately.
- **Singapore grid carbon** is an annual average, not hourly.

## Forecasts

- Results before Phase 5 assume a **perfect forecast** of traffic and weather. Phase 5 reports
  how much of the saving survives realistic forecasts.
