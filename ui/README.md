# HeatShift dashboard

React + TypeScript + Vite + Tailwind CSS + shadcn/ui-style components (Radix) + Recharts +
TanStack Query. It reads the HeatShift API (`src/heatshift/api/`), which serves the committed
results; it never computes a result itself. Every label (SIMULATED, PROVISIONAL, synthetic batch
labels) comes from the API, chosen from the flags of the rows on screen.

The page is a story in sections (`src/components/story/`), with the detailed charts folded under
"For experts" (`src/components/`). Sentences that make a claim are chosen from the data in
`src/lib/story.ts`, so they fall back to neutral wording if the results change.

```bash
make dev          # from the repo root: API on :8000 and this app on :5173 (proxied /api)
npm run lint      # ESLint
npm run format:check
npm run typecheck
npm test          # Vitest + React Testing Library
npm run build     # -> dist/ (served by the API at / when present, see `make demo`)
```

`VITE_API_URL` (build time) points the app at an API on another origin; leave it empty when the
API serves the app. Deployment: [docs/deploy.md](../docs/deploy.md).
