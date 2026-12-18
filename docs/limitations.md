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
- **Calendar alignment.** The trace has no dates. Its weekdays are inferred from the weekly
  pattern of chat traffic, and it is mapped onto 15–21 July 2024 by weekday and hour of day. The
  trace's own time zone is unknown; its hours are treated as each site's local hours.
- **Synthetic batch labels.** Which requests are deferrable batch work is not in the trace; it is
  assigned by a documented rule and marked synthetic.
- **Placeholder GPU profile** until real profiling exists (Phase 2). Results that depend on it are
  labelled. Its power exponent (0.4) is conservative; sensitivity runs use 0.2 and 0.3 (D35).

## Model of costs

- **No demand charges.** Tariffs' $/kW demand charges (and Singapore's contracted-capacity
  charges) are left out of the planner objective; peak facility kW is reported separately.
- **Tariffs are simplified.** Only first-tier energy charges are used; public holidays are not
  applied. The Dalles has a flat rate (no time-of-use), entered by hand from the utility's 2024
  schedule rather than OpenEI (decision D32). Singapore uses a published regulated tariff
  converted at a yearly average exchange rate, not a real contract.
- **Grid carbon is generation-based** for each balancing authority: electricity imported from
  neighbouring regions is not counted. EIA's "other" generation has unknown carbon (in Phoenix in
  2024 it was most likely evening battery discharge, inferred from EIA data), so intensity is
  reported as a range (decision D34). The carbon of battery output really depends on the energy used to charge it,
  which this method cannot trace. **Singapore grid carbon** is an annual average, not hourly.
- **One water price per site.** Phoenix's summer rate is used for the whole data window.
- **Water stress for Singapore** uses an older, country-level Aqueduct score (2.1, baseline 2010,
  "Extremely high") because Aqueduct 4.0 has no country score for Singapore and its sub-basin
  score ("Low") describes a mostly Malaysian basin (decision D33). Neither reflects how
  Singapore's imported, recycled and desalinated supply is managed. A sensitivity run uses the
  sub-basin score.

## Weather

- **Reanalysis, not on-site measurements.** ERA5 has about 25 km resolution, so values describe
  the surrounding grid cell, not the facility's air intake.

## Forecasts

- Results before Phase 5 assume a **perfect forecast** of traffic and weather. Phase 5 reports
  how much of the saving survives realistic forecasts.
