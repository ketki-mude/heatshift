# HeatShift task runner. Run `make help` for the list of targets.
# Targets marked "(Phase N)" are stubs until that phase is built; they exit with an error
# so a stub can never be mistaken for a real run.

.DEFAULT_GOAL := help
.PHONY: help install test lint fmt check data profile benchmark forecast report api ui-data ui-install ui-check ui-build dev demo screenshots clean

UV ?= uv

help:  ## Show this help
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  make %-12s %s\n", $$1, $$2}'

install:  ## Create .venv and install the package with dev tools
	$(UV) sync

test:  ## Run the test suite
	$(UV) run pytest

lint:  ## Check style and lint rules (what CI runs)
	$(UV) run ruff check .
	$(UV) run ruff format --check .

fmt:  ## Auto-fix lint issues and format the code
	$(UV) run ruff check --fix .
	$(UV) run ruff format .

data:  ## Download, clean and validate all data -> data/processed/*.parquet + data/heatshift.duckdb
	$(UV) run python -m heatshift.ingestion $(ARGS)

profile:  ## GPU power-cap x batch sweep on a GPU machine; ARGS="--model ... [--check-only]" (docs/profiling.md)
	$(UV) run --extra profile python -m heatshift.profiler.run_profile $(ARGS)

benchmark:  ## Run the benchmark grid -> results/, RESULTS.md, README results, ui/public/data (needs make data)
	$(UV) run python -m heatshift.experiments.benchmark $(ARGS)

forecast:  ## Re-plan hourly with real forecasts -> results/forecast_*, RESULTS.md, ui/public/data (needs make data)
	$(UV) run python -m heatshift.experiments.forecast_benchmark $(ARGS)

report:  ## Rebuild figures, RESULTS.md, README results and ui/public/data from results/ (no data needed)
	$(UV) run python -m heatshift.experiments.benchmark --report-only

api:  ## Serve the API on http://127.0.0.1:8000 (docs at /api/docs)
	$(UV) run python -m heatshift.api $(ARGS)

ui-data:  ## Export the dashboard's static data from results/ -> ui/public/data (committed; D66)
	$(UV) run python -m heatshift.api.export $(ARGS)

ui-install:  ## Install the dashboard's npm packages (exact versions from package-lock.json)
	npm --prefix ui ci --no-audit --no-fund

ui-check:  ## Lint, format check, typecheck and test the dashboard (what CI runs)
	npm --prefix ui run lint
	npm --prefix ui run format:check
	npm --prefix ui run typecheck
	npm --prefix ui test

ui-build:  ## Build the static dashboard -> ui/dist (reads ui/public/data, no backend needed)
	npm --prefix ui run build

check: lint test ui-check  ## Everything CI checks: Python lint + tests, dashboard lint + tests

dev:  ## API (:8000, reload) and dashboard (:5173, hot reload, calls the API) together; Ctrl-C stops both
	@test -d ui/node_modules || npm --prefix ui ci --no-audit --no-fund
	@$(UV) run python -m heatshift.api --reload & api=$$!; \
	trap 'kill $$api 2>/dev/null' EXIT INT TERM; \
	VITE_API_URL=/ npm --prefix ui run dev

demo:  ## One command: install, build the dashboard (API mode), serve both at http://127.0.0.1:8000
	$(UV) sync --locked
	npm --prefix ui ci --no-audit --no-fund
	VITE_API_URL=/ npm --prefix ui run build
	$(UV) run python -m heatshift.api

screenshots:  ## Dashboard screenshots -> docs/images/ (needs Chrome; run `make ui-build` first)
	$(UV) run python scripts/screenshots.py $(ARGS)

clean:  ## Remove caches and build output (keeps data/ and .venv)
	rm -rf .pytest_cache .ruff_cache build dist
	find . -name __pycache__ -type d -prune -not -path './.venv/*' -exec rm -rf {} +
