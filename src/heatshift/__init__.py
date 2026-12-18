"""HeatShift: heat-aware LLM inference orchestration (simulation and planning).

Subpackages:
    ingestion    download and clean public data -> Parquet -> DuckDB   (Phase 1)
    profiler     GPU power-cap x batch-size profiling against vLLM      (Phase 2)
    engine       workload, GPU, cooling, planner, policies, simulator   (Phase 3)
    experiments  benchmark grid, figures, RESULTS.md generator          (Phase 4)
    forecasting  traffic and cooling-cost forecasts                     (Phase 5)
    api          FastAPI app                                            (Phase 6)
"""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("heatshift")
except PackageNotFoundError:  # running from a source tree without installing
    __version__ = "0.0.0+unknown"
