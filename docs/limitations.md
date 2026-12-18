# Limitations

HeatShift is a simulation. Read every result with these limits in mind. This list grows as the
project is built; each item says where it applies.

## Model of the facility

- **Simplified single-facility cooling model.** One air-side economiser + evaporative cooling +
  chiller system per site. No rack-level airflow, hot spots or cooling lag: cooling responds to
  heat within the same hour.
- **Simulation, not a real data center.** No measurements from a real facility are used. Published
  PUE and WUE values are used only as sanity checks ([method.md](method.md), section 9).
- **Fixed air settings.** Supply air 25 °C and a server temperature rise of 11 K are assumptions,
  never optimised. Outside air colder than the supply air is assumed to mix with return air to
  exactly the setpoint; humidification and the lower humidity limits are ignored.
- **A simple air-path choice.** Each hour the facility runs either outside air (with as much
  evaporation as allowed) or full recirculation, whichever is cheaper at that hour's
  electricity price and weighted water price (D50). Partial use of outside air is not
  modelled, and carbon does not enter the choice.
- **Direct evaporative cooling only, with a strict dew-point limit.** Supply air may not exceed a
  17 °C dew point (ASHRAE A1 allowable) by default. In humid-hot hours (Phoenix's July monsoon)
  this stops evaporation after a few kelvin, so the chiller often runs alone. The wider A2
  envelope (21 °C), common at large sites, is a sensitivity run (D51); indirect evaporative
  cooling is not modelled.
- **Simple chiller.** COP is a fixed fraction of the Carnot COP, calibrated at one rating point,
  with no part-load curve. The same chiller is assumed with a cooling tower or a dry cooler.
- **Losses left out.** PDU and transformer losses are not modelled; the UPS has a constant 95%
  efficiency. Cooling energy and water are proportional to IT energy, with no fixed overhead at
  low load.
- **Altitude ignored.** Psychrometrics use sea-level pressure (Phoenix is about 340 m up).

## Model of the workload and the servers

- **Latency is approximated** by keeping spare capacity (headroom) in the simulator, not by
  simulating individual request queues. Work is a fluid of tokens. Latency misses are counted per
  5-minute step as the share of demand above the headroom, so bursts shorter than 5 minutes are
  averaged away. The latency check compares the profile's median TTFT and TPOT with MLPerf's
  99th-percentile targets, so it is looser than MLPerf's.
- **Trace scaling.** Request rates are scaled to a 64-GPU cluster so that the busiest 5-minute
  step fills a set share of the latency headroom (decision D43). Average utilisation is then much
  lower than the brief's 45–75% targets; results at higher average load could differ. Real traffic
  at that scale could also have a different shape.
- **Host idle power is borrowed from whole servers.** No published idle figure for an A100
  server's host (CPUs, memory, fans) was found, so idle host power is 36% of busy, the share
  LBNL's 2024 report uses for conventional servers (D52). Fans and NVSwitches partly follow GPU
  load, so the true share may differ; 20% and 100% are run as sensitivities.
- **Servers are simplified.** One model instance per GPU, all GPUs alike. Power caps change
  instantly at hour boundaries. Prefill and decode are counted one after the other; there is no
  prefill/decode split across GPUs and no KV-cache or memory limit.
- **Edges of the horizon.** Batch work arriving in the 24 h lookahead belongs to the next window
  and is dropped, so the lookahead is emptier than a steady state. Its interactive traffic is
  served (it uses capacity) but not counted in the metrics.
- **Trace and model mismatch.** BurstGPT records requests to GPT-family models on Azure OpenAI;
  HeatShift serves them with Qwen3-8B (and Nemotron Nano 9B v2) GPU profiles.
- **Calendar alignment.** The trace has no dates. Its weekdays are inferred from the weekly
  pattern of chat traffic, and it is mapped onto 15–21 July 2024 by weekday and hour of day. The
  trace's own time zone is unknown; its hours are treated as each site's local hours.
- **Synthetic batch labels.** Which requests are deferrable batch work is not in the trace; it is
  assigned by a documented rule and marked synthetic. The default rule treats bursts of API
  requests as batch work (D42), which is an assumption about what those bursts are.
- **Placeholder GPU profile** until real profiling exists (Phase 2). Results that depend on it are
  labelled provisional (D53). Its power exponent (0.4) is conservative; the standard benchmark
  also runs 0.2 and 0.3. Under the placeholder curves HeatShift's mean cap sits close to the
  lowest modelled cap, 150 W (the "Mean cap" column and the week charts in RESULTS.md), the range
  where the placeholder is least credible (D30). Almost all of the energy saving needs power caps
  (RESULTS.md computes the share), so the headline saving stands or falls with the measured
  profile.
- **Low cap floor.** Caps below 150 W are not modelled, so savings that a 100 W cap might bring
  are not counted, and nor are the losses it might cause.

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

- The Phase 4 benchmark and the sensitivity runs assume a **perfect forecast** of traffic,
  weather and carbon. Only the default point is re-run with real forecasts (RESULTS.md,
  Forecasts), so the grid's ranges are perfect-forecast ranges.
- **Headroom for forecast error is a blunt, in-sample margin.** The traffic forecasts miss
  peaks, so with real forecasts the planner keeps headroom for the forecast busiest step plus a
  fixed margin (D63). Without one, LightGBM keeps nearly all of the saving but some interactive
  tokens miss the latency target; the margin that brings misses to 0.00% costs a large part of
  the saving (RESULTS.md, Forecasts). It was chosen on the same week it is evaluated on, and one
  multiplier for every hour is crude: a forecast of the peak's uncertainty (quantiles) could keep
  more of the saving.
- **Traffic history is short.** LightGBM is trained on about seven weeks of one trace, cut
  into weeks with the analysis week's labels (synthetic, D42). The forecast is the same at every
  site. A production system would have months of its own traffic.
- **Carbon forecast is naive.** The same hour on the latest observed day; no grid operator
  forecast is used. Singapore's carbon is an annual average, so its forecast is exact.
- **Weather forecast vs reanalysis.** Forecasts (ECMWF IFS, 0.25°) are compared with ERA5
  (0.25°), not with on-site measurements, and the publication margin (12 h) is an assumption.
- **Prices are known in advance** from fixed tariffs. Under real-time pricing they would need a
  forecast too.
- The window (48 h) and the decision interval (1 h) are fixed choices, not tuned.
