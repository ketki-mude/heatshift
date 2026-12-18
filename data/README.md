# Data

Nothing in `data/raw/` or `data/processed/` is committed. One command downloads, cleans,
validates and loads everything:

```bash
make data                 # needs OPENEI_API_KEY and EIA_API_KEY in .env (see .env.example)
make data ARGS=--force    # download every source again instead of using data/raw/ caches
```

Outputs:

- `data/processed/<table>.parquet`, one file per table
- `data/heatshift.duckdb`, the same tables in DuckDB, each with a table comment
- the run ends with the validation checks in `src/heatshift/ingestion/validate.py` and fails if
  any check fails; `make test` runs them again on the processed data

All timestamps are hour-start, naive datetimes: `ts_utc` in UTC, `ts_local` in the site's wall
clock time. All source parameters (URLs, pinned versions, checksums, emission factors, tariff ids)
live in [`config/data.toml`](../config/data.toml) and [`config/sites.toml`](../config/sites.toml).

## Tables

| Table | One row per | Main columns |
| --- | --- | --- |
| `requests` | request | `trace`, `t_offset_s`, `aligned_local_time`, `model`, `log_type`, `request_tokens`, `response_tokens`, `failed` |
| `trace_alignment` | (one row) | how BurstGPT is mapped onto the calendar (see below) |
| `weather` | site x hour | `temp_c`, `rh_pct`, `grid_latitude`, `grid_longitude` |
| `prices` | site x hour | `price_usd_per_kwh`, `tariff_period`, `tariff_id` |
| `carbon` | site x hour | `kg_co2_per_kwh`, `resolution` (`hourly` / `annual_average`), `is_imputed`, `share_other` |
| `grid_generation` | BA x hour x fuel | `mwh` (EIA-930 net generation) |
| `sites` | site | location, timezone, grid region, tariff, `water_price_usd_per_m3`, Aqueduct water stress |
| `gpu_profile` | model x power cap x batch size | throughput, TTFT, TPOT, power. **PLACEHOLDER** until Phase 2 |
| `sources` | input | URL, licence, citation, SHA-256 of the raw file, retrieval time, notes |

**Provenance.** Every data table has a `source` column whose values appear in the `sources`
table, and an `is_synthetic` flag. Only `gpu_profile` is synthetic today.

## Sources

### BurstGPT: main AI traffic trace

- **What:** request timestamps, token counts, model (`ChatGPT` = GPT-3.5, `GPT-4`) and log type
  (`API log` / `Conversation log`) from an Azure OpenAI GPT service. We use `BurstGPT_1.csv`
  (the first two months) from release v2.0, pinned by SHA-256.
- **Link:** https://github.com/HPMLL/BurstGPT (release v2.0)
- **Licence:** CC BY 4.0
- **Citation:** Wang, Y., Chen, Y., Li, Z., et al. *BurstGPT: A Real-World Workload Dataset to
  Optimize LLM Serving Systems.* KDD '25. https://doi.org/10.1145/3711896.3737413
- **Cleaning:** no rows are dropped. Failed requests (response tokens = 0, as the README defines
  them) are kept with `failed = true`. The pipeline checks request + response = total tokens.
- **Calendar alignment (an assumption).** Timestamps are seconds from midnight of the trace's
  first day in local time, with no date. The pipeline:
  1. infers the weekday of trace day 0 from *conversation* requests (human chat traffic dips at
     weekends; API traffic is dominated by bursts): the two consecutive weekday slots with the
     lowest median daily count are taken as Saturday and Sunday;
  2. maps the latest full Monday–Sunday trace week that still has 24 hours of trace after it onto
     15–21 July 2024. This rule does not look at volume, and it leaves the earlier weeks as
     forecasting history;
  3. treats the aligned times as site-local wall-clock time.

  The result is in the `trace_alignment` table and the `sources` note.
- **Batch vs interactive:** the trace does not say which requests could be deferred. The
  `log_type` column does separate API from conversation requests, so Phase 3 will draw the batch
  share from API requests first (decision D12). That label is synthetic.

### Azure LLM Inference Trace 2023: second source of token sizes

- **What:** context and generated token counts for a one-hour sample of the code and conversation
  services, collected on 11 Nov 2023. Used for token-size distributions only, not aligned to the
  calendar.
- **Link:** https://github.com/Azure/AzurePublicDataset, `AzureLLMInferenceDataset2023.md`; files
  pinned to commit `7909210`
- **Licence:** CC BY 4.0
- **Citation:** Patel, P., Choukse, E., Zhang, C., Shah, A., Goiri, Í., Maleki, S., Bianchini, R.
  *Splitwise: Efficient generative LLM inference using phase splitting.* ISCA 2024.

### Open-Meteo Historical Weather API: temperature and humidity

- **What:** hourly 2 m air temperature (°C) and relative humidity (%) for each site, 27 May to
  31 July 2024, from the **ERA5** reanalysis (0.25°, about 25 km). A fixed model is requested
  instead of "best match" so the same request returns the same data later. Values are
  instantaneous at the top of each hour, for the nearest grid cell (stored in `grid_latitude` and
  `grid_longitude`).
- **Link:** https://open-meteo.com/en/docs/historical-weather-api (no API key needed)
- **Licence:** CC BY 4.0 (Open-Meteo). Contains modified Copernicus Climate Change Service
  information.
- **Citation:** Zippenfenig, P. (2023). *Open-Meteo.com Weather API.* Zenodo.
  https://doi.org/10.5281/ZENODO.7970649; Hersbach, H. et al. (2023). *ERA5 hourly data on single
  levels from 1940 to present.* ECMWF. https://doi.org/10.24381/cds.adbb2d47

### OpenEI Utility Rate Database: US electricity tariffs

- **Link:** https://openei.org/wiki/Utility_Rate_Database (API key: `OPENEI_API_KEY`)
- **Licence:** CC0 ("Content is available under Creative Commons Zero unless otherwise noted")
- **Citation:** OpenEI U.S. Utility Rate Database.
- **Use:** energy charges only (first-tier rate plus adjustment, $/kWh), expanded hour by hour
  from the tariff's 12 x 24 weekday and weekend schedules. Demand ($/kW) and fixed charges are
  left out on purpose (decision D13). Public holidays are not applied, because URDB does not
  encode them. Prices exclude sales tax.
- **Phoenix:** Arizona Public Service, *Extra Large General Service TOU (E-35) Primary*
  ([URDB 6557fbbf0a0b393f9801e6e0](https://apps.openei.org/USURDB/rate/view/6557fbbf0a0b393f9801e6e0)),
  effective 1 Jun 2023 to 28 Feb 2025. Rule used to choose it: the utility's largest-customer
  time-of-use tariff in force on 15 July 2024. E-35 is for customers of at least 3,000 kW, the
  size of a data-centre site. OpenEI's location lookup returns APS for the Phoenix coordinates.
- **The Dalles:** Northern Wasco County PUD, *Commercial Primary Service, Schedule 300*
  ([URDB 539fb7f0ec4f024bc1dc11c7](https://apps.openei.org/USURDB/rate/view/539fb7f0ec4f024bc1dc11c7)),
  a flat rate. **Caveat:** the PUD's URDB entries date from 2013. The PUD's own Schedule 300
  energy charge for bills after 1 May 2024 is $0.03780/kWh, about 11% higher
  ([rate schedule PDF](https://www.nwascopud.org/wp-content/uploads/Tariff-Rate-Schedule-effective-January-1st-and-May-1st-2024-12.05.23.pdf)).
  Open question in `docs/decisions.md`.

### SP Group regulated tariff: Singapore electricity price (representative tariff)

- **What:** the *High Tension Large (HTL)* supply tariff for 1 July to 30 September 2024, before
  GST: peak (7:00–23:00) 26.83 ¢/kWh and off-peak (23:00–7:00) 17.37 ¢/kWh, in Singapore cents.
  Read from the tariff table in SP Group's release. Converted to USD at 1.336 SGD/USD, the US
  IRS 2024 yearly average. Contracted-capacity charges are excluded, like US demand charges, and
  peak hours are applied every day.
- **Link:** [SP Group release "Electricity Tariff Revision for the Period 1 July to 30 Sep 2024"](https://www.spgroup.com.sg/about-us/media-resources/news-and-media-releases/Electricity-Tariff-Revision-for-the-Period-1-April-to-30-June-2025)
  (SP Group's URL is mislabelled; the page is the Q3 2024 release);
  [IRS yearly average exchange rates](https://www.irs.gov/individuals/international-taxpayers/yearly-average-currency-exchange-rates)
- **Licence:** published tariff (SP Group media release)
- **Why this one:** it is the regulated, published time-of-use tariff for large non-residential
  customers. The wholesale price (USEP) covers energy only and its half-hourly series now sits
  behind a login.

### EIA-930 Hourly Electric Grid Monitor: US grid carbon intensity

- **What:** hourly net generation (MWh) by fuel type for the site's balancing authority:
  **AZPS** (Arizona Public Service) for Phoenix and **BPAT** (Bonneville Power Administration)
  for The Dalles. Route `electricity/rto/fuel-type-data` of EIA API v2. Raw rows are stored in
  `grid_generation`.
- **Link:** https://www.eia.gov/opendata/ (API key: `EIA_API_KEY`)
- **Licence:** public domain (US government work; https://www.eia.gov/about/copyrights_reuse.php)
- **Citation:** U.S. Energy Information Administration, *Hourly Electric Grid Monitor* (Form
  EIA-930).
- **Timestamps:** the API labels each hour with the UTC time at the **end** of the hour. This was
  checked against the EIA-930 bulk files, whose column is "UTC Time at End of Hour": AZPS net
  generation for the hour ending 08:00 UTC on 15 July 2024 is the same value in both. The
  pipeline shifts every label back one hour so all tables use hour-start times.
- **Intensity (generation-based):** kg CO₂/kWh = Σ(generation × emission factor) / Σ generation
  over generating fuel types. Emission factors from the
  [EIA FAQ](https://www.eia.gov/tools/faqs/faq.php?id=74&t=11) (2023 data, last updated 11 Dec
  2024): coal 2.31, natural gas 0.96, petroleum 2.46 lb CO₂/kWh, for utility-scale plants
  including CHP. Nuclear, hydro, solar, wind, geothermal and "other" count as zero-carbon.
  Storage and unknown types are left out of both sums. Negative generation (station use) is
  clipped to zero. A fuel code missing from `config/data.toml` stops the run. Interior gaps of up
  to 3 hours are interpolated and flagged in `is_imputed`.
- **Caveats:** imports from other regions are not counted. "Other" (`OTH`) is counted as zero;
  in AZPS it reaches about 15% of generation in some hours (`carbon.share_other`), so Phoenix's
  intensity may be understated.

### Singapore grid emission factor

- **What:** 0.402 kg CO₂/kWh for 2024, the average operating margin published by the Energy Market
  Authority, applied to every hour. Singapore publishes no hourly series.
- **Link:** [National Climate Change Secretariat, Power sector](https://www.nccs.gov.sg/singapores-climate-action/mitigation-efforts/power/):
  "Singapore's Grid Emission Factor … has fallen from 0.409 kgCO2/kWh in 2019 to 0.402 kgCO2/kWh
  in 2024."
- **Licence:** published statistic (Singapore Government)

### Water prices

Converted to USD per m³ in `src/heatshift/ingestion/sites.py` with exact unit definitions
(1 CCF = 2.8316846592 m³; 1,000 US gal = 3.785411784 m³). All before tax.

| Site | Published price | Source |
| --- | --- | --- |
| Phoenix | $5.26/CCF volume charge (High Season, Jun–Sep, inside city, includes the raw-water component) + $0.62/CCF environmental charge + $0.0049/CCF state WQARF fee | City of Phoenix [rates effective 1 Mar 2024](https://web.archive.org/web/20240330112408/https://www.phoenix.gov/waterservicessite/Documents/Rates_Effective_March_2024.pdf) and [environmental charges](https://web.archive.org/web/20240714072755/https://www.phoenix.gov/waterservices/customerservices/rateinfo) (archived copies; the city's site has moved) |
| The Dalles | $3.61 per 1,000 gal (commercial, above 5,000 gal per month) | City of The Dalles [Fee Schedule effective 9 Jan 2024](https://ormswd2.synergydcs.com/HPRMWebDrawer/Record/6557416/File/document) |
| Singapore | S$2.94/m³ = tariff S$1.29 + Water Conservation Tax S$0.65 + Waterborne Tax S$1.00 (non-domestic, from 1 Apr 2024) | [PUB press release, Sep 2023](https://www.pub.gov.sg/Resources/News-Room/PressReleases/2023/09/Water-price-To-rise-from-April-2024-Government-to-provide-support) |

Phoenix's July rate is used for the whole data window (May is Medium Season, $4.81/CCF).

### WRI Aqueduct 4.0: water stress

- **What:** baseline annual water stress (`bws_raw`, `bws_score` 0–5, label) for each site's
  sub-basin, entered by hand in `config/sites.toml` with each row's `string_id`, so it can be
  checked in the official CSV (`Aqueduct40_baseline_annual_y2023m07d05.csv`).
  - Phoenix (`772221-USA.3_1-1628`): Extremely High
  - The Dalles (`782300-USA.38_1-1236`): Low
  - Singapore (`444055-SGP.3_1-2336`): Low, **but not representative** (see below)

  The sub-basin for each coordinate was found once with WRI's public Carto SQL point lookup.
  The values come from the official CSV.
- **Link:** https://www.wri.org/data/aqueduct-global-maps-40-data (zip:
  https://files.wri.org/aqueduct/aqueduct-4-0-water-risk-data.zip)
- **Licence:** CC BY 4.0 (https://github.com/wri/Aqueduct40)
- **Citation:** Kuzma, S., Bierkens, M.F.P., Lakshman, S., Luo, T., Saccoccia, L., Sutanudjaja,
  E.H., Van Beek, R. (2023). *Aqueduct 4.0: Updated decision-relevant global water risk
  indicators.* Technical Note. WRI. https://doi.org/10.46830/writn.23.00061
- **Singapore caveat:** its sub-basin is mostly southern Johor (Malaysia). Aqueduct does not model
  Singapore's imported water, NEWater or desalination, and WRI's own country ranking gives
  Singapore no data. How to weight Singapore's water use is an open question in
  `docs/decisions.md`.

### GPU profile: PLACEHOLDER

`gpu_profile` is **not measured**. It is built from
[`config/gpu_placeholder.toml`](../config/gpu_placeholder.toml) for Qwen3-8B (BF16) on an A100
80GB SXM:

- throughput scales as (cap / 400 W)^0.4, as the brief specifies;
- the starting values are rough estimates from the GPU's memory bandwidth and compute specs;
- power caps run from 150 to 400 W, batch sizes from 1 to 128;
- average power equals the cap; temperature is not modelled.

Every row has `is_synthetic = true` and a `source` starting with `PLACEHOLDER`. The Phase 2
profiler replaces it with measurements. Published A100 measurements suggest capping costs less
throughput than the 0.4 exponent implies; see the note in the config file.
