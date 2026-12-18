# Method

How the HeatShift engine (`src/heatshift/engine/`) turns a request trace, a GPU profile and a
site's hourly weather, prices and carbon into the five policies' energy, water, cost and
service metrics. Everything here is a **simulation**: no real facility is measured. Decisions
are numbered as in [decisions.md](decisions.md); limits are listed in
[limitations.md](limitations.md).

Parameter values live in `config/*.toml`, each with its source or marked ASSUMPTION. The
values quoted below are for reading convenience; the config files are authoritative.

Run one scenario:

```bash
uv run python -m heatshift.engine --site phoenix --load 0.8 --batch-share 0.30
uv run python -m heatshift.engine --help   # labelling, load basis, facility, carbon price, profile
```

## 0. How the parts fit, and where cooling comes in

```text
request trace ──> workload (interactive + batch tokens per 5 minutes)        section 2
GPU profile ────> GPU-seconds and server watts per power cap                 section 3
site weather ───> cooling model: hourly PUE and WUE per kWh of IT energy     section 4
prices, carbon,
water + PUE/WUE ─> cost of 1 kWh of IT energy in each hour                   section 5
all of the above ─> planner: power caps and batch timing per hour (LP)       section 5
plan ───────────> simulator: IT energy and service in 5-minute steps         section 7
IT energy x hourly PUE and WUE ─> facility energy, water, cost, carbon       section 8
```

Cooling enters in two places: the planner's hourly cost (an hour that needs the chiller or
evaporates a lot of water costs more per kWh of IT energy) and the metrics (facility energy and
water). Cooling per kWh of IT energy depends only on that hour's weather, not on how busy the
hour is. So a policy can lower cooling in only two ways:

- use less IT energy (lower power caps), which lowers cooling in proportion;
- move batch work into hours with a lower PUE and WUE (time shifting).

## 1. Time

- **Horizon:** the analysis week (168 h, 15–21 July 2024, site-local) plus a 24 h lookahead, so
  batch work that arrives late in the week can still meet its deadline (D15).
- **Steps:** 5 minutes for the simulator (2304 steps); 1 hour for the planner and the cooling
  model.
- **Accounting:** metrics count the work that *arrives* during the week (section 6).
- **Forecasts:** sections 5–8 give the planner the true traffic and weather (perfect forecast).
  Section 11 re-plans every hour with real forecasts.

## 2. Workload (`engine/workload.py`)

1. **Requests:** BurstGPT v2.0, failed requests excluded, on the trace's aligned calendar (D20–D22),
   treated as site-local time.
2. **Batch labels (synthetic, D42).** BurstGPT does not say which requests could wait. Requests
   are labelled batch until the batch share of the week's tokens (prompt + output; 30% or 55%)
   is reached, never above it:
   - API requests first; conversation requests only if API requests cannot reach the share.
   - *burst-aware* (default): within each 5-minute step, API requests in random order; requests
     whose running API-token total in their step is above a threshold common to all steps
     become batch. API bursts (which look like scripted bulk jobs) become batch work first.
   - *random* (the original D12 rule, kept for comparison): API requests in random order.
   - The week and the lookahead are labelled separately. Batch work arriving in the lookahead
     belongs to the next planning window and is dropped; the lookahead keeps its interactive
     traffic, which still uses capacity.
3. **Per-step tokens:** interactive prompt and output tokens, batch prompt and output tokens.
   Work is a fluid (token flows), not individual requests.
4. **Load level (D43).** All token counts are multiplied by one factor so that the week's busiest
   5-minute step of interactive demand, run at full power, uses `load` × the latency headroom
   (`max_interactive_utilisation` × fleet capacity). Loads 0.6 / 0.8 / 1.0. The resulting
   average utilisation is an output, not an input. The brief's definition (average utilisation
   at full power = 45 / 65 / 75%, D14) is kept as `--load-basis average`; with BurstGPT's bursts
   it overloads the busiest steps far beyond the fleet (D43).

## 3. GPU and server model (`engine/gpu.py`)

From the `gpu_profile` table: per power cap *c* and batch size, prefill and decode tokens/s,
TTFT, TPOT and average GPU power. The default profile is the **PLACEHOLDER**
(throughput ~ cap^0.4, D30, D35, D41) until a measured profile exists. Every result carries the
profile's `source` and `is_synthetic`.

For each cap, two operating modes:

- **interactive:** the largest batch size whose TPOT and TTFT meet the targets (MLPerf v5.1
  Llama 3.1 8B Server: TTFT 2 s, TPOT 100 ms). A cap where no batch size meets both is not
  allowed for interactive traffic.
- **batch:** the batch size with the highest decode throughput (no latency target).

GPU-seconds for some work = prompt tokens / prefill rate + output tokens / decode rate (prefill
and decode counted one after the other, which is conservative).

Server power per GPU: busy = GPU watts in that mode + busy host share; idle = GPU idle watts +
idle host share. Busy host share 267 W per GPU (D49); idle host share 36% of that, 96 W (D52,
LBNL 2024 server idle fraction). Sensitivity runs: 20% (the SPEC lower bound in the same report)
and 100% (constant host power). Because a capped GPU works for longer, its host is busy for
longer, so a lower idle share counts against power caps. All IT power becomes heat.

## 4. Cooling model (`engine/cooling.py`, `engine/psychro.py`)

A simplified single-facility model. Every kWh of IT energy is 1 kWh of heat. Outputs are **per
kWh of IT energy in each hour**, so cooling energy and water are linear in IT energy and the
planner stays a linear program.

**Psychrometrics.** Dew point and vapour pressure: Magnus formula (WMO CIMO Guide 2018, eq.
4.B.1). Wet-bulb: Stull (2011), valid for RH 5–99% and −20 to 50 °C (the code refuses inputs
outside). Humidity ratio W = 0.621945 e / (p − e) at sea-level pressure.

**Facility types.**

- `evaporative` (default, brief): air-side economiser + direct evaporative cooling + chiller
  with a cooling tower.
- `dry_cooler`: air-side economiser + the same chiller rejecting heat through an air-cooled dry
  cooler. No water.

**Air path** (supply setpoint T_s = 25 °C, server temperature rise dT = 11 K, return air
T_r = T_s + dT; outside air T, wet-bulb T_wb, dew point T_dp):

1. *hot* = max(T, T_s): the outside air that needs cooling to T_s. Outside air colder than
   T_s is mixed with return air to reach T_s: free cooling, fans only.
2. Evaporative facility only: evaporation takes the air towards its wet-bulb,
   T_after = T − e (T − T_wb) with effectiveness e = 0.85, but not below T_s and not so far
   that the supply air's dew point passes `max_dew_point_c` = 17 °C (adiabatic evaporation
   adds W = cp ΔT / latent). Dry-cooler facility: T_after = *hot*.
3. Two air paths are possible in an hour:
   - **outside air**, only if T_dp ≤ 17 °C (21 °C in the ASHRAE A2 sensitivity run):
     evaporative heat fraction = (*hot* − T_after) / dT and chiller load fraction =
     (T_after − T_s) / dT;
   - **recirculation:** the chiller removes all the heat (load = 1).

   Both fractions are per kWh of IT heat. When outside air hotter than T_s is used, its own
   excess heat must be removed too, so the fractions can add up to more than 1.

   **Which path runs is chosen each hour by cost (D50):** the cheaper one at that hour's
   electricity price and the water price × stress weight. Carbon is left out, so the choice
   belongs to the facility and is the same for every policy; the planner does not choose it.
   Within the outside-air path, maximum evaporation is always cheapest: moving heat from the
   chiller to evaporation saves electricity and water, because the tower must also evaporate
   the chiller's own electricity. The Phase 3 rule ("fixed_rule": outside air whenever, after
   evaporation, it is cooler than the return air, i.e. the fewest chiller kWh) is kept as a
   sensitivity run. It saves electricity but, in the hottest dry hours, uses more water than
   recirculating.
4. Modes reported per hour: `free`, `evaporative`, `evaporative+chiller`, `economiser+chiller`,
   `chiller`.

**Chiller.** COP = 0.57 × Carnot COP(chilled water 12.8 °C, condenser water), capped at 10.
Condenser water = wet-bulb + 3.9 K (tower) or dry-bulb + 11.1 K (dry cooler). The 0.57 is
calibrated so a water-cooled centrifugal chiller meets the FEMP minimum of 0.501 kW/ton
(COP 7.02) at AHRI 550/590 rating conditions (6.7 °C leaving chilled water, 29.4 °C entering
condenser water). Chiller kWh = load / COP.

**Heat rejection.** The tower or dry cooler rejects load + chiller kWh. Tower fans and pumps
0.02 kW per kW rejected; dry-cooler fans 0.045.

**Water** (litres per kWh of IT energy):

```text
litres per kWh of heat evaporated = 3600 / latent heat (2429.8 kJ/kg at 30 °C) = 1.48
bleed factor                      = CoC / (CoC − 1), cycles of concentration CoC = 3
tower heat                        = chiller load + chiller kWh   (evaporative facility; 0 with a dry cooler)
WUE = (evaporative heat fraction + tower heat) × 1.48 × bleed factor
```

**Fans and distribution.** Air-handler fans move the air that carries the IT heat at dT:
kW per kW IT = (W/cfm) × cfm per kW / 1000, with 0.5 W/cfm and cfm per kW = 2118.88 /
(ρ cp dT). UPS losses = 1 / 0.95 − 1 of IT energy. PDU and transformer losses are not modelled.

```text
PUE = 1 + fans + chiller + heat rejection + UPS losses     (all per kWh IT)
```

| Parameter | Value | Source (details in `config/cooling.toml`) |
| --- | --- | --- |
| Supply air / temperature rise | 25 °C / 11 K | ASSUMPTION, inside ASHRAE recommended 18–27 °C |
| Max supply dew point | 17 °C | ASHRAE class A1 allowable maximum |
| Evaporative effectiveness | 0.85 | Brief; ASHRAE Handbook: 70 to over 95% |
| Cycles of concentration | 3 | FEMP water BMP #10: 2–4 |
| Chilled water | 12.8 °C (55 °F) | FEMP 2024 best practice |
| Tower / dry-cooler approach | 3.9 K / 11.1 K | FEMP 2024, ACEEE 2026 |
| Carnot fraction / COP cap | 0.57 / 10 | Calibrated to FEMP + AHRI / ASSUMPTION |
| Fans | 0.5 W/cfm | FEMP 2024 "Better" |
| Tower / dry-cooler auxiliaries | 0.02 / 0.045 kW per kW | ACEEE 2026 |
| UPS efficiency | 0.95 | FEMP 2024 |

## 5. Planner (`engine/planner.py`)

One linear program per policy over the 192-hour horizon, solved with CVXPY and HiGHS.

**Cost per kWh of IT energy in hour t** (brief, model 5; `engine/inputs.py`):

```text
κ[t] = PUE[t] × price[t]
     + WUE[t] × water price / 1000 × stress weight
     + PUE[t] × grid carbon[t] / 1000 × carbon price
stress weight = 1 + Aqueduct baseline water stress score (0–5)        (ASSUMPTION, D48)
```

Default carbon price $0 (D11), so with no water stress the cost is the electricity + water bill.
Carbon uses the high bound of the grid-carbon range (D34). The EPA social cost of carbon
($190/t, 2023 report) is a what-if scenario only.

**Variables** (hours t, batch cohorts a = the week's arrival hours, caps c, deadline D = 24 h):

| Variable | Meaning |
| --- | --- |
| y[t, c] ≥ 0 | share of hour t's interactive work at cap c; Σ_c y[t, c] = 1 |
| x[a, t, c] ≥ 0 | fraction of cohort a run in hour t at cap c, only for a ≤ t < a + D |
| late[a] ≥ 0 | fraction of cohort a not planned before its deadline |
| s[t] ≥ 0 | GPU-seconds by which hour t breaks capacity or headroom |

**Constraints.**

```text
Σ_{t,c} x[a, t, c] + late[a] = 1                              every cohort is planned
Σ_c y[t,c] G_peak[t,c] / u_max + Σ_{a,c} x[a,t,c] G_b[a,c] ≤ N × 3600 + s[t]
y[t, c] = 0 where cap c breaks the TTFT or TPOT target          (and caps the policy forbids)
```

- G_peak[t, c] = 12 × the busiest 5-minute step's interactive GPU-seconds in hour t at cap c,
  so the busiest step keeps headroom.
- u_max = 0.85 (maximum interactive utilisation).
- G_b[a, c] = cohort a's GPU-seconds at cap c.
- N = 64 GPUs.

**Objective (USD).**

```text
minimise Σ_t κ[t] × IT kWh[t]  +  1.0 Σ_t s[t]  +  0.1 Σ_a late[a] G_b[a, top]
         (+ 0.001 Σ_a Σ_t (t − a) × planned fraction × G_b[a, top]   for "run now" policies)
IT kWh[t] = fleet idle kWh + Σ busy GPU-seconds × (busy − idle) server W / 3.6e6
```

The penalties (USD per GPU-second at the highest cap, ASSUMPTION) are orders of magnitude
above any energy cost (~1e-4 USD per GPU-second) and ranked headroom > late > delay. The delay
term makes "run as soon as possible" a planner choice, so baseline and cap_only use the same
solver as the others.

## 6. Policies (`engine/policies.py`)

| Policy | Caps | Batch timing |
| --- | --- | --- |
| baseline | highest cap only | as soon as possible |
| cap_only | any allowed cap | as soon as possible |
| shift_only | highest cap only | anywhere before the deadline |
| stacked | from cap_only | from shift_only |
| joint (HeatShift) | any allowed cap | anywhere before the deadline |

**stacked** (D46) is the two knobs tuned separately. Batch timing comes from shift_only, which
assumes full power. Caps come from cap_only: in each hour, batch work gets cap_only's batch cap
mix for that hour (weighted by work), or its interactive mix if cap_only ran no batch work then.
Neither plan knows about the other, so stacked can plan more work into an hour than its caps
can serve; the simulator then carries it over.

## 7. Simulator (`engine/simulator.py`)

The plan is executed in 5-minute steps (D47):

1. **Interactive first**, new tokens plus any backlog, at the hour's planned cap mix. Demand above
   the fleet's capacity waits for the next step. Tokens count as **latency misses** in the
   share of the step's demand above u_max × capacity.
2. **Batch room** = capacity − interactive GPU-seconds / u_max.
3. **Batch work** becomes eligible in the hour the plan puts it in; work planned for its own
   arrival hour is released as it arrives. Eligible work runs earliest-deadline-first at its
   planned cap. Work the plan marked late becomes eligible at its deadline at the highest cap.
   Work that does not fit stays eligible; work served after its deadline counts as **late**.
4. **IT energy** per step = busy GPU-seconds × busy server W (per mode and cap) + idle
   GPU-seconds × idle server W.

**Energy attribution (D15, D47).** Metrics count the week's arrivals. Attributed IT energy = all
IT energy in week steps + only the extra energy (busy − idle) of the week's batch work run in
the lookahead. The lookahead's own interactive traffic uses capacity but is not counted.

## 8. Metrics (`engine/metrics.py`)

Per hour: facility kWh = attributed IT kWh × PUE; cooling and UPS kWh likewise; water = IT kWh ×
WUE. Per policy (D48):

- Totals: facility, IT, cooling and UPS kWh; water litres.
- **bill_usd** = electricity at the tariff + water at the local price: what a bill would show.
- **weighted_cost_usd** = electricity + water × stress weight + carbon × carbon price: what the
  planner minimises.
- Carbon kg at both bounds of the grid-carbon range; claims use the less favourable bound (D34).
- Facility kWh, cooling kWh, water L, $ and kg CO2 **per 1M output tokens** and **per 1B total
  tokens**. Token counts are the week's arrivals, the same for every policy.
- Tokens per facility watt (= tokens per joule), average PUE (facility / IT), peak facility kW.
- Interactive latency misses % (of the week's interactive tokens), batch late % (of the week's
  batch tokens), unserved tokens.
- Utilisation %, mean busy cap W, share of busy time at the highest cap.
- Provenance: GPU profile id, source and `is_synthetic`; `batch_labels_are_synthetic`;
  `simulated = True`.

## 9. Sanity check against published figures

The cooling model's PUE and WUE, at a constant IT load, next to published fleet averages.

<!-- SANITY:START (generated by `python -m heatshift.engine.sanity --write`; do not edit by hand) -->
| Site | Facility | PUE, week | WUE L/kWh, week | PUE, window | WUE L/kWh, window | Hours with chiller only, week |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Phoenix, Arizona | evaporative | 1.238 | 2.31 | 1.203 | 2.08 | 69% |
| Phoenix, Arizona | dry_cooler | 1.391 | 0.00 | 1.365 | 0.00 | 76% |
| The Dalles, Oregon | evaporative | 1.141 | 0.88 | 1.136 | 0.46 | 0% |
| The Dalles, Oregon | dry_cooler | 1.225 | 0.00 | 1.179 | 0.00 | 10% |
| Singapore | evaporative | 1.258 | 2.45 | 1.258 | 2.45 | 100% |
| Singapore | dry_cooler | 1.349 | 0.00 | 1.346 | 0.00 | 100% |

Simulated cooling model at a constant IT load, air path chosen by cost (D50); week = analysis week, window = 27 May - 31 Jul 2024 (site-local).
<!-- SANITY:END -->

Published figures (annual fleet averages):

| Operator | PUE | WUE, L/kWh IT | Source |
| --- | --- | --- | --- |
| Google, global fleet, 2025 | 1.09 | — | [Google data centers: efficiency](https://datacenters.google/efficiency/) |
| Meta, 2024 | 1.08 | 0.19 (withdrawal) | [Meta 2025 Environmental Data Index](https://sustainability.atmeta.com/asset/2025-environmental-data-index) |
| Microsoft, owned datacenters, FY25 | 1.17 | 0.27 | [Microsoft datacenter efficiency](https://datacenters.microsoft.com/sustainability/efficiency/) |
| US average, 2023 (LBNL) | about 1.4 | just over 0.36 (site) | [LBNL 2024 US Data Center Energy Usage Report](https://eta-publications.lbl.gov/publications/2024-lbnl-data-center-energy-usage-report), pp. 46–47 of the copy read |

These are **not like-for-like**, and the model should come out worse:

- The model runs a summer window at a hot, dry site (Phoenix), a hot, humid one (Singapore)
  and a mild one (The Dalles) during a hot week. The published figures are whole years across
  fleets that are mostly in milder climates.
- 100% outside air with *direct* evaporation and a 17 °C dew-point cap (ASHRAE A1 allowable).
  In Phoenix's July monsoon the cap stops evaporation after a few kelvin, so the chiller often
  runs alone. Fleets that use the wider A2 envelope or indirect evaporative cooling need the
  chiller less.
- Water counts evaporation plus bleed at 3 cycles of concentration. Operators that run more
  cycles or use recycled water report less.

## 10. What the tests check

Tests check rules, never which policy wins (`tests/test_engine_*.py`). Synthetic inputs run
in CI; the same rules run on the real inputs once `make data` has been run.

- Psychrometrics: Stull matches NCAR's published value (20 °C, 50% → 13.69934 °C); dew point at
  100% RH equals the air temperature; inputs outside Stull's range are refused.
- Cooling: cool dry air → free cooling, no water, no chiller; humid air (dew point > 17 °C) →
  chiller for all the heat; the dry cooler uses no water in any weather; evaporation never pushes
  supply air past the dew-point limit; energy and water terms add up; the COP calibration
  reproduces the FEMP rating anchor.
- Workload: labels never exceed the share and take API requests (and bursts) first; tokens are
  conserved; no batch work arrives in the lookahead; scaling hits the requested load.
- Planner and policies: interactive shares sum to 1; every cohort is fully planned and only
  inside its deadline window; caps that break latency targets never serve interactive work;
  baseline and shift_only use only the highest cap; capacity holds up to the slack; joint's LP
  optimum is no worse than its restrictions (a property of the formulation); stacked takes its
  timing from shift_only and its caps from cap_only.
- Simulator: tokens are conserved (served + unserved = arrived); GPU-seconds never exceed
  capacity; batch work is never served before it arrives; IT energy = idle fleet + busy
  GPU-seconds × (busy − idle) watts; an idle fleet draws idle power; overload carries a backlog
  and counts misses above the headroom; late work starts at its deadline at the highest cap.
- Metrics: facility = IT + cooling + UPS losses each hour; totals equal hourly sums; the
  planner's cost per IT kWh and the weighted cost are the same money; with no carbon price and
  no water stress the weighted cost equals the bill; results are labelled simulated and carry
  the GPU profile's provenance.

## 11. Forecasts and rolling-horizon planning (`engine/rolling.py`, `forecasting/`)

Sections 5–7 plan the whole week at once with a perfect forecast. Phase 5 (D55) asks how much
of that saving survives when the planner knows only what it could have known at the time.

**Rolling horizon.** At the start of every hour τ the planner solves the same linear program as
section 5 (same variables, constraints, costs and penalties; a test checks that the two give the
same optimum) over the window [τ, τ + 48 h), cut at the end of the horizon. The window is 48 h
so that every batch cohort that has arrived, or arrives in the next 24 h, has its whole deadline
window inside the plan (`config/forecast.toml`). The plan starts from the current state:

- cohorts that have arrived but are not fully released, with their real size and the fraction
  still unreleased; the cohort arriving now and the next 24 h of cohorts, with forecast sizes;
- interactive demand, its busiest 5-minute step and the planning cost per IT kWh, all forecast;
- work already released but not yet served, and work released late at its deadline, as a fixed
  load on the first hour.

Only hour τ's decisions are carried out, by the simulator (section 7) advanced one hour at a
time with the real traffic and weather (`simulator.Stepper`; `simulate` is the same loop for a
whole plan). Work the plan leaves late stays unreleased and starts at its deadline at the highest
cap, as in section 7. The window LP is built directly for HiGHS (highspy) so that 192 solves per
policy take about 3 s.

- **Baseline** needs no plan (it serves everything on arrival at the highest cap), so every mode
  uses the same baseline run.
- **Caps only, timing only, HeatShift** each re-plan every hour on their own trajectory.
- **Caps + timing (separate)** combines what the rolling caps-only and timing-only controllers
  actually did (`policies.stack`, as in section 6): neither knows about the other.

**What the planner is told** (`forecasting/site.py`, `forecasting/traffic.py`):

| Input | Forecast | Source |
| --- | --- | --- |
| Temperature, humidity | Archived ECMWF IFS 0.25° forecasts, issued N days before the valid hour, N = min(7, ⌊(L + 12) / 24⌋ + 1) for a lead of L hours. The 12 h margin (ASSUMPTION) allows for a run being computed and published. | Open-Meteo Previous Runs API (`data/README.md`) |
| Cooling, PUE, WUE | The cooling model of section 4 run on the forecast weather, air path chosen by cost on the forecast | `engine/cooling.py` |
| Electricity price | Known from the tariff | tariff tables |
| Grid carbon | Seasonal naive: the same hour on the latest day already observed, c[t − 24(⌊L/24⌋ + 1)] | EIA-930 |
| Traffic (5 series) | LightGBM or seasonal naive (the same hour one week earlier) | BurstGPT history |

The five traffic series are interactive prompt and output tokens, the busiest 5-minute step of
interactive tokens, and batch prompt and output tokens of the cohort arriving in each hour.
LightGBM (one model per series) is trained only on the trace's hours before the analysis week
(29 May–14 July on the aligned calendar), cut into Monday–Sunday weeks and labelled with the same
batch rule and share as the analysis week. Target: log1p of the hourly value. Features: hour of
day and weekday of the target hour, lead, the same hour one and two weeks earlier, the same hour
on the latest day already seen, the last observed hour, the mean of the last 24 h and of the same
24 h a week earlier. Settings are fixed in `config/forecast.toml` and were not tuned on the
analysis week. The trace is the same at every site, so the traffic forecast is too.

**Safety margin for traffic peaks (D63).** With a real traffic forecast the reserve constraint
of section 5 uses (1 + m) x the forecast busiest step instead of the forecast itself
(`rolling.with_peak_margin`); nothing else in the forecast changes. m = `peak_margin` in
`config/forecast.toml`; the perfect-forecast modes use m = 0. `make forecast` also sweeps m
(`[runs] peak_margin_sweep`) with both traffic forecasts at carbon price $0 and writes
`results/forecast_margin.parquet`. The default is the smallest swept m at which every planned
policy at every site misses the latency target for less than 0.005% of interactive tokens with
the LightGBM forecast; the report computes this and states whether the config matches it.

**Modes reported** (`experiments/forecast_benchmark.py`, `make forecast`), at the default point
of the benchmark and carbon prices $0 and $190/t:

- *perfect*: one plan for the week, perfect forecast (the Phase 4 result);
- *rolling_perfect*: re-planned every hour with a perfect forecast (isolates the window);
- *rolling_lightgbm*, *rolling_seasonal_naive*: re-planned every hour with the real weather and
  carbon forecasts above and that traffic model.

"Kept" is the change against the baseline in that mode divided by the change with a perfect
forecast and one plan for the week. Forecast accuracy is reported as WAPE (sum of absolute
errors / sum of actual values) for traffic, carbon and the planning cost, and as mean absolute
error for the weather against ERA5 (the weather the facility is simulated with).

**What the tests check** (`tests/test_rolling.py`): the window LP equals the full planner on the
same inputs; tokens are conserved and capacity holds under perfect and wrong forecasts and with
a peak margin; the margin must be ≥ 0 and changes only the busiest-step forecast; every
cohort is fully released and never before it arrives; timing-only uses only the highest cap; the
simulator refuses hours out of order or an unfinished result; a forecast never uses a weather run
issued after the decision or a carbon or traffic value from the future; the forecast models run
and return finite values. As elsewhere, no test checks which mode saves more.
