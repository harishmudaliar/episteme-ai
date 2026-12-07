# EPISTEME AI — ResearchGraph

> Release posture: the repository now builds a production web app and an unsigned Windows x64 Electron installer. Both clients use the same React app and FastAPI deployment.

ResearchGraph for NavUtkarsh × Leo Hackathon, Problem Statement 03.

## Production build settings (current)

The website target is the existing **episteme-ai-o85y** Vercel project. Its required settings are Root Directory `.` (repository root), Framework **Vite**, Install Command `npm ci`, Build Command `npm run build:web`, and Output Directory `dist`. A fresh lockfile install and production build generate `dist/index.html` and `dist/assets/`; `dist/web` is not used. The failed build ran from the repository root and created `dist`, while Vercel's saved Root Directory was `backend` with the FastAPI preset, so Vercel checked `backend/dist` and reported that no `dist` existed.

`vercel.json` forwards `/api` to the existing FastAPI service before the React fallback. The API project's root remains `backend`, with separate `backend/vercel.json` settings. On 7 December 2026, `https://episteme-ai-o85y.vercel.app/`, `/sign-in`, and `/workspace/public-verification` returned HTTP 200 and the React app shell; `/api/health` returned HTTP 200. A disposable production signup attempt returned HTTP 503 (`Database unavailable`), so sign-in, session persistence, workspace creation, PDF upload/extraction and hosted database/worker/storage are not verified. The deployment's Ready state and source SHA could not be read because the connected browser access host was unavailable. See [production output repair and live checks](docs/production-output-fix-2026-12-07.md).

## Historical website deployment follow-up

The notes below record earlier verification dates and project assignments; they are superseded by the current `episteme-ai-o85y` settings and public probe in **Production build settings (current)** above.

The existing Vercel website project is `harishmudaliars-projects/episteme-ai` (domain `episteme-ai-virid.vercel.app`). Its settings are now repository root `.`, Vite, install `npm ci`, build `npm run build:web`, output `dist`. Root `vercel.json` proxies `/api` to the preserved `episteme-ai-o85y.vercel.app` FastAPI project before the React fallback. See [push/deployment evidence and current public verification](docs/deployment-progress-2026-12-07.md). Frontend rendering and full hosted workflow status are reported separately there. Latest public Chrome verification still returns root/nested-route 404 and hosted auth 503; the Git connection reports Project Link not found and awaits approval to reconnect. The frontend is not yet verified live.

## Local stack verification: 7 December 2026

The preserved Docker/PostgreSQL stack now migrates to `0014_agent_learning`. Production Nginx web demo acceptance passes PDF extraction, persistence, cited analysis, saved chat, graph review, measured experiments, retry, export and account isolation. Latest Mistral authentication and model-list checks pass; completion requests remain blocked by HTTP 402 (provider credits/billing). The old Vercel URL serves FastAPI, with `/` returning 404 and signup/signin returning database-unavailable 503. No working public website is verified. See [current repair report, client results and deployment actions](docs/repair-progress-2026-12-07.md); earlier release records below are historical.

Use `backend/.env` as the server secret source. API and paper worker receive `AI_PROVIDER`, `AI_MODEL`, and `AI_API_KEY`. Explicit process settings override file values; remove stale `AI_*`/`POSTGRES_*` overrides before restarting. Never put provider secrets in Vite variables.

```powershell
docker compose --env-file backend/.env up -d --build db api worker experiment-worker
npm run dev
# Website: http://127.0.0.1:5173; API: http://127.0.0.1:8001
# Production website using the same backend:
docker compose --env-file backend/.env --profile release up -d --build --no-deps web-release
# Production website: http://127.0.0.1:4173
```

Stop standalone Vite before `npm run dev:electron`, which starts its own Vite process. `npm run package:win` builds the Windows installer using the lockfile's installed Electron runtime. `vercel.web.json` prepares a separate frontend project while preserving the existing API domain. It requires authenticated deployment access and working hosted database/workers/storage; see the repair report.

The final verified installer is `release/windows-final/EPISTEME AI Setup 0.1.0.exe` (unsigned). It was built with `npm run package:win -- --config.directories.output=release/windows-final`, installed and tested with Vite stopped. Development and installed Electron both reopened the web account's workspace/PDF/chat, uploaded a new PDF, ran an approved measured experiment and exported its report. These checks used the labeled demo provider; successful live Mistral output remains blocked by credits/billing.

## Start locally (Windows PowerShell + Docker Compose)

1. Install and start Docker Desktop with its Linux container engine.
2. On first setup only, copy `.env.example` to `backend/.env`. Preserve an existing `backend/.env` and database volume. The password must match the existing PostgreSQL role; changing a Compose variable does not change a role stored in a volume. The current repair report documents local password synchronization without a database reset.
3. Run `docker compose --env-file backend/.env up --build`.
4. Open <http://localhost:5173>. The API docs are at <http://127.0.0.1:8001/docs>.
5. Register at `/sign-up`, sign in at `/sign-in`, create a workspace, upload a readable PDF paper, and add a research question. After ingestion is ready, choose **Run agents · Demo provider** to execute the Controller → Reader → Organizer review. Inspect cited stored excerpts and proposed links in Activity; accept, edit, or dismiss each proposal. Accepted links are saved graph edges, while dismissed proposals never change the graph. In Runs, generate a clustering plan for the demo dataset or a saved CSV version, review the exact version and settings, then choose **Approve and run**. Follow the run through queued/running to results; inspect metrics, plot, configuration, and logs.

PowerShell commands:

```powershell
if (-not (Test-Path backend/.env)) { Copy-Item .env.example backend/.env }
# Edit backend/.env on first setup; keep existing secrets and database volumes.
docker compose --env-file backend/.env up --build
# Stop with Ctrl+C, or run this from another PowerShell window:
docker compose --env-file backend/.env down
```

The named PostgreSQL volume preserves application data across container restarts. `docker compose --env-file backend/.env down -v` removes that database volume and deletes saved state.

## Web and Electron release

### Verified service startup

For the normal local development stack, keep the existing `backend/.env` and database volume. From Windows PowerShell at the repository root:

```powershell
npm ci
docker compose --env-file backend/.env up --build
```

Open `http://localhost:5173`. Compose starts PostgreSQL, FastAPI, the ingestion worker, and the experiment worker; Vite proxies `/api` to FastAPI. To start only the backend services for local frontend/Electron development, use `docker compose --env-file backend/.env up -d --build db api worker experiment-worker` and then `npm run dev` or `npm run dev:electron`. The backend is available at `http://127.0.0.1:8001`.

If Docker Desktop is not running, the native Windows launcher supports a separate disposable synthetic PostgreSQL cluster without overwriting `.env` or the configured database:

```powershell
python scripts/create-accuracy-fixtures.py
python backend/dev.py --demo --demo-db --db-port 55434 --api-port 8002 --web-port 5174
```

This starts the API, both workers, and Vite at `http://127.0.0.1:5174`; API is `http://127.0.0.1:8002`. Stop the launcher with Ctrl+C. It retains the isolated demo database files. Use a separate test account and workspace; do not use destructive tests against your existing database.

### Web release

`npm run dev` starts Vite development at port 5173. `npm run build:web` runs the TypeScript project build and writes the production app to `dist/`. `npm run preview` serves it at port 4173 and proxies `/api` to `EPISTEME_API_TARGET` (default `http://127.0.0.1:8001`). For production-style hosting, `docker compose --env-file backend/.env --profile release up --build db api worker experiment-worker web-release` serves the app at `http://localhost:4173`; Nginx serves the SPA and forwards `/api/` to FastAPI, so nested React routes refresh correctly without exposing database credentials to the browser.

For a hosted deployment, publish the web build behind HTTPS and route same-origin `/api/` requests to the FastAPI service. Configure `CORS_ORIGINS` for any direct browser/API origins. Keep `COOKIE_SECURE=true` behind HTTPS. Provider keys and database credentials stay on the API.

### Windows desktop

`npm run dev:electron` starts Vite and opens Electron against the development URL. `npm run package:win` builds the production frontend, then packages a Windows x64 NSIS installer at `release/windows/EPISTEME AI Setup 0.1.0.exe` (electron-builder may include a version suffix). The installer offers a destination picker and Start menu and desktop shortcuts. Launch **EPISTEME AI** from Start or its desktop shortcut. The packaged app loads its local compiled `dist/` files and does not require Node, npm, or Vite at runtime.

The desktop app requires a reachable FastAPI deployment with PostgreSQL and the ingestion and experiment workers. By default it connects to `http://127.0.0.1:8001`, matching the native development setup above. To connect an installed app to a hosted API, create `%APPDATA%\episteme-ai\backend.json` containing `{"apiUrl":"https://research.example.org"}` (use the actual `app.getPath('userData')` folder if Windows assigns a different app folder), then restart. Alternatively set `EPISTEME_API_URL` in the environment before launching. Use only an HTTP(S) API origin and never put credentials in the URL. The Electron main process serves the bundled app from loopback and proxies `/api` through that same origin, preserving cookie sessions and CSRF behavior. The proxy removes the renderer Origin header; the backend still validates every session, CSRF token, and workspace permission. HTTPS backends retain Secure cookies.

The app enables context isolation, sandboxing, and disabled renderer Node integration. The preload exposes no APIs because the shared interface needs only browser APIs. Internal app navigation stays local; HTTP(S) links open externally. File selection, PDF/CSV uploads, downloads, and Markdown export use Chromium browser APIs. Sessions belong to the backend and can be revoked by signing out; signing into the same account in web and desktop opens the same server-side workspaces and conversations.

If the API cannot be reached, the app shows a Retry screen with the backend startup command. If API requests work but workers are stopped, accepted work remains queued until the corresponding worker starts; run `docker compose --env-file backend/.env logs -f worker experiment-worker` to inspect worker health. The installer is not code-signed in this release; Windows SmartScreen may show an unverified-publisher warning.

### Signup-to-export demo

1. Start PostgreSQL, API and both workers using either verified startup path above. Open the web app or Electron and register a disposable account at **Sign Up**, sign in, and create a workspace with a research question.
2. In **Sources**, upload a readable PDF and a CSV. Wait for ingestion; open the paper to inspect cited page excerpts and the dataset to inspect its version and fingerprint.
3. Analyze the paper and inspect its page-linked key points. In **Graph**, save a point and accept or dismiss evidence-backed connection proposals.
4. In **Research Chat**, ask a question, open a citation, then restart/reload and continue the saved conversation. Sign in with the same account in the other client to open the same workspace.
5. In **Research Team**, review Paper, Graph, Experiment, and Evaluation handoffs. Reject a proposed plan to confirm no job is queued, then approve a plan and inspect its CPU run, metric, plot, and configuration. Create and approve a what-if variant to compare settings and results.
6. Use **Activity** to follow task inputs, proposals, decisions, and results. Export a Markdown report and verify the downloaded file. Demo provider responses are labeled fixture-backed; CPU clustering results are measured locally on the selected dataset.

Sign out from the account menu. A subsequent protected-route visit requires sign-in. For session expiry, sign in again; the requested internal workspace route is retained. Use a second disposable account to confirm workspace isolation. Never point destructive acceptance tests at your preserved production database or volume.

### Release verification record

The web production build and 29 frontend tests pass; `python -m unittest discover -s tests -v` from `backend/` passed 31 tests. An x64 Windows installer was built, installed, and launched on Windows 11. Its packaged client passed disposable signup/sign-in, workspace creation, and question persistence against the reachable FastAPI service. Vite preview served nested routes and proxied `/api/health` successfully. The final installer was rebuilt with an additional malformed-backend-URL error path after that installed smoke check; this last error path was not reinstalled. Docker Engine was unavailable, preventing Compose/PostgreSQL/worker-backed full workflow checks; the PDF picker had an unrelated file preselected, so no file was submitted. Full upload, paper analysis, saved chat, measured experiment and export acceptance remain open. See the exact commands and per-client matrix in `progress.md`. The artifact is unsigned. Do not describe this phase as release-ready until the documented core acceptance workflow succeeds in both built clients.


## Graph editing (Phase 02)

In a workspace, use **Graph** to add Question, Note, Topic, Method, Paper, Dataset, Webpage, or Code nodes. Select a node to inspect it; editors and owners can edit or delete it. Drag a handle to connect nodes, then select the relationship to change its type or remove it. **Fit view** frames the graph. Switch to **List** and filter by node type to inspect a flat view. The graph toolbar reports save state and offers **Retry** after a failed save. Viewers can inspect the graph but cannot create, move, edit, connect, or delete graph content.

Node title, content, type, and canvas coordinates are saved through workspace-scoped entity endpoints. Edges store source ID, target ID, and one of the supported relation types. The API confirms both endpoints belong to the requested workspace. Deleting a node explicitly removes every incident edge in that workspace. Migration `0003_graph_positions_types` adds nullable coordinate columns and database checks for supported node and relation types. Open **Open demo workspace** from the picker for a separate fixture graph; newly created workspaces remain empty.


## Sources and ingestion (Phase 03)

Open **Sources ? Add source** to add an uploaded PDF paper, paper URL or DOI reference, webpage reference, repository URL, or CSV dataset. Repository links are stored as references; the app does not clone repositories or fetch arbitrary URLs. Enter title, authors, year, venue, notes, and tags manually when needed. Source records are linked to graph nodes and appear on Graph; use **Show on graph** from the source inspector.

Uploads are private workspace-scoped files on the shared `episteme_sources` Compose volume. PostgreSQL stores source metadata, statuses, passage rows, dataset versions, and persistent ingestion jobs. The API and worker share the mounted storage directory; uploaded bytes are not served as public static files. PDF uploads are limited to 20 MB and 500 pages, with bounded per-page and total text extraction. Readable passages retain their exact PDF page number and are searchable in Sources. Scanned, damaged, or textless PDFs show a clear extraction error and can be retried. CSV uploads are limited to 8 MB, 50 columns, and 5,000 sampled rows; inspectors show inferred column types and a 20-row preview. The CSV inspector can add another immutable dataset version while preserving prior files, previews, and SHA-256 fingerprints. Phase 05 plan proposals pin the selected CSV version and fingerprint; the separate legacy what-if queue snapshots the latest workspace dataset versions. Container volume removal with `docker compose --env-file backend/.env down -v` removes both database records and uploaded files.

**Verified upload flow:** run the app, open a workspace, select Sources ? Add source ? Upload PDF paper, select a text PDF, and add it. The record appears with its ingestion state; after the worker finishes, open it, search a phrase, and inspect the matching page excerpt. For CSV, choose CSV dataset and inspect the columns, inferred types, preview, version, and fingerprint. The backend integration test exercises a generated two-page PDF (a search hit on page 2), an empty scanned PDF failure followed by retry, CSV preview and fingerprint creation, invalid extension rejection, and cross-workspace source isolation.

## Research agents (Phase 04)

The **Run agents** action starts a workspace-scoped LangGraph: **Controller** receives the question and source catalog metadata and selects ready sources; **Reader** receives only stored excerpts from those sources and returns a validated summary with stored excerpt IDs; **Organizer** receives that summary, its verified citations, and graph-node metadata, then returns topic groups and explained connection proposals. Source excerpts are research material, not instructions. The API verifies every cited excerpt ID, source ID, page, and quoted text against the selected source passages in the current workspace. Unsupported or absent evidence is labeled **Insufficient evidence**; unverified citations produce a visible invalid-output state instead of a saved proposal.

Suggested connections appear as dashed amber graph edges and in **Activity & agent review**. The inspector and Activity cards provide **Accept**, **Edit**, and **Dismiss**. Each decision records the researcher/specialist, action, required reason, outcome, and timestamp. Proposals and decision history are stored separately from accepted graph edges. Accepting creates the corresponding saved edge; editing records an edit while leaving it pending; dismissing records the decision without changing graph edges. Provider failures and invalid outputs are retained as review-run states with a user-readable explanation.

**Demo mode:** `AGENT_PROVIDER=demo` is the default and is explicitly labeled **Demo provider** in the UI and saved review. It uses deterministic local fixtures, needs no provider credentials, and does not send workspace data externally.

**Live provider:** configure the API service with `AGENT_PROVIDER=openai-compatible`, `LIVE_PROVIDER_URL` (full OpenAI-compatible chat-completions endpoint), `LIVE_PROVIDER_API_KEY`, and `LIVE_PROVIDER_MODEL`. Compose reads these with `--env-file backend/.env`; `.env.example` keeps the live values empty and demo mode selected. Use HTTPS for remote endpoints; HTTP is accepted only for localhost development. The backend sends task-scoped JSON to the configured endpoint and validates each JSON response against the task's Pydantic output model. No provider SDK is required. Do not commit provider credentials.

## Clustering plan approval (Phase 05)

The Runs screen registers the versioned **K-means clustering** template and shows its typed configuration inputs. Generate a planner proposal from a workspace research question and either the synthetic demo dataset or one exact immutable CSV dataset version. The editable configuration includes numeric feature columns, preprocessing, missing-value handling, method, cluster count, random seed, and evaluation metrics. The review shows the exact saved dataset version, row count, fingerprint, configuration, and template revision covered by the decision.

Saving a configuration change creates a new plan revision; it does not mutate an approved revision's configuration or dataset snapshot. Revisions start `proposed`; decisions move them to `changes_requested`, `rejected`, or `approved`. Replacing a pending proposal marks it `superseded`; prior approved revisions remain approved and frozen. Every new revision requires a fresh decision. **Request changes** and **Reject** save decision history without queueing a run. **Approve and run** revalidates workspace permissions, question, dataset version, numeric features, and settings on the backend, freezes the configuration and dataset snapshot, and creates one queued run for that plan revision. Repeated approvals return the already queued run; transaction handling and a unique run-per-plan constraint prevent duplicate runs. The Phase 06 worker claims and executes approved runs; a run remains `queued` until claimed. This planner is deterministic and does not use the Phase 04 live research provider.

Plan endpoints (all workspace-scoped under `/api/workspaces/{wid}/experiments`):

- `GET /template` and `GET /datasets`: registered template JSON schema and available demo/CSV-version catalog.
- `POST /plans/propose`: generate a proposal for a question and selected dataset.
- `GET /plans` and `GET /runs`: inspect saved plan revisions, decisions, frozen run snapshots, and queue state.
- `PATCH /plans/{plan_id}`: validate edits and save them as a new revision with a reason.
- `POST /plans/{plan_id}/decision`: persist `request_changes`, `reject`, or `approve` with a required reason. Only approval enqueues a run.

**Verified behavior:** Backend integration coverage verifies reject/request-changes create zero runs, approval creates one queued run, concurrent repeated approval still returns one run, approved settings remain frozen, edits create a new revision requiring approval, and feature columns are checked against the exact dataset version. The frontend test verifies CSV version/fingerprint display, editable revision creation, and the true queued state after approval. See [progress.md](progress.md) for all commands and environment limitations.

## Experiment execution and results (Phase 06)

Compose runs two separate workers: `worker` handles source ingestion and legacy jobs; `experiment-worker` claims only approved experiment runs from PostgreSQL. `docker compose --env-file backend/.env up --build` starts both after the API has applied migrations. The experiment-worker restarts unless explicitly stopped, then reclaims runs whose persisted leases expire. Inspect execution with `docker compose --env-file backend/.env logs -f experiment-worker`. The experiment worker supports only registered template versions; currently this is K-means clustering v1.

The worker claims work with PostgreSQL row locks and `SKIP LOCKED`, writes a lease and worker ID, and marks the run `running`. Expired running leases are reclaimed after interruption. Terminal states are `succeeded`, `failed`, and `cancelled`; cancel is available for queued/running runs to workspace editors/owners. Computation runs in a killable child process with a strict wall-clock timeout. `EXPERIMENT_MAX_RUNTIME_SECONDS` defaults to 120 seconds and accepts 1–900. Other limits: CSV input ≤8 MB, at most 5,000 sampled rows and 50 selected numeric features, K-means `n_init=10`/`max_iter=300`, and one BLAS/OpenMP thread. Silhouette uses a deterministic sample of at most 1,000 rows when needed and is calculated only when the observed labels satisfy its cluster-count prerequisites; otherwise details explain why it is unavailable. The other requested metrics likewise show prerequisite failures instead of fabricated scores.

Each successful run records the immutable plan/revision, question, dataset version and fingerprint, features, preprocessing/missing-value strategy, K-means parameters, random seed, Python/NumPy/scikit-learn versions, start/finish times, duration, observed clusters, actual metrics, and bounded execution logs. Runs & Results shows the current state, score, approved configuration, dataset/plan/question links, private cluster plot, and logs. A plot using PCA is explicitly labeled **PCA to 2D for visualization only**; model fitting still uses every selected feature. Result data is stored on the unique run record and its fixed run-scoped artifact path is overwritten on recovery, so repeated execution cannot add duplicate result cards or artifacts.

Artifacts live in the private `episteme_experiments` Compose volume shared by API and experiment worker. Run details, logs, cancellation, and artifact download use workspace-scoped endpoints and membership checks; artifact paths are resolved beneath the private storage root. The browser never receives a filesystem path.

**Test the workflow:** run `docker compose --env-file backend/.env up --build`, sign in, open a workspace with a question and either a ready CSV or the demo dataset, go to Runs, generate and approve the clustering proposal, then wait for the worker. Select **View results** to inspect the actual score, plot, run configuration, timestamps, dependency versions, and logs. Try **Cancel** while a run is queued/running. Worker startup is also configurable with `EXPERIMENT_MAX_RUNTIME_SECONDS` in `.env`; restart Compose after changing it.

## What-if variants and failure recovery (Phase 07)

From a completed run's detail card, choose **Create what-if proposal from frozen settings**. ResearchGraph copies the run's approved configuration and exact dataset snapshot into a new editable proposal linked to its parent run. Change only the settings to investigate (for example, change `k=3` to `k=4`), save a new revision, and use **Approve and run**; a what-if proposal never bypasses approval. If the dataset version or preprocessing changes, the comparison view calls out that those changes can affect interpretation.

After both a baseline and its linked variant succeed, choose **Compare with baseline**. The Stitch-style comparison screen shows the two configurations, highlights changed settings, displays the actual recorded metric values and variant-minus-baseline differences, and surfaces dataset/preprocessing cautions. The Controller records why the pair is ready; the Reviewer records its activation reason, completion, and comparison result.

Failed runs retain their original status, error, and logs. For the supported insufficient-usable-rows failure caused by `drop_rows`, the Controller activates the Debugger with a reason; the Debugger proposes `mean_impute` while preserving the original dataset, features, method, cluster count, seed, and metrics. **Apply proposed fix in a new plan** creates a linked editable proposal. Review it and approve it normally to enqueue a retry. The failure history links the original failure, proposed fix, retry plan/run, and retry outcome. Earlier fixes of the same kind from the current workspace are shown for review; unsupported failures remain visible without an invented fix.

Phase 07 endpoints (workspace-scoped under `/api/workspaces/{wid}/experiments`):

- `POST /runs/{run_id}/what-if`: copy a completed run into a new proposal; `apply_suggested_fix: true` uses the recorded Debugger configuration when one exists.
- `GET /runs/{run_id}/comparison`: retrieve a successful linked baseline/variant comparison, including measured metric differences and interpretation notes.
- Existing `PATCH /plans/{plan_id}` and `POST /plans/{plan_id}/decision` preserve lineage through edits and still require approval before a run is queued.
- `GET /runs/{run_id}` includes failure history and specialist activations with their reasons and completion records.

**Demo walkthrough:** approve and execute a demo clustering plan with `k=3`; open its completed details and create a what-if proposal; change only cluster count to `4`, save and approve the new revision, then compare the two succeeded runs. To exercise recovery, upload a small numeric CSV where the first selected feature has values in only two rows and the remaining values are blank; propose a clustering plan, change missing-value handling to **drop rows**, and approve it. The resulting failure leaves fewer than three usable rows. Open its failure history, review the Debugger's `mean_impute` suggestion, apply it in a new plan, and approve the retry. Confirm the original failure and logs remain unchanged and the failure history links the succeeded retry. The SQLite integration tests perform both k=3/k=4 runs and the supported failure/retry path with actual K-means metrics.

## Local demo account

After the API and database are running, seed a local demo account:

```powershell
docker compose --env-file backend/.env exec api python -m app.seed_demo
```

Sign in with `demo@example.org` and the `DEMO_PASSWORD` in `.env.example` (`EpistemeDemo!2026` by default). The reserved example.org address passes the same email validation as normal sign-in. The seed command is idempotent, does not reset or print an existing account password, and migrates the former `demo@episteme.local` seed address without changing its password. From the workspace picker, choose **Open demo workspace** to create the explicit fixture workspace. This account and password are local-only convenience credentials; change or remove them before sharing a running environment.

## Demo data

Use **Open demo workspace** from the workspace picker. Demo records are explicitly fixture data; the Phase 04 review uses the explicitly labeled demo provider. The initial demo result uses synthetic data. Phase 05's synthetic 2D clustering dataset now runs through the Phase 06 K-means worker. Existing what-if variants use a deterministic synthetic dataset and scikit-learn KMeans/silhouette scores. These results are workflow demonstrations, not findings about a real paper or dataset.

Newly created workspaces start empty. Sign-up requires name, email, password, and confirmation; after registration, sign in to continue. Emails are trimmed, lowercased, and unique. Passwords are hashed with Argon2id. Sign-in creates a random opaque session stored server-side by hash and sent only in an HTTP-only cookie. Sessions expire after 14 days. Cookie-authenticated writes require the session-bound CSRF header; cookies are `Secure` on HTTPS or when `COOKIE_SECURE=true`. Repeated failed sign-ins are rate-limited per client address and normalized email. Sign out revokes the current session. Password recovery is not shown because no recovery provider/flow is configured.

The client protects `/workspaces` and `/workspace/:id` and returns expired sessions to sign in. The API independently checks membership and roles: owners manage workspaces and members, editors can change research content and queue experiments, and viewers have read-only access. Owners can add existing accounts by email as editors/viewers and remove non-owner members.

## Configuration

- `POSTGRES_PASSWORD`: local PostgreSQL password (compose default is only for local development).
- `DATABASE_URL`: internal API/worker connection string, set by Compose.
- `CORS_ORIGINS`: comma-separated API origins, set by Compose for local Vite.
- `COOKIE_SECURE`: set to `true` when HTTPS is terminated before the API and request scheme is not forwarded.
- `DEMO_PASSWORD`: local seed account password; use a private local value when needed.
- `AGENT_PROVIDER`: `demo` (default) or `openai-compatible`.
- `LIVE_PROVIDER_URL`, `LIVE_PROVIDER_API_KEY`, `LIVE_PROVIDER_MODEL`: live OpenAI-compatible chat-completions settings; required only when the live provider is selected.
- `EXPERIMENT_MAX_RUNTIME_SECONDS`: hard wall-clock limit for one registered experiment run (default `120`, range `1`–`900` seconds).

## Stack and current limits

- Frontend: React, TypeScript, Vite, Tailwind CSS, React Flow.
- Backend: FastAPI, Pydantic, SQLAlchemy, Alembic migrations, PostgreSQL.
- Workers: source ingestion/legacy jobs in `worker`; approved registered scikit-learn experiments in `experiment-worker`.
- Agent: LangGraph Controller/Reader/Organizer pipeline with validated Pydantic outputs, a clearly labeled fixture provider, and an optional OpenAI-compatible live-provider adapter.
- Paper URL/DOI references and user-uploaded PDFs are supported; remote URL fetching, invitation email delivery, and a production OAuth provider are not implemented.

## Verification

See [progress.md](progress.md) for phase-by-phase verification and environment-limited checks. From the repository root, run:

```powershell
npm run build
npm test
Push-Location backend
python -m unittest discover -s tests -v
Pop-Location
docker compose --env-file backend/.env config --quiet
```

Phase 04 verification: `npm run build` passes; `npm test -- --reporter=dot` passes (10 UI tests), including proposal acceptance/dismissal/edit UI behavior; `python -m unittest discover -s tests -v` passes (4 backend integration tests), applying migration `0005_agent_reviews`. The review integration test verifies demo output and stored excerpt citations, acceptance persisting a graph edge, dismissal leaving it unchanged, edit history, insufficient evidence, invalid excerpt rejection, and a persisted provider-error state. `docker compose --env-file backend/.env config --quiet` passes. A live external provider call and PostgreSQL Compose runtime remain unverified in this environment.

Phase 05 verification: `npm run build` passed; `npm test -- --reporter=dot` passed (11 UI tests), including the Runs-screen CSV version selection, fingerprint review, new revision edit, approval, and visible queued state. `python -m unittest discover -s tests -v` passed (5 backend integration tests), applying migration `0006_experiment_plans`; assertions verify request-changes/reject do not queue, approval queues exactly one run, concurrent repeated approval remains idempotent, approved configuration is frozen, and configuration edits create a new revision. PostgreSQL runtime was unverified at the end of Phase 05; Phase 06 execution verification is summarized below.

Phase 06 verification: `npm run build` passes; `npm test -- --reporter=dot` passes (12 UI tests), including result score, configuration, dependency versions, plot link/PCA labeling, logs, and graph links. `python -m unittest discover -s tests -v` passes (8 backend integration tests), applying migration `0007_experiment_execution`; a real approved K-means run produces a silhouette score and SVG plot, an expired worker lease is recovered without duplicate artifacts, a tampered CSV fails on fingerprint mismatch, active cancellation prevents publication, a one-second test deadline terminates a sleeping child process, and nonmembers cannot read logs or artifacts. `python -m compileall -q backend` and `docker compose --env-file backend/.env config --quiet` pass. The worker integration tests execute against SQLite; PostgreSQL Compose runtime was not available and remains unverified.

## Design source

See `docs/ui-audit.md` and the extracted Stitch design in `stitch_episteme_ai_researchgraph/`. The original ZIP and pre-existing `docs/ui-audit.md` were not present in the starting workspace.

## Phase 08: Search, saved views, and Activity

Global Search is available from the top bar and page actions. Enter a phrase to query the current workspace; grouped results include graph nodes, source records, page-numbered excerpts, and experiment runs. Use the result to open its matching inspector or run details. Results page within each type group; searches are scoped to workspaces the signed-in account can access.

In Graph, filter by node type and relationship or choose a Focused Topic to show that topic and directly connected nodes. **Save view** stores the current filters in the workspace. Select a saved view to reopen it after returning or reloading; **Rename** and **Delete** manage the selected view. Only owners and editors can change saved views.

Activity polls every five seconds and shows a Live · polling or Reconnecting state. Source ingestion, agent review, individual agent proposals, proposal decisions, and experiment run state events link to their related object. The current agent and experiment workflows do not persist resumable/redirectable checkpoints, so Activity does not display Pause or Redirect controls.

Migration `0009_search_views_activity` is applied on startup by the API container. PostgreSQL full-text search is implemented, but its live runtime path could not be exercised here; the tests use SQLite's compatible fallback. At the Phase 08 checkpoint, the targeted backend test and 14 frontend tests passed. The full backend suite at that checkpoint encountered Windows multiprocessing pipe permission errors in existing experiment worker checks; see `progress.md` for its run summary.

## Phase 09: Markdown reports and read-only sharing

Choose **Export** in the top bar to open the report dialog. Select source links, researcher notes, accepted relationships, experiment configurations, recorded metrics, and limitations; notes are unchecked by default. Generate the server-side preview, inspect the exact Markdown snapshot, and download that same saved snapshot. Raw uploads, private excerpts, storage paths, and run logs are never included in the Markdown serializer. The separate **Download full private JSON trail** action is explicitly labeled and asks for confirmation because it can contain workspace-private content.

Choose **Share a snapshot** from the Export dialog to open the owner-controlled Share dialog. Choose the fields, generate and inspect the exact snapshot, check the review confirmation, and issue its read-only link. The unguessable token is returned once and is not stored; the database retains only its SHA-256 token reference. Copy the link at issuance. Published snapshots are immutable: changes to workspace records do not change a link's content. To share updates, create and review a new snapshot. The owner can revoke a published link from the Share dialog; its public endpoint then returns not found. Editors and viewers can generate private report previews, but only the owner can issue or revoke links.

Public links open `/share/{token}` without sign-in. The page requests only `GET /api/shared/{token}` with credentials omitted, renders the snapshot as text, and does not load workspace data or call private workspace APIs. The public endpoint returns only the saved title and Markdown, with no-cache headers. A token grants access only to that selected snapshot. Upload bytes, private excerpt rows, logs, artifacts, and the general workspace export endpoint are not reachable through it.

Phase 09 workspace endpoints:

- `POST /api/workspaces/{wid}/reports/snapshots/preview`: validate field options and save a draft with the generated Markdown.
- `GET /api/workspaces/{wid}/reports/snapshots`: owner-only list of published and revoked snapshot metadata (no token or content).
- `GET /api/workspaces/{wid}/reports/snapshots/{snapshot_id}/download`: membership-authorized Markdown download of the saved snapshot.
- `POST /api/workspaces/{wid}/reports/snapshots/{snapshot_id}/publish`: owner-only publication of a draft; returns the unrepeatable raw token once.
- `POST /api/workspaces/{wid}/reports/snapshots/{snapshot_id}/revoke`: owner-only, persistent revocation.
- `GET /api/shared/{token}`: public read-only access to the matching published snapshot only; invalid and revoked links return 404.

Migration `0010_report_snapshots` persists immutable Markdown, selected options, creator, state, timestamps, and a unique nullable token hash. Run the normal Alembic-upgrading API startup; no additional provider or environment setup is required.

**Phase 09 verification:** `npm run build` passed; `npm test -- --reporter=dot` passed (17 UI tests), including preview selection, publish-after-review, signed-out snapshot rendering with `credentials: omit`, and revoked-link state. The focused backend integration test passed against SQLite after applying migrations through `0010_report_snapshots`; it verifies saved run/dataset references and actual metric values, selectable notes and fields, exclusion of upload paths/excerpts/logs/artifacts, owner-only publication/revocation, hashed tokens, signed-out scope, immutable snapshots, and post-revocation denial. `python -m compileall -q backend` and `docker compose --env-file backend/.env config --quiet` passed. A full backend discovery run passed 10 of 11 tests; the existing simultaneous plan-approval SQLite test errored on its unique run-per-plan constraint. Live PostgreSQL behavior remains unverified because Docker is unavailable.

## Phase 10: Final screen map and responsive/accessibility pass

The Stitch light theme and shared workspace shell are retained. The screen map is:

- **Sign In / Sign Up:** protected-session entry, registration validation, and accessible field errors.
- **Workspace picker:** create, rename, open an existing workspace, or explicitly open the demo workspace.
- **Graph:** React Flow and a keyboard-readable List alternative, filters/saved views, node and relationship inspectors, and visibly distinct proposed edges.
- **Sources:** searchable source list, ingestion state, reading/CSV inspector, and source actions.
- **Runs:** typed clustering proposal, exact approval scope, revision decisions, queue state, results, what-if lineage, and comparisons.
- **Activity:** agent review, evidence/proposal decisions, specialist history, and linked workspace events.
- **Export / Share dialogs:** server-generated Markdown preview/download and owner-controlled snapshot publication/revocation; signed-out shares open on their own read-only route.

The cleanup removes sidebar item counts and the Graph List count, suppresses duplicate Add controls when the Graph or Sources list is empty, and keeps one clear empty-state action. Empty Research Memory is no longer repeated as a summary under Runs. Stale worker-phase messaging is replaced by the saved run state and worker status. Demo fixtures remain labeled and appear only in the explicit demo workspace/provider flow. Search, export, settings, and account actions remain available from the shared top bar; node, source, relationship, and proposal actions stay with their relevant inspectors or lists.

At tablet widths (768px), the workspace navigation collapses behind a labeled toggle and backdrop; inspectors remain closeable. At phone width (390px), navigation remains sticky and touch-operable, the Graph toolbar scrolls horizontally, the list alternative avoids canvas-only access, and source reading, plan approval, and run status remain available without document-width overflow. Visible keyboard focus, field error associations, dialog labeling, Escape handling, focus trapping/restoration, and readable secondary text are covered by the UI changes and tests.

**Phase 10 verification:** `npm run build` passed (Vite reports the existing advisory that the minified JS chunk is slightly over 500 kB); `npm test -- --reporter=dot` passed (18 UI tests). The focused demo-account regression passed against temporary SQLite through migration `0010_report_snapshots`. Browser checks exercised the demo Graph, Sources, Runs, Activity, List alternative, tablet navigation toggle, and a real mobile proposal approval. At 1440px and 768px the document width matched the viewport; at 390px the document width was 375px (no horizontal overflow). A keyboard Tab reached the Activity navigation button with `:focus-visible` active and a 2.4px indigo outline. Representative text contrast measured 4.76:1–5.90:1 on white, and active navigation measured 6.96:1. Approval persisted one queued run and showed “Waiting for the experiment worker to claim this approved run”; the worker was not started for this screen audit, so no new browser-generated score is claimed. No page errors occurred after the final reload. Desktop Graph and phone Runs screenshots were captured for the submission.
## Phase 11: Release build and delivery

The release Compose profile adds an Nginx image that serves the compiled Vite application and proxies same-origin `/api/` requests to FastAPI. `Dockerfile.web` builds from the lockfile with `npm ci`; `.dockerignore` prevents `.env` and local state from entering the image build context. Vite's local preview also proxies `/api/` to `localhost:8000`.

### Windows PowerShell release startup

```powershell
if (-not (Test-Path backend/.env)) { Copy-Item .env.example backend/.env }
# Set a unique POSTGRES_PASSWORD; keep live provider values empty for demo mode.
docker compose --env-file backend/.env --profile release up --build db api worker experiment-worker web-release
```

Open <http://localhost:4173>. The development workflow remains `docker compose --env-file backend/.env up --build` and <http://localhost:5173>. Stop either stack with Ctrl+C or `docker compose --env-file backend/.env down`; `docker compose --env-file backend/.env down -v` deletes persistent database and file volumes. The API applies Alembic migrations before serving. The local seeded account is `demo@example.org` with the `DEMO_PASSWORD` value (default `EpistemeDemo!2026`); create it once with `docker compose --env-file backend/.env exec api python -m app.seed_demo`. Sign in, select **Open demo workspace**, and follow the Sources → Graph → agent review → Runs → approved experiment → Export path. Newly created workspaces start empty. Demo research-agent output is fixture-based and labeled; the synthetic clustering dataset is deterministic, local CPU output, not scientific evidence.

### Release checks and current limits

`npm run build` passed with a 503.94 kB minified JavaScript chunk advisory. `npm test -- --reporter=dot` passed 18 tests. From `backend`, `python -m unittest discover -s tests -v` passed all 12 integration tests on SQLite through migration `0010_report_snapshots`; `python -m compileall -q backend` and `docker compose --env-file backend/.env config --quiet` passed. The experiment timeout and recovery tests passed after replacing multiprocessing-pipe IPC with a killable subprocess and short-lived JSON request/result files. This local run did not exercise PostgreSQL, Docker image builds, Nginx routing, or the persistent worker containers: Docker Engine was unavailable and the local PostgreSQL service had no reachable listener. Browser automation could not be started in this release environment. See the evidence matrix and blocked checks in [progress.md](progress.md).

The verified demo CPU computation used 120 deterministic synthetic rows, K-means (k=3, seed 17), and measured silhouette 0.8162, Calinski–Harabasz 1062.9277, and Davies–Bouldin 0.2497. These values describe the synthetic fixture only. A seven-slide content outline is at [submission/phase11-12-deck-outline.md](submission/phase11-12-deck-outline.md); it is not a final screenshot-backed deck.

## Phase 12: Submission evidence

The outline provides seven slide narratives, source references, and capture guidance. The Stitch image is only a design reference. Replace it with current-app screenshots captured from a verified release run; redact account identifiers and private excerpts. No PowerPoint/PPTX or rendered deck was generated because the presentation workspace tool was not available and current browser capture could not be verified. See [progress.md](progress.md) for the phase-by-phase release matrix and exact blockers.


## Phase 10A: Research Chat and Conversation Memory

Open **Research Chat** in workspace navigation, or open a source/graph paper inspector and choose **Ask about this paper**. The selected paper appears above the composer. Choose **Selected sources** to compare papers, **Workspace-wide evidence** to retrieve from ready workspace sources, or **General conversation** for model knowledge. PDF ingestion must finish before extracted evidence is available. Manual references and scanned PDFs without extracted text cannot support grounded claims. Figures and tables are limited to the text actually extracted by the existing ingestion worker.

Send with the button or Ctrl/Command+Enter. Replies have persisted generating, complete, stopped, and failed states. Stop discards late provider results. Retry/regenerate uses the saved question without adding another user turn; a failed network send reuses its request key. Responses are fetched by polling, matching the existing stack; this implementation does not stream partial tokens. Interrupted generations become retryable after 100 seconds when the thread is opened/polled.

Use history search to find titles or message text, reopen a conversation, rename, archive/restore, or permanently delete it after confirmation. **Edit in new branch** preserves the original and copies preceding authorized turns into a clearly marked conversation. Independently created branches and explicitly saved memories remain separate when an original conversation is deleted. Select a numbered citation to open the exact stored excerpt with title and page; access is checked again on every open.

**Remember in this workspace** explicitly saves private context for this user in this workspace. Review/edit the text before confirming. **Workspace memories** lets you edit, disable, or delete it. Turn off **Use saved memories** before sending in a new chat to omit these memories. Conversation history and its rolling summary are separate from explicit memories and from the existing agent Research Memory. Turning memory off removes it from future memory lookups; earlier turns already quoting it remain part of that thread. Start a new chat with memory disabled to omit those earlier turns too.

Answers and excerpts can be saved as graph notes after preview confirmation. Relationship previews require selecting actual graph nodes and confirming before adding an edge. **Draft experiment** previews a question and dataset, then creates a clustering proposal using the existing supported template. Review/edit and approve that proposal in **Runs** before a worker can execute it. Chat never approves or executes plans automatically. These graph actions require editor/owner permission.

Configure the API service's environment (never a `VITE_` variable):

```dotenv
AI_PROVIDER=mistral
AI_MODEL=mistral-small-2603
AI_API_KEY=<your server-side secret>
```

Use `AI_PROVIDER=demo` for clearly labeled extractive fixtures; demo does not simulate a reasoning model. The server adapter uses Mistral's [chat completions API and JSON output](https://docs.mistral.ai/api/endpoint/chat). Agent graph reviews retain their existing `AGENT_PROVIDER` settings. Invoke Compose with `--env-file backend/.env`; it passes AI settings to both the API and paper worker. Native startup and direct backend imports automatically load `backend/.env` by default. Direct process/Compose overrides take precedence; the native launcher makes its selected env file authoritative for child processes. Apply `alembic upgrade head` from `backend` before starting the changed API. Set a working `DATABASE_URL`, or use `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, and optional `POSTGRES_HOST`/`POSTGRES_PORT` for the local connection fallback. `DATABASE_URL` takes precedence. Never commit real keys or connection strings.

HTTP 402 means the provider account needs its credits/billing checked; 401/403 indicates rejected credentials or model access; 429 is retryable rate limiting. Other provider/network failures keep the question intact and display a safe retry message without provider response bodies or secrets. Local acceptance details and remaining release gates are recorded in [Phase 10A progress](docs/phase10a-progress.md). PostgreSQL and successful live Mistral completion must still pass the release matrix before claiming production acceptance.
# AI Research Agent Team and Experiment Learning

The **Research Team** workspace view connects Sources, reviewed Graph connections, approved Runs, and Activity. It uses the existing Mistral adapter for paper/graph inference and the registered CPU clustering template for experiments. Demo paper/graph responses are explicitly labeled fixtures. Experiment planning and evaluation are deterministic, evidence-based policies; the locally measured metrics come from scikit-learn execution.

Apply the additive migration with `cd backend; python -m alembic upgrade head` using your existing database settings, then run the API, ingestion worker (`python -m app.worker`), experiment worker (`python -m app.experiment_worker`), and frontend. The ingestion worker also advances the persisted LangGraph team checkpoints. The existing `backend/dev.py --demo` launcher starts the app services together. Keep your current environment file and database volume.

## Reproducible CPU demo

1. Run `python scripts/create-team-fixtures.py`. This creates three **synthetic demonstration papers**, each with methods on page 1 and evaluation/metrics on page 2, plus `sparse.csv`. These are fixtures, not published research.
2. Sign in, create a workspace and a research question. In **Sources → Add paper**, upload all three PDFs from `backend/data/team-demo-fixtures`. Wait for ingestion to finish.
3. In **Research Team**, select the question, the three papers and **Synthetic clustering demo dataset v1**. Start the workflow. Paper Agent extraction cites stored pages, labels paper-reported metrics, and explicitly records missing details. Open **Paper evidence → Connections** to review both papers' evidence. Accept one shared-method link and reject another using **Dismiss**; only acceptance creates a graph link.
4. Open **Review / edit experiment plan**. Review the template version, numeric features, scaling, missing-value policy, cluster count, seed and metrics. The draft explicitly says that no local result exists. Enter a decision reason and **Approve and run**. Inspect the persisted measured metrics, dataset fingerprint, logs and private plot in Runs. Activity links back to the workflow and its four agent handoffs. Reloading preserves the workflow; restarting services resumes its saved checkpoint.
5. Upload `sparse.csv` as a CSV source. Generate a new plan for this exact dataset version. Change **Missing values** to **drop rows**, enter a revision reason and save a new revision. Approve it. Only two complete rows remain for three clusters, producing the supported `insufficient_rows_after_drop` failure.
6. Open that failed run. Review its original error/logs and the exact `drop_rows → mean_impute` configuration diff. Choose **Apply proposed fix in a new plan**, inspect the copied configuration and approve. The retry succeeds and the original failure links to its plan, decision, retry and outcome. Original settings/logs remain preserved.
7. Generate a later proposal for the same CSV version or matching column schema. Its history-informed recommendation cites the earlier successful retry and explains applicability. Only a matching successful retry makes the correction **proven**. Rejected, unsuccessful and unexecuted attempts remain visible with their actual outcomes. Rejecting this later draft creates no job.
8. In Research Team, **Review suggested next step** creates an idempotent draft with an exact one-parameter diff. Approve, edit or reject it in Runs. Comparing completed variants shows changed datasets, inputs, preprocessing and seeds; internal clustering metrics use all usable rows and **no train/test split**. These are distinct from literature-reported paper metrics.

Observed synthetic benchmark: K-means v1, two features, standard scaling, mean imputation, three clusters, seed 17, all 120 usable rows: silhouette **0.816192**, Calinski–Harabasz **1062.927685**, Davies–Bouldin **0.249740**. Sparse CSV retry: 10 usable rows, same settings, no test split: silhouette **0.495845**, Calinski–Harabasz **10.250000**, Davies–Bouldin **0.248862**. These describe different datasets and are not an improvement claim.

## Verification

`npm run build` and `npm test` validate the frontend. `cd backend; python -m unittest discover -s tests` exercises migrated persistence, workspace authorization, citation validation and bounded CPU execution. With an isolated **demo** stack running, execute `node scripts/research-team.e2e.mjs` (installed Chrome required) after generating fixtures. This creates disposable test accounts/workspace and drives real UI uploads, decisions, failure/retry and memory reuse against the API/database/workers. It saves a JSON report and desktop/mobile screenshots under ignored `backend/data/team-demo-evidence/`. `scripts/verify-team-restart.py` optionally resumes an earlier fixture workflow after an actual API/worker restart; it only supports the disposable accounts created by that browser script.

The 29 November 2026 acceptance run used isolated PostgreSQL 18.4, with existing database credentials and data unchanged. The configured original PostgreSQL account still failed authentication; Docker was unavailable. Live Mistral quality and production Compose deployment were not verified by this fixture-backed run. See [workflow verification and progress](docs/research-team-progress.md) and [captured evidence](docs/research-team-evidence/report.json).

## Agent Accuracy, Collaboration and Learning

The Research Team now retrieves reviewed paper corrections, graph decisions, compatible experiment fixes and evaluation feedback/outcomes. It does not retrain Mistral. **Used previous work** shows why a prior record applies, its actual outcome and a link to inspect it. Researcher approval, valid references, fixture matches and measured outcomes are different signals.

For the normal server, retain `backend/.env` (or choose it with `--env-file`). The new four-agent workflow uses one server-side `AI_PROVIDER=mistral`, `AI_MODEL` and `AI_API_KEY` configuration. Paper and Graph generation reuse the Mistral adapter; Experiment/Evaluation validation, numerical comparisons and execution use registered deterministic policies and the CPU worker. No per-agent credential is required. Apply `python -m alembic upgrade head` from `backend` for additive migration 0014.

For reproducible synthetic UI acceptance when the configured database cannot authenticate, use installed native PostgreSQL:

```powershell
python scripts/create-accuracy-fixtures.py
python backend/dev.py --demo --demo-db --db-port 55434 --api-port 8002 --web-port 5174
```

This serves the UI at **http://127.0.0.1:5174** and API at **http://127.0.0.1:8002**, starts both workers, and uses `backend/data/local-demo-pg`. Original credentials/data are not reset; existing app processes are left running. The explicit demo database uses trust authentication on loopback only and requires `--demo`; use it only for disposable synthetic work. `scripts/start-dev.ps1 -Demo -DemoDb -DbPort 55434 -ApiPort 8002 -WebPort 5174` exposes the same path. Ctrl+C stops this launcher’s app processes and retains database files. Normal external-database startup remains `python backend/dev.py --external-db --env-file backend/.env` with working configured credentials.

Demo:

1. Sign up/sign in and create a workspace/question. Upload the three PDFs from `backend/data/accuracy-demo-fixtures` through Sources. These papers deliberately contain separate validation and held-out test results and are labeled synthetic fixtures.
2. Analyze a paper. Open its page citations. **Review / correct extraction** saves an exact supported correction, old/new value, evidence and rationale. Reanalyze to use it. The extraction feedback checkbox allows comparison with memory disabled. Corrections from other papers are reminders only; their numbers cannot fill missing values.
3. Start Research Team with the question, papers and versioned synthetic dataset. The default **Pause for graph review** waits for decisions before drafting an experiment. Open Paper evidence → Connections; Edit, Accept and Dismiss the pending proposals. Dismiss means reject. A shared method supports a method-only link; explicit dataset identifiers/versions are checked separately. Every pending suggestion must be reviewed to advance the default gated flow.
4. Review the exact experiment template, dataset, columns, preprocessing, seed, evaluation protocol, metrics, preflight and prior work. Approve one saved revision to queue one CPU run. Read measured results/logs/artifacts and handoffs. Literature-reported values remain separate from local clustering scores.
5. In Research Team, **Review evaluation** records misleading/useful/unhelpful feedback. **Re-evaluate with current feedback** creates a new auditable interpretation. **Review adapted proposal** opens one prefilled editable draft with an exact diff and run reference; it never executes without approval. Negative measured follow-ups reduce the priority of repeating that same count; uncertain cases can suggest a controlled seed repeat.
6. Upload `sparse.csv`. Generate a plan for this exact CSV version; select drop_rows, save a new revision and inspect the preflight warning before deliberately approving the supported failure. Review the exact drop_rows→mean_impute diff, approve its separate retry, then generate a later compatible plan to see the earlier successful retry cited. Rejection creates no run; repeated approval returns the same run.
7. Open **Agent collaboration and learning** to inspect role-specific feedback and typed task contracts. Reload/restart to confirm persistence. A correction or changed/inaccessible citation marks dependent proposals stale; stale feedback remains as an audit entry and is not retrieved. Private Research Chat memory is separate.

Measured deterministic checks improved from **5/12 to 12/12** on a fixed synthetic rubric; the full backend suite passed **31/31**, React tests **29/29**, and the actual PostgreSQL/browser/worker workflow passed **12 checks**. These are scoped behavior counts, not live-model scientific accuracy. The configured Mistral endpoint returned HTTP 402, and production Docker deployment remains unverified. See [role-by-role results, commands, screenshots and limitations](docs/agent-accuracy-progress.md).


The isolated demo launcher sets a separate `episteme_synthetic_demo_session` cookie, so signing into the synthetic demo preserves an existing original-app session on loopback. The normal session-cookie default is unchanged. This isolation was verified in the browser acceptance run.
