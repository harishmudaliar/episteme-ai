# Production deployment

## Status

The Vercel project `episteme-ai-o85y` serves the React/Vite frontend. Its verified frontend settings are repository Root Directory `.`, Vite preset, Install Command `npm ci`, Build Command `npm run build:web`, and Output Directory `dist`. The failed missing-output builds created repository-root `dist/index.html`; Vercel had been looking under `backend/dist` because that project still used Root Directory `backend` and the FastAPI preset.

The current Vercel API endpoint responds to `/api/health`, but signup returned HTTP 503 because PostgreSQL was unavailable. That deployment is not a complete production backend: uploads and experiment artifacts are written to local paths and two persistent workers consume database jobs. Vercel Functions have an ephemeral read-only filesystem except for temporary scratch space and are invoked per request. Keep Vercel for the static React frontend; run FastAPI, both workers, PostgreSQL, and their persistent volumes on a Docker host, and route `/api/*` from Vercel to that API origin. See [Vercel Function limits](https://vercel.com/docs/functions/limitations) and [runtime filesystem behavior](https://vercel.com/docs/functions/runtimes).

No production database URL, backend host, or Mistral key is stored in this repository. The hosted authentication, PDF extraction, and persistent-workflow acceptance checks remain blocked until the service owner configures those resources.

## Vercel frontend

Use the existing `episteme-ai-o85y` project and GitHub `main`:

| Setting | Value |
| --- | --- |
| Root Directory | `.` (repository root) |
| Framework Preset | Vite |
| Install Command | `npm ci` |
| Build Command | `npm run build:web` |
| Output Directory | `dist` |
| Production Branch | `main` |

Root `vercel.json` proxies `/api/:path*` before the React route fallback. Once the persistent API service is deployed, change the first rewrite destination to `https://<your-api-host>/api/:path*` and redeploy the frontend. Keep the destination on the API service's HTTPS origin; do not point it back to the frontend project. The second rewrite routes frontend paths to `/index.html`.

Leave `VITE_API_BASE_URL` unset when the same-origin Vercel rewrite is used. If using a direct cross-origin API instead, configure its exact HTTPS origin in `CORS_ORIGINS`, update cookie policy for cross-site cookies (`SameSite=None`, `Secure`), and check CSRF behavior before switching; this project currently defaults to same-origin API requests and `SameSite=Lax` cookies.

## Persistent backend host

Run the repository's `docker-compose.yml` on a Linux Docker host with persistent Docker volumes. It already runs FastAPI, the PDF/paper worker, and the measured-experiment worker; the API and workers share the source and experiment volumes. PostgreSQL and upload/artifact files survive application container rebuilds because they live in named volumes. Do not run `docker compose down -v` in production.

1. Provision a Linux Docker host, DNS name, TLS certificate/reverse proxy, and either the included PostgreSQL service with backed-up persistent storage or a managed PostgreSQL database.
2. Copy `.env.example` to the backend environment file and set a unique PostgreSQL password. For managed PostgreSQL, set `DATABASE_URL` to the provider's TLS-enabled connection string. URLs with `postgres://` or `postgresql://` are normalized to the installed `psycopg` v3 dialect. Prefer the provider's pooler URL for serverless clients. Compose passes `DATABASE_URL` to the API and both workers; if blank, they use the Compose PostgreSQL service.
3. Set `COOKIE_SECURE=true`, and set `CORS_ORIGINS` to the exact HTTPS frontend origins if the API is also called cross-origin. Same-origin Vercel rewrites do not require a browser CORS exception.
4. Choose AI modes explicitly. For Research Chat and paper analysis, set `AI_PROVIDER=mistral`, `AI_MODEL=<enabled-model>`, and `AI_API_KEY=<server-only-key>`. For the Paper/Graph agent workflows, `AGENT_PROVIDER=demo` is clearly labeled; live OpenAI-compatible mode additionally requires `LIVE_PROVIDER_URL`, `LIVE_PROVIDER_API_KEY`, and `LIVE_PROVIDER_MODEL`. Keep all keys on the API/worker host.
5. Start or update services with `docker compose --env-file backend/.env up -d --build db api worker experiment-worker`. The API container applies `alembic upgrade head` before starting FastAPI. This is additive and does not reset the database. Confirm `docker compose --env-file backend/.env ps` shows the database/API healthy and both workers running.
6. Point the TLS reverse proxy at the host's API port (default `8001`). Update the Vercel `/api` rewrite to that API's HTTPS origin. Then verify `/api/health` reports both `status: ok` and `database: connected` before attempting sign-up.

The Compose host is a single-instance persistent-volume deployment. Its mounted filesystem is shared by the API and worker containers. If scaling to multiple API or worker hosts, first move `SOURCE_STORAGE_DIR` and `EXPERIMENT_STORAGE_DIR` to shared object storage and implement leases/coordination for the queue; local paths and local process locks are not a multi-host storage system.

### Database and migration safety

- Local Compose uses the named `episteme_pg` volume. Back up PostgreSQL before deployment or migration.
- Managed PostgreSQL must permit network access from the API host and provide a TLS-enabled URL. Never use a workstation's `localhost` address as a hosted database endpoint.
- Apply migrations from `backend/` with `python -m alembic upgrade head`, or let the API container run that same command on startup. Current migration head is `0014_agent_learning`.
- Do not reset the database, delete volumes, or downgrade migrations to resolve connection errors. Inspect the provider URL, firewall/IP allowlist, TLS requirement, credentials, and migration state first.
- Vercel deployments should use a low per-instance SQLAlchemy pool (`DATABASE_POOL_SIZE=1`, `DATABASE_MAX_OVERFLOW=0`) and a managed provider's pooled endpoint if a small serverless API is temporarily retained. Pool sizing does not make Vercel suitable for the application's durable workers or filesystem uploads.

## Environment variables

Set variables on the service that consumes them; never set server secrets as Vercel frontend `VITE_*` variables.

| Variable | Consumer | Required / purpose |
| --- | --- | --- |
| `DATABASE_URL` | API and both workers | Hosted PostgreSQL URL, including provider-required TLS options. If unset outside Vercel, local `POSTGRES_*` values are used. |
| `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | Compose API/workers and PostgreSQL | Local Compose database connection. Use a unique password. |
| `DATABASE_POOL_SIZE`, `DATABASE_MAX_OVERFLOW`, `DATABASE_POOL_TIMEOUT`, `DATABASE_POOL_RECYCLE` | Vercel/serverless API | Small per-instance SQLAlchemy pool controls; default pool is 1 connection and no overflow on Vercel. |
| `COOKIE_SECURE` | API | Set `true` in production HTTPS deployments. Cookies are HttpOnly, SameSite Lax, and session-bound CSRF is required for writes. |
| `SESSION_COOKIE_NAME` | API | Optional cookie name; defaults to `episteme_session`. Keep the same value across API instances. |
| `CORS_ORIGINS` | API | Comma-separated browser origins for direct cross-origin access. Local defaults are development-only. |
| `AI_PROVIDER`, `AI_MODEL`, `AI_API_KEY` | API and ingestion/paper worker | Research Chat and paper-analysis provider. `AI_API_KEY` is server-only. |
| `AGENT_PROVIDER` | API and ingestion/paper worker | `demo` or `openai-compatible` for Paper/Graph agents. |
| `LIVE_PROVIDER_URL`, `LIVE_PROVIDER_API_KEY`, `LIVE_PROVIDER_MODEL` | API and ingestion/paper worker | Required only for the live OpenAI-compatible agent provider. Use HTTPS remotely. |
| `SOURCE_STORAGE_DIR` | API and ingestion worker | Shared persistent uploaded PDF/CSV storage. |
| `EXPERIMENT_STORAGE_DIR`, `EXPERIMENT_PROCESS_DIR`, `EXPERIMENT_MAX_RUNTIME_SECONDS` | API and experiment worker | Shared experiment artifacts/scratch and worker timeout. |
| `EPISTEME_API_TARGET` | Vite dev/preview only | Local API proxy target, default `http://127.0.0.1:8001`. |
| `VITE_API_BASE_URL` | Frontend build only | Optional API base override. Leave unset with same-origin `/api` rewrites. Never put secrets here. |
| `DEMO_PASSWORD` | Optional local seed command only | Set a unique value of at least 12 characters before creating the local demo account. There is no built-in default; do not seed demo users in production. |

`JWT_SECRET`, `MISTRAL_API_KEY`, `MISTRAL_MODEL`, `FRONTEND_URL`, and `ALLOWED_ORIGINS` are not current application variable names. Authentication uses database-backed opaque sessions, and the implementation reads `AI_API_KEY`, `AI_MODEL`, and `CORS_ORIGINS` instead. Do not configure similarly named variables expecting them to take effect.

## Local development and Electron

```powershell
Copy-Item .env.example backend/.env
# Edit backend/.env and choose a unique POSTGRES_PASSWORD.
docker compose --env-file backend/.env up -d --build db api worker experiment-worker
npm ci
npm run dev
```

Open `http://127.0.0.1:5173`. Vite proxies `/api` to `EPISTEME_API_TARGET`, default `http://127.0.0.1:8001`. To run the full local Compose stack including the web service, use `docker compose --env-file backend/.env up --build`.

For Electron, keep the API and workers running, then run `npm run dev:electron`. The installed app defaults to `http://127.0.0.1:8001`; configure an HTTPS hosted API through `EPISTEME_API_URL` or the user's Electron `backend.json`. `npm run package:win` builds the Windows installer. Web hosting changes do not remove Electron's API proxy or local URL defaults.

## Verification commands and known limits

```powershell
npm ci
npm run build:web
npm test -- --reporter=dot
Set-Location backend
python -m unittest discover -s tests -v
python -m alembic current
```

Automated backend authentication/workspace and feature tests use isolated SQLite test databases. They do not prove that a production PostgreSQL URL, Vercel environment variables, hosted workers, storage, or Mistral billing are configured. Check the current results in `progress.md`; only label a hosted flow passed after exercising it against the hosted API. Production signup previously returned HTTP 503 for unavailable database configuration, and a Mistral completion returned HTTP 402 for provider billing. A server-side API key can authenticate while completions remain unavailable due to credits.

The latest local validation also exercised the full Docker Compose/PostgreSQL API and workers. Signup, duplicate-account rejection, sign-in, persisted sessions/workspaces, PDF extraction and search, and account isolation passed. The packaged Electron run passed signup, sign-in, workspace creation, authenticated refresh, and worker-backed PDF extraction. It reached the live Mistral failure state (HTTP 402) without demo fallback; the export-download assertion timed out, so Electron export acceptance is not passed. The regular browser/release run separately passed Markdown report export. `npm audit --omit=dev` reported zero vulnerabilities; full `npm audit` reports 12 development-tool vulnerabilities (11 moderate, 1 high) in the build/test dependency tree. `npm audit fix --force` was not retained because it downgraded electron-builder and increased the reported issues.

The current hosted Vercel backend is still blocked: the existing `/api/health` alias returned HTTP 200 with `{"status":"ok","service":"episteme-ai"}` (it does not perform or report a database check), while a fresh disposable signup returned HTTP 503 and `Database unavailable. Check the server database configuration and migrations.` No production `DATABASE_URL`, persistent backend host, or Mistral credits are available in this repository. Do not describe hosted sign-up, PDF extraction, or model completion as verified until those dependencies are configured and retested. The frontend project dashboard's current deployment SHA/Ready status could not be inspected from this environment; Vercel CLI returned `Logged out`.

After commit `1631115e61a03f871f343baf428f9d98e932305b` was pushed to `main`, public root and a direct nested route returned HTTP 200 with the built React entry. Headless Chrome rendered the EPISTEME AI sign-in UI with no page errors; the nested workspace path reached the expected sign-in guard. The new Vite asset hashes matched the local build. Frontend delivery is working, but the Vercel deployment SHA/Ready state is unverified until a project member signs in to Vercel and checks or redeploys the `main` deployment.
