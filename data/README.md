# Data

Nothing in `data/raw/` or `data/processed/` is committed. Scripts download and rebuild everything:

```bash
make data   # implemented in Phase 1
```

Phase 1 will document each source here with its link, licence and citation:

| Use | Source | Status |
| --- | --- | --- |
| AI traffic (main trace) | BurstGPT | Phase 1 |
| AI traffic (token sizes) | Azure LLM Inference Trace 2023 | Phase 1 |
| Weather (hourly temperature, humidity) | Open-Meteo historical API | Phase 1 |
| Electricity price (time-of-use) | OpenEI Utility Rate Database | Phase 1 |
| Grid carbon (US) | EIA-930 via the EIA API | Phase 1 |
| Water stress weights | WRI Aqueduct | Phase 1 |
