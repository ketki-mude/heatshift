# Deploying HeatShift

The live demo is the dashboard on **GitHub Pages: https://ketki-mude.github.io/heatshift/**. It
is a static site with no backend. The dashboard reads a static export of the committed results
(`ui/public/data/`, D66), and `.github/workflows/pages.yml` builds and publishes it on every push
to `main`.

Everything else in this guide is optional: the API on Render or Cloud Run, and the dashboard on
Vercel, Netlify or in a container. Their configs (`render.yaml`, `deploy/cloudrun/cloudbuild.yaml`,
`ui/vercel.json`, `netlify.toml`, `docker/`) are ready to use, but nothing is deployed to them.

## What gets deployed

| Piece | What it is | Where |
| --- | --- | --- |
| Dashboard (`ui/`) | Static React app. Reads `ui/public/data/` by default, or a live API when built with `VITE_API_URL` | **GitHub Pages** (live demo). Optional: Vercel, Netlify, or the nginx image `docker/ui.Dockerfile` |
| Static data (`ui/public/data/`) | The API's responses over the committed `results/`, saved as JSON files and committed | Inside every dashboard build |
| API (`src/heatshift/api/`) | Read-only FastAPI over the committed `results/` | Locally (`make api`, `make dev`, `make demo`). Optional: Render or Google Cloud Run (`docker/api.Dockerfile`) |

No piece runs a simulation or downloads data, so **none of them needs the EIA or OpenEI keys**.
The images contain only what they serve; `.dockerignore` keeps `.env`, `data/` and the git
history out of the build context. CI builds and smoke-tests both images on every push
(`.github/workflows/ci.yml`, job `docker`) without pushing them anywhere.

## GitHub Pages (the live demo)

**One-time setup:** in the repository on GitHub, open **Settings > Pages** and under **Build and
deployment** set **Source** to **GitHub Actions**. No account, secret or API key is needed.

After that, every push to `main` runs `.github/workflows/pages.yml`:

1. It checks that `ui/public/data/` matches a fresh export of `results/`
   (`python -m heatshift.api.export --check`). Stale data stops the deploy.
2. It builds the dashboard under the site's base path, `/heatshift/` (`HEATSHIFT_BASE_PATH`, taken
   from the Pages settings), so assets and data load from `https://ketki-mude.github.io/heatshift/`.
3. It publishes `ui/dist` to GitHub Pages (job `Deploy`, environment `github-pages`).

To redeploy without a push, open **Actions > Pages > Run workflow**.

Check: the page shows the SIMULATED and PROVISIONAL labels, and the browser's network tab shows
requests only to `/heatshift/data/*.json` (no API).

## The static data

`make ui-data` writes `ui/public/data/` with `src/heatshift/api/export.py`. `make benchmark`,
`make forecast` and `make report` rewrite it along with RESULTS.md and the README results, so it
stays in step with `results/`. Commit the two together.

Each file is the API's own response to one request, saved byte for byte, so it carries the same
labels (SIMULATED, PROVISIONAL, synthetic batch labels) as the API:

| File | API request |
| --- | --- |
| `meta.json` | `/api/meta` |
| `carbon-sweep.json` | `/api/carbon-sweep` |
| `sensitivity.json` | `/api/sensitivity` |
| `forecast.json` | `/api/forecast` (only when forecast results exist) |
| `grid/<site>_<load>_<share>.json` | `/api/summary?run_group=grid&site_id=…&load=…&batch_share=…`, one per grid point |
| `hourly/<run id>.json` | `/api/hourly?run_id=…&policy=baseline&policy=joint`, one per carbon-sweep run (`:` in the run id becomes `_`) |

The dashboard maps its requests to these names in `ui/src/lib/api.ts` (`staticPath`) and refuses
any request that was not exported. Two tests keep the sides in step:
`tests/test_static_export.py` fails if the committed files differ from `results/`, and
`ui/src/lib/api.test.ts` fails if the dashboard could ask for a file that does not exist.

## Environment variables

| Variable | Where | Meaning |
| --- | --- | --- |
| `VITE_API_URL` | Dashboard build | Empty (default): read the static data. A URL: call that API. `/`: the API on the same origin (`make dev`, `make demo`). |
| `HEATSHIFT_BASE_PATH` | Dashboard build | Path the site is served under. Default `/`; the Pages workflow sets `/heatshift/`. |
| `HEATSHIFT_CORS_ORIGINS` | API | Comma-separated origins allowed to call the API from a browser. Empty: no cross-origin calls. |
| `PORT` | API, nginx image | Port to listen on. Render and Cloud Run set it. Default 8000 (API), 8080 (nginx). |
| `HEATSHIFT_RESULTS_DIR` | API | Results folder. The image sets `/app/results`. |
| `HEATSHIFT_UI_DIR` | API | A built dashboard to serve at `/` (used by `make demo`). Unset in the image. |

## Optional: the API on a host

Only needed to offer the API itself, or to run the dashboard against a live API:

1. Deploy the API (Render or Cloud Run, below). Note its URL, for example
   `https://heatshift-api.onrender.com`.
2. Build the dashboard with `VITE_API_URL` set to that URL.
3. Set `HEATSHIFT_CORS_ORIGINS` on the API to the dashboard's origin, for example
   `https://ketki-mude.github.io`, and redeploy or restart the API.
4. Check: `<api>/api/health` returns `{"status": "ok", ...}`; `<api>/api/docs` lists the
   endpoints; the dashboard shows the labels; the browser console shows no CORS errors.

### API on Render

1. In Render, choose **New > Blueprint** and connect the GitHub repository. Render reads
   `render.yaml`: one Docker web service built from `docker/api.Dockerfile`, health check
   `/api/health`, auto-deploy off.
2. When asked, set `HEATSHIFT_CORS_ORIGINS` (it can be filled in after the dashboard exists).
3. On the free plan the service sleeps when idle, so the first request after a pause is slow.

### API on Google Cloud Run

Needs a Google Cloud project with billing, the `gcloud` CLI, and the Cloud Build, Artifact
Registry and Cloud Run APIs enabled.

```bash
gcloud artifacts repositories create heatshift --repository-format=docker --location=europe-west1
gcloud builds submit --config deploy/cloudrun/cloudbuild.yaml \
  --substitutions=_REGION=europe-west1,_REPO=heatshift,_CORS=https://<dashboard-origin>
```

Cloud Build builds `docker/api.Dockerfile`, pushes it to Artifact Registry and deploys the
service `heatshift-api` with public access and 512 MiB of memory. Cloud Run sets `PORT`; the
image listens on it.

## Optional: the dashboard on another host

Each of these builds the same static site as GitHub Pages, served at `/`. No environment variable
is needed; add `VITE_API_URL` only to call a deployed API instead of the static data.

### Vercel

1. **Add New > Project**, import the repository, and set **Root Directory** to `ui`. Vercel reads
   `ui/vercel.json` (Vite, `npm ci`, `npm run build`, output `dist`).
2. Deploy.

### Netlify

1. **Add new site > Import an existing project** and pick the repository. Netlify reads
   `netlify.toml` at the root (base `ui`, Node 24, publish `dist`).
2. Deploy.

### Container

```bash
docker build -f docker/ui.Dockerfile -t heatshift-ui .   # static data, no API
docker run -p 8080:8080 heatshift-ui
```

Add `--build-arg VITE_API_URL=https://<api-host>` to the build to call an API instead.

## Updating the results

`make benchmark` and `make forecast` need `make data` and the API keys, locally. They rewrite
`results/` and `ui/public/data/`; commit both. The push to `main` redeploys GitHub Pages. A
deployed API bakes `results/` into its image, so redeploy it too.

## Locally, without deploying

```bash
make demo   # installs, builds the dashboard, serves it with the API at http://127.0.0.1:8000
make dev    # API on :8000 and the dashboard with hot reload on :5173, calling the API
make ui-build && npm --prefix ui run preview   # the static site alone, as on Pages, on :4173
```
