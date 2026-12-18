# Deploying HeatShift

Nothing in this repository deploys itself. This guide and the config files (`render.yaml`,
`deploy/cloudrun/cloudbuild.yaml`, `ui/vercel.json`, `netlify.toml`, `docker/`) are ready to use,
but no account has been created and nothing has been deployed.

## What gets deployed

| Piece | What it is | Hosts it is configured for |
| --- | --- | --- |
| API (`src/heatshift/api/`) | Read-only FastAPI over the committed `results/` | Render or Google Cloud Run (Docker image `docker/api.Dockerfile`) |
| Dashboard (`ui/`) | Static React app that calls the API | Vercel or Netlify (or the nginx image `docker/ui.Dockerfile`) |

The API never runs a simulation and never downloads data, so **neither piece needs the EIA or
OpenEI keys**. The image contains only the package, `config/` and `results/`; `.dockerignore`
keeps `.env`, `data/` and the git history out of the build context.

CI builds and smoke-tests both images on every push (`.github/workflows/ci.yml`, job `docker`)
without pushing them anywhere.

## Order

1. Deploy the API. Note its URL, for example `https://heatshift-api.onrender.com`.
2. Deploy the dashboard with `VITE_API_URL` set to that URL (build time).
3. Set `HEATSHIFT_CORS_ORIGINS` on the API to the dashboard's origin, for example
   `https://heatshift.vercel.app`, and redeploy or restart the API.
4. Check: `<api>/api/health` returns `{"status": "ok", ...}`; `<api>/api/docs` lists the
   endpoints; the dashboard shows the SIMULATED and PROVISIONAL labels; moving the carbon-price
   control changes the numbers; the browser console shows no CORS errors.

## Environment variables

| Variable | Where | Meaning |
| --- | --- | --- |
| `HEATSHIFT_CORS_ORIGINS` | API | Comma-separated origins allowed to call the API from a browser. Empty: no cross-origin calls. |
| `PORT` | API, nginx image | Port to listen on. Render and Cloud Run set it. Default 8000 (API), 8080 (nginx). |
| `HEATSHIFT_RESULTS_DIR` | API | Results folder. The image sets `/app/results`. |
| `HEATSHIFT_UI_DIR` | API | A built dashboard to serve at `/` (used by `make demo`). Unset in the image. |
| `VITE_API_URL` | Dashboard build | The API's URL. Empty only when the API serves the dashboard itself. |

## API on Render

1. In Render, choose **New > Blueprint** and connect the GitHub repository. Render reads
   `render.yaml`: one Docker web service built from `docker/api.Dockerfile`, health check
   `/api/health`, auto-deploy off.
2. When asked, set `HEATSHIFT_CORS_ORIGINS` (it can be filled in after the dashboard exists).
3. On the free plan the service sleeps when idle, so the first request after a pause is slow.

## API on Google Cloud Run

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

## Dashboard on Vercel

1. **Add New > Project**, import the repository, and set **Root Directory** to `ui`. Vercel reads
   `ui/vercel.json` (Vite, `npm ci`, `npm run build`, output `dist`).
2. Add the environment variable `VITE_API_URL` = the API URL, then deploy.

## Dashboard on Netlify

1. **Add new site > Import an existing project** and pick the repository. Netlify reads
   `netlify.toml` at the root (base `ui`, Node 24, publish `dist`).
2. Under **Site configuration > Environment variables** add `VITE_API_URL` = the API URL, then
   trigger a deploy.

## Dashboard as a container (optional)

```bash
docker build -f docker/ui.Dockerfile --build-arg VITE_API_URL=https://<api-host> -t heatshift-ui .
docker run -p 8080:8080 heatshift-ui
```

## Updating the results

The API image bakes in `results/`. After `make benchmark` / `make forecast` (which need
`make data` and the API keys, locally), commit the new `results/` and redeploy the API. The
dashboard needs no rebuild: it reads everything from the API.

## Locally, without deploying

```bash
make demo   # installs, builds the dashboard, serves both at http://127.0.0.1:8000
make dev    # API on :8000 and the dashboard with hot reload on :5173
```
