# HeatShift dashboard

React + TypeScript + Vite + Tailwind CSS + shadcn/ui-style components (Radix) + Recharts +
TanStack Query. It reads the committed results as the HeatShift API (`src/heatshift/api/`)
serves them: by default from the API's responses saved as static files in `public/data/`
(`make ui-data`, D66), so it runs on GitHub Pages with no backend; with `VITE_API_URL` set at
build time, from a live API. It never computes a result itself. Every label (SIMULATED,
PROVISIONAL, synthetic batch labels) comes with the responses, chosen from the flags of the rows
on screen.

The page is a story in sections (`src/components/story/`), with the detailed charts folded under
"For experts" (`src/components/`). Sentences that make a claim are chosen from the data in
`src/lib/story.ts`, so they fall back to neutral wording if the results change.

```bash
make dev          # from the repo root: API on :8000 and this app on :5173 (proxied /api)
npm run dev       # this app alone on :5173, reading public/data
npm run lint      # ESLint
npm run format:check
npm run typecheck
npm test          # Vitest + React Testing Library
npm run build     # -> dist/, the static site (served by the API at / when present)
```

Build-time settings: `VITE_API_URL` empty (default) reads `public/data`; a URL calls that API;
`/` calls the API on the same origin (`make dev`, `make demo`). `HEATSHIFT_BASE_PATH` sets the
path the site is served under (`/heatshift/` on GitHub Pages). Deployment:
[docs/deploy.md](../docs/deploy.md).
