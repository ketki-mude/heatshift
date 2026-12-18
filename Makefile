# HeatShift task runner. Run `make help` for the list of targets.
# Targets marked "(Phase N)" are stubs until that phase is built; they exit with an error
# so a stub can never be mistaken for a real run.

.DEFAULT_GOAL := help
.PHONY: help install test lint fmt data profile benchmark dev clean

UV ?= uv

help:  ## Show this help
	@grep -E '^[a-z]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  make %-10s %s\n", $$1, $$2}'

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

benchmark:  ## Run the policy benchmark grid and write results/ (Phase 4)
	@echo "make benchmark: not implemented yet (Phase 4)" >&2; exit 1

dev:  ## Run the API and UI dev servers (Phase 6)
	@echo "make dev: not implemented yet (Phase 6)" >&2; exit 1

clean:  ## Remove caches and build output (keeps data/ and .venv)
	rm -rf .pytest_cache .ruff_cache build dist
	find . -name __pycache__ -type d -prune -not -path './.venv/*' -exec rm -rf {} +
