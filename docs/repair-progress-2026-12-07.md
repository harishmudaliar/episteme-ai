# End-to-end repair verification: 7 December 2026

This record supersedes earlier startup and release blockers only where new evidence below exists. All tests use synthetic PDFs and disposable accounts/workspaces. Existing accounts, uploads and named volumes were retained.

## Root causes and repairs

- Docker Desktop Linux Engine is available (29.9.2). The sandbox initially denied the named pipe; an authorized Docker check succeeded. Engine unavailability is not a current machine fault.
- Root `.env` was empty at the initial check; server secrets are in `backend/.env`. Native startup and the shared API/Alembic/worker loader now prefer `backend/.env`, with explicit `EPISTEME_ENV_FILE` and process/Compose overrides supported. Four regression checks cover this precedence.
- Compose PostgreSQL's existing role password differed from `backend/.env`. Local-socket `psql` did not validate TCP password authentication. API and Alembic already share the SQLAlchemy URL constructed with `URL.create`; Compose supplies internal `db:5432` and no `DATABASE_URL` override. `scripts/sync-local-db-password.py` aligned the local role using psql's encrypted password operation. No database reset occurred. Alembic reached `0014_agent_learning (head)`.
- The paper worker lacked `AI_PROVIDER`, `AI_MODEL`, and `AI_API_KEY`. Compose now forwards the same server AI settings as the API. The ingestion worker performs paper/team AI work; the experiment worker runs deterministic registered CPU jobs and needs no Mistral secret.
- The backend build context lacked its own ignore file and copied local `.env`/data. `backend/.dockerignore` now excludes both. The rebuilt image confirms `/app/.env` is absent. Root Docker context also excludes release artifacts and caches.
- A second Vite start fails safely with the existing process/port identified. One server serves port 5173; the current `src/App.tsx` builds successfully, so the previous JSX parse fault is not reproducible.
- Windows packaging encountered locked files in Electron's archive-extraction directory. The builder now uses `node_modules/electron/dist`, the installed runtime matching the lockfile, rather than extracting a duplicate runtime.

## Provider and hosting evidence

At the initial check, the saved key returned HTTP 401. In the final check, the saved root and backend keys match, the running API and worker keys match `backend/.env`, Mistral `/v1/models` returns HTTP 200, and `mistral-small-2603` is listed. Authentication PASS; configured-model listing PASS. The minimal completion request and final UI paper analysis/Research Chat requests return HTTP 402 (provider credits/billing). Successful live application output remains BLOCKED. No model substitution or silent demo fallback occurred. No further key entry is needed for the currently authenticated credential; resolve provider billing/credits and retry. Never put the key in `VITE_*`, a bundle or Git.

The public URL `https://episteme-ai-virid.vercel.app/` returns HTTP 404 with `{"detail":"Not Found"}`. `/api/health` is HTTP 200 and `/openapi.json` identifies FastAPI. Disposable signup and signin return HTTP 503, `Database unavailable. Check the server database configuration and migrations.` This is a backend deployment; no working public React website is verified. Its hosted database, worker host and durable upload storage cannot be confirmed from health alone.

Git root is `C:/HARISH/EPISTEME AI (2)/EPISTEME AI`; origin is `https://github.com/harishmudaliar/episteme-ai.git`, branch `main`. GitHub CLI is signed out, no local Vercel project link was found, and the Vercel integration is not connected. Project ownership, linked repository/branch and production settings remain unverified. No public deployment was replaced.

`vercel.web.json` prepares a separate Vite project: `npm run build:web`, output `dist`, `/api/:path*` to the existing API domain first, React fallback second. Use it only for the frontend project; preserve the existing API project/domain. External rewrites/build settings follow [Vercel routing documentation](https://vercel.com/docs/routing/rewrites) and [build configuration](https://vercel.com/docs/builds/configure-a-build).

## Reproduction commands

```powershell
# Run in the inner repository. Preserve existing backend/.env.
npm ci
docker compose --env-file backend/.env up -d --build db api worker experiment-worker
docker compose --env-file backend/.env exec -T api alembic current
npm run dev
# Alternative to Vite: serve the compiled React app through Nginx.
docker compose --env-file backend/.env --profile release up -d --build --no-deps web-release
# Electron owns Vite when this is used: stop the standalone npm run dev first.
npm run dev:electron
npm run package:win
```

Only when the existing local Compose database password is confirmed out of sync, run `python scripts/sync-local-db-password.py`, then recreate the API/workers. This changes the local service-role password to the existing configured secret; it does not modify app-account passwords or drop volumes.

For labeled demo acceptance only, set `$env:AI_PROVIDER='demo'` and `$env:AGENT_PROVIDER='demo'` in a temporary shell, then recreate `api worker`. Remove those process overrides and recreate them afterward to restore `backend/.env`. No secret file is edited for demo testing.

Automated UI entry points are `scripts/client-acceptance.e2e.mjs`, `scripts/research-team.e2e.mjs` and `scripts/shared-electron.e2e.mjs`. Raw synthetic test profiles, credentials, downloaded reports and screenshots stay in ignored `backend/data/team-demo-evidence`. Sanitized evidence is copied to `docs/repair-evidence-2026-12-07`.

## Results

- Production frontend build PASS; 29 frontend tests PASS.
- Existing 31 backend tests PASS; four new environment regression tests PASS (Windows sandbox tempfile permissions required an unsandboxed test run).
- PostgreSQL, API health, both workers, Nginx build and SPA nested-route fallback PASS. Nginx `/`, `/workspace/test-refresh`, and `/api/health` all return HTTP 200.
- Production local browser (Nginx `http://127.0.0.1:4173`) demo workflow PASS: UI signup/signin, workspace creation, refresh/session restoration, PDF upload/worker extraction, exact cited passage, key-point graph save, source-grounded chat/follow-up/four-message reopen, downloaded/opened Markdown, second-account isolation, signout and protected-route denial.
- Research Team browser workflow PASS: three real PDF uploads, Paper/Graph handoffs, exact evidence review, accepted/dismissed graph proposals, refresh, approval/idempotency, measured CPU run, Evaluation/Activity, controlled failure, exact correction and successful retry, learned recovery and rejection/no job, comparison warnings, private-run isolation, desktop/mobile no horizontal overflow or runtime errors. Synthetic baseline silhouette 0.8161921284 over 120 rows. The different sparse dataset's result is not an improvement comparison.
- Development Electron PASS: signed into the same web account, reopened its exact workspace/PDF/four chat messages, uploaded a uniquely generated synthetic PDF, confirmed worker extraction and refresh, approved a measured CPU experiment, and downloaded/opened Markdown containing the run ID. No renderer errors. A repeated identical fixture correctly returned an existing source, so desktop tests now generate a unique fingerprint. Native Electron download-session instrumentation selects only the disposable output path; application requests and results are real. Installed/final artifact checks are recorded below.
- Mistral authentication and configured-model listing PASS in final checks; completions BLOCKED by HTTP 402 (credits/billing). Initial 401 is historical; successful live application output remains unverified.
- Hosted web FAIL (`/` 404, auth/database 503); complete hosted PDF/chat/workers/export checks BLOCKED by deployment access and unavailable hosted database.

## Exact remaining hosted actions

1. Connect the Vercel integration or sign in to Vercel. In the owning team's project **Settings > Domains**, locate `episteme-ai-virid.vercel.app`. Confirm **Settings > Git** links `harishmudaliar/episteme-ai`, production branch `main`; retain this API deployment.
2. In that backend project's **Settings > Environment Variables**, configure working production `DATABASE_URL` (SQLAlchemy `postgresql+psycopg` URL, with reserved password characters encoded) and `AI_API_KEY`, `AI_PROVIDER=mistral`, `AI_MODEL=mistral-small-2603`, and `COOKIE_SECURE=true`, then redeploy. The latest local key authenticates and the configured model is listed. Enter that key privately in the hosted secret dashboard if missing, resolve credits/billing in Mistral Studio, then retest completion output. Do not paste any key into chat.
3. Provide a host supporting the existing persistent `worker` and `experiment-worker` services and shared durable `SOURCE_STORAGE_DIR`/`EXPERIMENT_STORAGE_DIR`, connected to the same hosted PostgreSQL. This repository's Compose stack implements that topology. No worker/storage deployment access or provider was identified; do not assume serverless FastAPI provides these services.
4. Create a separate frontend Vercel project with the same repository and `main`, repository root `.`, Vite preset, install `npm ci`, build `npm run build:web`, output `dist`. Apply `vercel.web.json` as that project's `vercel.json` or pass `--local-config vercel.web.json` using the authenticated Vercel CLI. Keep `VITE_API_BASE_URL` unset so requests use same-origin `/api`. Confirm the API rewrite precedes SPA fallback. Configure `CORS_ORIGINS` on the API for the actual frontend HTTPS origin if required; keep CSRF/session checks enabled.
5. After deployment, set desktop `EPISTEME_API_URL` to the verified HTTPS API origin (no `/api` suffix), and repeat public signup-to-export plus desktop checks against that deployment. Neither hosted connectivity nor a public website URL is currently certified.


## Final installed-client verification

The final unsigned NSIS x64 installer is `release/windows-final/EPISTEME AI Setup 0.1.0.exe` (110,014,478 bytes). It was installed per-user with exit code 0. With Vite stopped, the installed executable passed the same-account workspace/PDF/four-message chat reopen, fresh unique PDF upload and worker extraction, persisted refresh, UI-approved measured CPU experiment, and Markdown download/open containing that run ID. No renderer errors occurred. The application test selects a disposable native download save path rather than changing product behavior. Development Electron passed the same checks separately. The desktop main process now honors an explicit `--user-data-dir` for isolated test profiles.

The same authenticated HTTP session and its five source records, eight entities, eight edges, four chat messages and two runs were identical after restarting API and both workers (snapshot taken before the installed test added its additional records). Sanitized evidence is in [repair-evidence-2026-12-07](repair-evidence-2026-12-07). No test credentials/profiles are copied there. Earlier failed packaging attempts retained previous artifacts; a fresh final output folder and installed runtime avoid archive-extraction locks.


## Final acceptance matrix and handoff

| Workflow | Local production web | Development Electron | Installed Electron | Hosted web |
|---|---|---|---|---|
| Authentication/sign-in | PASS, including signout/private-route denial | PASS, same web account | PASS, same web account | FAIL: auth 503 |
| PDF extraction and stored passage | PASS | PASS | PASS | BLOCKED |
| Persistence/refresh | PASS; also API/worker restart | PASS; same saved workspace/chat | PASS; same saved workspace/chat | BLOCKED |
| Cited analysis/graph connections | PASS with labeled demo; accepted edge and review history | Shared graph reopened; full connection review not replayed | Shared graph reopened; full connection review not replayed | BLOCKED |
| Saved chat/follow-up | PASS with labeled demo | PASS: reopened same four messages | PASS: reopened same four messages | BLOCKED |
| Measured CPU experiment | PASS; comparison and failure/retry too | PASS: UI approve to result | PASS: UI approve to result | BLOCKED |
| Markdown export/open | PASS | PASS | PASS with Vite stopped | BLOCKED |
| Live Mistral result | BLOCKED: completion 402; auth/model-list PASS | BLOCKED by shared provider; demo client test only | BLOCKED by shared provider; demo client test only | BLOCKED; hosted key not verified |

Local services remain running: production web `http://127.0.0.1:4173`, Vite `http://127.0.0.1:5173`, API `http://127.0.0.1:8001`, PostgreSQL, both workers. The actual `npm run dev:electron` script was launched after the standalone Vite process was stopped; it owns the single current Vite instance. API and paper worker were restored to `AI_PROVIDER=mistral`, not left in demo mode. Their keys match the saved server file. No public React website URL is verified.

Final installer SHA-256: `108AF708DB2112F13691C515DBCD09D32C7F57C31FFCC359B183BD428A2903E9`.
