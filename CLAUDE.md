# HeatShift: working rules for Claude

Heat-aware LLM inference orchestrator. Portfolio project: credibility depends on honesty.

## How we work

- Build in phases (0–7, see the README roadmap). At the end of EACH phase: run the tests,
  summarise what was built, list assumptions, then STOP for review before the next phase.
- Small, focused commits with clear messages. Never push unless asked.
- Ask before adding any dependency that is not already in `pyproject.toml` or the fixed tech
  stack. Do NOT use PostgreSQL, Kafka, Kubernetes, Redis, Next.js, CP-SAT or RL.
- Secrets come only from environment variables (`.env`, git-ignored; `.env.example` committed).
  The EIA and OpenEI keys travel as URL parameters: never print request URLs or enable httpx
  INFO logging; use `heatshift.ingestion.common.get` and `configure_logging`.
- Agreed decisions and open questions are logged in `docs/decisions.md`. Add new ones there.

## Honesty rules

- Never invent or hard-code result numbers. Every number in the README, charts or UI comes from a
  script that produces it (README results live between generated markers).
- Any placeholder or synthetic input (e.g. the placeholder GPU profile) is labelled as such in
  code, charts and UI, driven by the `source` / `is_synthetic` columns.
- Do not claim novelty: HeatShift combines published ideas (see README, Related work).
- Tests check correctness (conservation, capacity, energy balance), never desired results.

## Commands

```bash
make install   # uv sync
make test      # uv run pytest
make lint      # ruff check + ruff format --check (what CI runs)
make fmt       # auto-fix
make data      # download + validate all inputs (needs .env keys)
make profile ARGS="--model Qwen/Qwen3-8B --check-only"   # GPU machine only (docs/profiling.md)
uv run python -m heatshift.engine --site phoenix --load 0.8 --batch-share 0.30   # one scenario
uv run python -m heatshift.engine.sanity --write   # regenerate the PUE/WUE table in docs/method.md
make forecast  # Phase 5 rolling-horizon runs (needs make data)
make check     # Python lint + tests and dashboard lint/format/typecheck/tests (what CI runs)
make dev       # API on :8000 + dashboard on :5173;  make demo = build and serve both on :8000
make ui-data   # results/ -> ui/public/data, the static dashboard data (GitHub Pages, D66)
```

Engine method and parameters: `docs/method.md`. Engine tests check rules (conservation,
capacity, energy balance), never which policy wins.

The profiler changes the GPU power limit and must always restore it (`--restore` after a hard
kill). vLLM runs only from the Docker image pinned by digest in `config/profile.toml`.

macOS needs `brew install libomp` for LightGBM. Pytest markers: `data` (needs `make data`),
`gpu` (needs NVIDIA GPU), `slow`.

## Layout

Python package in `src/heatshift/` (ingestion, profiler, engine, experiments, forecasting, api).
Parameters in `config/*.toml` with a source comment on each value. Data in `data/raw` and
`data/processed` is git-ignored and rebuilt by scripts.
