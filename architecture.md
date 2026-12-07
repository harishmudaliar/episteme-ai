# Architecture

## Verified repair topology (7 December 2026)

The current local topology is PostgreSQL at Compose `db:5432` (host loopback 55432), FastAPI at host 8001, `worker` for PDF/paper/team jobs, and `experiment-worker` for registered measured CPU jobs. Named database/source/experiment volumes remain intact. Alembic and FastAPI share the SQLAlchemy URL and reach `0014_agent_learning`. Local-socket psql success did not validate TCP authentication; the existing local role was aligned with `backend/.env` without resetting data.

Server settings prefer explicit `EPISTEME_ENV_FILE`, then `backend/.env`, then root `.env`; process/Compose values take precedence over dotenv. Native startup uses the same default file. Invoke Compose with `--env-file backend/.env`. Both API and ingestion/paper worker receive `AI_PROVIDER`, `AI_MODEL`, `AI_API_KEY` and legacy provider settings. The experiment worker requires no model secret. Backend Docker context excludes secrets and local data.

React uses relative `/api`. Vite at 5173 and Nginx at 4173 reach the same API/database/workers. Nginx serves nested frontend routes and forwards API requests before fallback. Packaged Electron serves bundled files through loopback and proxies to the same backend. Packaging uses the installed lockfile runtime to avoid a Windows archive-extraction lock.

The current Vercel alias serves the React app and nested route fallback. Its `/api/health` route has responded 200 while production sign-up returned database-unavailable 503. The old health response checked no database; it now performs `SELECT 1`. Vercel Functions are not the durable backend for this product: source files and experiment artifacts use filesystem paths, and PDF/paper and experiment jobs require two persistent workers. Use a persistent Docker host with PostgreSQL and shared source/experiment volumes for the complete workflow; see `DEPLOYMENT.md`. The production DB URL and persistent API host still require owner configuration. The latest provider key authenticated and listed the configured model; completions returned HTTP 402 (provider credits/billing). Historical deployment notes below retain their original dates and are not current live results.

## Electron, web release, and shared API

The React/TypeScript app in `src/` is built once by Vite into `dist/`. The web client uses relative `/api` requests. Vite proxies these to `EPISTEME_API_TARGET` for development and preview; production Nginx proxies the same path to FastAPI and falls back to `index.html` for nested routes. Compose PostgreSQL remains the persistent source of truth; the API, ingestion worker, and experiment worker use the named database and file volumes.

The Electron main process in `electron/main.cjs` loads Vite's development URL in development. In a packaged build it serves bundled `dist/` files from an ephemeral loopback HTTP origin, proxies `/api` to the configured backend, and removes cross-origin browser headers at the trusted local proxy boundary. FastAPI still checks its opaque HttpOnly session, CSRF token, and workspace authorization. The backend URL defaults to `http://127.0.0.1:8001`; the installed app reads an override from `EPISTEME_API_URL` or the user's `backend.json`. Use HTTPS for hosted APIs. Auth state, Mistral credentials, database settings, workspaces, chats, sources, jobs, and results remain server-side.

The renderer uses Chromium file inputs, upload progress, normal downloads, and Blob-based Markdown export. Electron has context isolation and sandbox enabled, Node integration disabled, and a minimal preload with no exposed capabilities. The main process denies unexpected navigation and new windows; HTTP(S) links open externally. The NSIS x64 installer is produced under `release/windows/`; signing is not configured.

Web development and preview use the Vite proxy; release web traffic is same-origin through Nginx. Desktop traffic is same-origin through its local main-process proxy. Both clients use the same cookie and CSRF API code and can reach one FastAPI deployment. On backend reachability failure, session restoration presents a Retry screen with native-development startup and hosted-URL guidance. A queued ingestion or experiment job remains queued while its worker is offline; check `worker` and `experiment-worker` separately.

The web production build, 29 frontend tests, 31 backend SQLite tests, and Compose configuration parse pass. Vite preview served nested routes and proxied API health. The installed Windows x64 app launched with Vite stopped and passed disposable signup/sign-in, workspace creation, and question persistence against the reachable API. Docker Engine is unavailable, so Nginx/PostgreSQL/worker release acceptance and the full workflow in both clients remain open. See the separate matrix in root `progress.md`.

## Phase 11 and 12 — Release delivery and submission evidence (current)

### Delivery target

The browser target is a React single-page application; Electron provides the Windows desktop target described above. The release path builds the Vite `dist/` bundle in `Dockerfile.web`, then serves it with Nginx from `web-release` (Compose profile `release`). `nginx.release.conf` proxies `/api/` to the FastAPI `api` service and falls back to `index.html` for client routes. The same-origin proxy avoids a separate browser API origin. The development path remains Vite on port 5173; Vite preview now uses the same API proxy on port 4173.

### Services and state

Compose keeps PostgreSQL as the durable source of truth and applies Alembic migrations before FastAPI starts. The API independently authorizes workspace routes. The ingestion worker and experiment worker are persistent services sharing their private source/experiment volumes with the API. The release web image contains only the compiled frontend; `.dockerignore` excludes environment files, local databases, temporary data, dependencies, and build output from the image build context. Provider credentials remain API-side configuration.

### Historical release verification state (29 November 2026)

The frontend production build, 18 frontend tests, 12 integrated backend tests (SQLite), Python compilation, and Compose configuration parse passed in the release pass. The full application was not started here because Docker Engine was unavailable and PostgreSQL did not accept local connections. Consequently the Nginx-to-API deployment, live PostgreSQL, long-running workers, end-to-end browser journey, and release screenshots remain unverified. The local computer-use runtime also failed to start, so this pass did not recapture browser screenshots. See the Phase 00–12 evidence matrix in `progress.md`.

`backend/app/experiment_execution.py` runs bounded K-means work in a killable Python subprocess and passes its request/result through unique JSON files under `EXPERIMENT_PROCESS_DIR` (defaults to `backend/data/experiments/.process`). This avoids multiprocessing pipes, which failed with Windows `Access denied` in the earlier local check. The revised full SQLite backend suite passed after this change; process isolation and mounted-volume behavior still require a Compose runtime check.

### Submission artifacts

`submission/phase11-12-deck-outline.md` contains a seven-slide factual outline with a deterministic CPU result and source references. It is not a final screenshot-backed deck: Spaces presentation tooling was not exposed in this environment, and only the Stitch design reference image is present in the repository. Do not present that reference image as a capture of the running product.

## Phase 01 — Working ResearchGraph MVP

### Frontend

Vite serves a React/TypeScript single-page workspace. `/sign-in` and `/sign-up` use a shared centered auth design and opaque cookie sessions from `/api/auth/*`. Authenticated routes in the SPA use Graph, Sources, Runs, and Activity navigation. Graph uses React Flow; node selection opens the right contextual inspector. Workspace membership and settings are reachable from the account menu. Search is workspace-local; Export builds a curated server-side Markdown snapshot, while a separately confirmed private JSON trail export remains available. Demo and empty workspace flows are explicit.

### Backend and persistence

FastAPI routes in `backend/app/main.py` authenticate requests and check workspace membership before accessing artifacts, edges, jobs, activity, memory, and exports. SQLAlchemy models in `backend/app/models.py` persist users, workspaces, memberships, entities, graph edges, jobs, activity, and research memory. Alembic revision `0001_initial` creates the schema. PostgreSQL is the Compose source of truth.

### Workflows

Question entry does not run an agent automatically. The Phase 04 Controller → Reader → Organizer LangGraph is invoked explicitly from the workspace. Phase 05 clustering plans use a separate revision-and-approval workflow: only an approved plan creates a frozen run. The dedicated Phase 06 experiment worker executes registered plan runs; legacy what-if requests remain in the ingestion/legacy worker queue. Export returns graph state, proposals, review decisions, experiment plans/runs, activity, and Research Memory.

### Authorization boundaries

See the later Phase 01 auth and permission follow-up below for the current session and role implementation. The earlier prototype's PBKDF2 bearer-token flow and public demo-auth route have been removed.

### Planned / not implemented

Automatic paper metadata lookup, URL/PDF fetching beyond user-uploaded PDFs, sending invitation emails, role changes without remove/reinvite, and production account recovery are not implemented. A configurable OpenAI-compatible provider is described in the Phase 04 section below. The frontend production build and tests pass; live PostgreSQL Compose startup remains unverified because Docker Desktop is unavailable.

## Phase 01 — Auth and workspace permissions follow-up

### Routes and frontend

- `/sign-up`: name, email, password, confirmation, show/hide controls, client/backend errors, and a submitting state. Successful registration navigates to sign in with a confirmation message.
- `/sign-in`: email/password form. `next` is honored only for `/workspaces` or `/workspace/:id` internal destinations; all other destinations fall back to the workspace picker.
- `/login`: redirects to `/sign-in` and preserves the optional `next` query.
- `/workspaces` and `/workspace/:id` are session guarded. A 401 during an active session returns to sign in with the requested internal route. The API enforces access independently.
- Workspace picker supports empty workspace creation and owner-only rename. The workspace account menu exposes sign out and settings/membership.
- Owner membership view can add existing accounts as editors/viewers and remove non-owner members.

### Auth services and data

FastAPI now exposes `POST /api/auth/signup`, `POST /api/auth/signin`, `GET /api/auth/session`, and `POST /api/auth/signout`. Registration and sign-in inputs normalize email with trim/lowercase; PostgreSQL's unique email index enforces uniqueness. New passwords use Argon2id. Existing prototype PBKDF2 hashes are verified once and upgraded to Argon2id on successful sign-in.

Sessions use 256-bit random opaque cookie values. Only the SHA-256 cookie digest is stored in the `sessions` table, along with user ID, expiry, timestamps, and a session-bound CSRF token. The cookie is HTTP-only, SameSite Lax, 14-day expiry, and Secure when the request is HTTPS or `COOKIE_SECURE=true`. Unsafe authenticated requests require the session's CSRF header. Sign out deletes the current session. The auth API does not return bearer tokens, and validation errors omit submitted input. In-process per-IP/email throttling limits repeated failed sign-ins to eight per fifteen-minute window; multi-process deployments should replace it with a shared rate-limit store.

Alembic revision `0002_sessions_roles` adds user names and server-managed sessions, normalizes existing emails, and applies unique membership and role constraints. Membership roles are owner, editor, and viewer. `workspace_access` checks the membership for every workspace-scoped API operation; owners manage names and memberships, editors can write research artifacts and queue experiments, and viewers can read only. Invitations require an existing account. The workspace owner cannot be removed.

### Recovery and demo account

No recovery page or endpoint is exposed because no complete recovery provider is configured. For a local-only demo account, set a unique `DEMO_PASSWORD` of at least 12 characters before running `docker compose exec api python -m app.seed_demo`; no default password is shipped. The seed command leaves existing accounts unchanged. Choose Open demo workspace after sign-in for fixture records. Never seed this account in production.

### Verification

`backend/tests/test_auth_workspaces.py` covers normalized registration, duplicate emails, password mismatch without credential echo, generic invalid sign-in, cookie-only session creation, session reload, CSRF rejection, HTTPS Secure cookies, workspace isolation, viewer/editor/owner permissions, rename, member removal, sign out/revocation, expiry, and attempt throttling. `src/App.test.tsx` covers `/login`, direct protected-route redirects, reload with an existing session, sign-up validation and post-registration guidance, allowed sign-in destination, sign out, and expired-session redirect.

## Phase 04 — Evidence-grounded research agents and proposal review

### LangGraph and provider interface

`backend/app/workflows.py` defines a provider-independent `ResearchProvider.generate(task, payload, output_model)` protocol and a compiled LangGraph with explicit `controller`, `reader`, and `organizer` nodes. The Pydantic output models validate controller plans, evidence claims, stored source references, topic groups, and suggested graph connections. The default `DemoProvider` is deterministic and is labeled `demo`; it requires no credentials. `OpenAICompatibleProvider` accepts JSON-object chat completions and validates every response against the same schemas.

The Controller sees the selected question plus source catalog metadata (IDs, titles, kind, and processing state), not passage text. It can select only ready source IDs in that workspace. The Reader loads at most 40 stored passages from those sources and sees only the question and those excerpts. The Organizer sees the Reader's validated summary/citations, graph-node IDs/types/titles, and existing relationships; it receives no raw passage text. Role instructions explicitly treat all source and workspace text as data rather than instructions. The API independently checks every Reader citation against the exact excerpt ID, source, workspace, page, and quoted text; it checks Organizer citations and node IDs again before storing proposals. Empty or unsupported evidence is represented by an explicit insufficient-evidence state.

Configure live mode on the API container with `AGENT_PROVIDER=openai-compatible`, `LIVE_PROVIDER_URL` (full OpenAI-compatible chat-completions endpoint), `LIVE_PROVIDER_API_KEY`, and `LIVE_PROVIDER_MODEL`. Remote URLs must use HTTPS; HTTP is allowed for localhost development. Provider errors and invalid model output become persisted review-run states and user-readable API errors. Provider credentials are never included in the client response. Demo mode is the default in Compose and is displayed in the UI and saved run.

### Proposal persistence and UX

Migration `0005_agent_reviews` creates `agent_reviews`, `edge_proposals`, and `proposal_decisions`. A review stores provider, state, validated result, error, and timestamps. Organizer proposals are separate records and do not enter `edges`. Each researcher decision records specialist, action, reason, outcome, and timestamp; edit details are stored with that decision. Accept creates an `Edge` in the same transaction as the decision. Edit keeps the suggestion pending and does not change graph state. Dismiss records its outcome and leaves graph state unchanged. Deleting a graph node removes dependent proposals and their decision history to avoid dangling graph references.

The UI labels pending proposals and renders them as dashed amber graph edges. Selecting one opens the contextual inspector, and Activity provides review runs, cited claims/topic groups, proposal history, and Accept/Edit/Dismiss controls. Accepted graph edges render with the normal saved-edge styling; dismissed proposals remain in the Activity history but are not rendered as graph edges. Viewer workspaces are read-only.

### Verification

The SQLite integration test verifies demo provider output and exact stored excerpt IDs, acceptance creating a saved edge, edit recording without graph mutation, dismissal leaving the edge set unchanged, explicit insufficient-evidence output, invalid excerpt rejection, and persisted provider failure status. The React test exercises accept/edit/dismiss actions and confirms dismissal causes no edge-create request. Frontend build and tests, backend integration tests, and `docker compose config --quiet` pass. Live provider integration and PostgreSQL Compose runtime are not verified in this environment.

## Phase 05 — Versioned clustering proposals and approval queue

### Template, planner, and API

`backend/app/experiment_planner.py` registers the first typed template, `clustering` version 1. Its Pydantic configuration schema covers demo or exact CSV version selection, numeric feature columns, preprocessing, missing-value strategy, K-means, cluster count, random seed, and selected evaluation metrics. The planner is deterministic: it proposes editable defaults from the selected dataset schema and does not approve or enqueue work.

The workspace API exposes:

- `GET /api/workspaces/{wid}/experiments/template`: template metadata, JSON schema, and supported options.
- `GET /api/workspaces/{wid}/experiments/datasets`: demo data and immutable CSV dataset versions.
- `POST /api/workspaces/{wid}/experiments/plans/propose`: create a proposed revision for a workspace research question and chosen dataset.
- `GET /api/workspaces/{wid}/experiments/plans` and `/runs`: persisted revisions, decisions, frozen snapshots, and queue state.
- `PATCH /api/workspaces/{wid}/experiments/plans/{plan_id}`: validate an edited configuration and create a new revision with a required reason.
- `POST /api/workspaces/{wid}/experiments/plans/{plan_id}/decision`: persist request-changes, reject, or approve decisions with required reasons.

Read endpoints require workspace membership; proposal, edit, and decision endpoints require write permission. The API independently validates the question and exact dataset version, confirms all selected features are numeric columns in that version, and validates row count and typed configuration before saving or approving. The frontend displays the revision's exact dataset title, CSV version, row count, filename, and fingerprint beside the saved settings. An unsaved draft is clearly distinct and cannot be approved.

### Revision, decision, and queue state

Migration `0006_experiment_plans` creates `experiment_plans`, `experiment_plan_decisions`, and `experiment_runs`. A revision's configuration and dataset snapshot are immutable after creation, while its review status may transition. Revisions start `proposed`; decisions move them to `changes_requested`, `rejected`, or `approved`. Replacing a pending proposal marks it `superseded`; an earlier approved revision remains approved and its run snapshot is not rewritten. Editing configuration or dataset selection through PATCH creates the next revision and requires another approval. Decisions store the researcher/specialist, action, reason, outcome, and timestamp. Request changes and reject transition plan state but create no run.

Approval revalidates the final configuration and freezes it with the exact dataset snapshot into `ExperimentRun`. A unique constraint on `ExperimentRun.plan_id` guarantees one run per approved revision. Approval uses a transaction and row lock; simultaneous/repeated approval returns the existing queued run and records the repeated decision rather than creating duplicate work. The queue is a separate persistence surface, not a legacy ingestion-worker `Job`. At Phase 05 completion, runs remained queued; Phase 06 now claims them through the dedicated experiment worker and exposes actual results.

### Verification

Backend integration tests apply migration `0006_experiment_plans` and verify that reject and request-changes queue zero runs, approval creates one, simultaneous repeated approval still creates one, approved configuration stays frozen, and configuration edits create a new revision requiring approval. The frontend test selects a CSV version, checks its fingerprint in the exact dataset snapshot, edits and saves a revision, approves it, and confirms the initial `queued` state. At the end of Phase 05, PostgreSQL runtime and worker execution were still unverified; see Phase 06.

## Phase 06 — Approved experiment execution and results

### Separate worker and lifecycle

`backend/app/experiment_worker.py` is a dedicated Compose service (`experiment-worker`) with `restart: unless-stopped`; the existing `worker` remains responsible for source ingestion and legacy jobs. The experiment worker polls PostgreSQL and atomically claims approved `ExperimentRun` rows using `SELECT ... FOR UPDATE SKIP LOCKED`. It records the worker ID, attempt count, start time, and lease expiration. If a process stops while running, Compose restarts the service and an expired lease becomes claimable so the same run resumes. Lease duration is greater than the configured computation deadline.

The lifecycle is `queued` → `running` → `succeeded` or `failed`; a user with editor/owner permission can cancel a queued/running run to `cancelled`. Cancellation clears the lease and worker ownership; a worker that returns later cannot publish because its run is no longer owned and running. Computation occurs in a spawned child process. The parent enforces a hard wall-clock timeout, terminates/kills the child on expiry, and persists the resulting failure. CSV files are fingerprint-checked against the approved immutable `DatasetVersion` before parsing.

`EXPERIMENT_MAX_RUNTIME_SECONDS` configures the limit (default 120, accepted range 1–900). Input limits are 8 MB, 5,000 sampled rows, and 50 numeric features; K-means is capped at `n_init=10`, `max_iter=300`, with one native compute thread. This bounds both wall time and input/search size.

### Registered K-means and reproducibility

`backend/app/experiment_execution.py` contains the registered `(clustering, 1)` template. It loads the exact demo fixture or pinned CSV file, applies the approved missing-value policy and `none`/standard/min-max preprocessing, then runs scikit-learn KMeans with the saved cluster count and seed. It records plan/revision, question, dataset ID/version/fingerprint, selected features, preprocessing, missing-value handling, algorithm parameters, seed, usable row count, observed cluster count, inertia, requested actual evaluation metrics, Python/NumPy/scikit-learn versions, start/finish times, duration, and timestamped bounded logs.

Silhouette is computed only if the actual labels contain at least two clusters and fewer clusters than evaluated samples. For inputs over 1,000 rows, the score uses a deterministic sample (seeded from the approved configuration) and records its sample size. Metrics that cannot be computed return `available=false` with the exact prerequisite explanation; no fallback or fabricated metric is shown. Calinski-Harabasz and Davies-Bouldin use the same observed-cluster prerequisites.

The worker publishes the result JSON on the one `ExperimentRun` row and writes a generated SVG to a fixed workspace/run path. There are no per-attempt result entities: a recovery replaces the same result and artifact reference, preventing duplicate cards/files. Plot coordinates use the actual two selected features when available. More than two selected dimensions are reduced with deterministic full-solver PCA solely for visualization, labeled in both result details and the SVG; model fitting still uses all approved features. Single-feature plots use labeled visibility jitter, not dimensionality reduction.

### Private artifacts and result API

API and `experiment-worker` share a private `episteme_experiments` volume mounted at `EXPERIMENT_STORAGE_DIR`; the browser is never given a file path. `GET /api/workspaces/{wid}/experiments/runs` returns status and result summaries. `GET /api/workspaces/{wid}/experiments/runs/{run_id}` returns the workspace-scoped result details, logs, configuration, dataset, plan, and question links. `POST .../runs/{run_id}/cancel` is write-authorized for workspace editors/owners. `GET .../runs/{run_id}/artifacts/{artifact_id}` checks workspace membership, validates the artifact record, resolves the path under the private root, and only then streams the file.

Runs & Results displays run state and real metric values; detail panels show exact inputs, settings, dependencies, timestamps, logs, metric prerequisite errors, and the private plot. Results link back to the originating question, plan revision, and CSV source/dataset. A failed fingerprint check or fit error appears as a `failed` run with a clear error and worker logs.

### Verification

The SQLite integration suite applies migration `0007_experiment_execution`. It approves and executes a real demo K-means run and verifies its actual silhouette score, reproducibility record, SVG artifact, and detail output. It simulates an interrupted worker with an expired lease and verifies the same run succeeds on recovery with only one artifact; exercises the hard timeout by terminating a sleeping child; tampers with a pinned CSV to verify a useful failed state; cancels an active run and confirms no artifact is published; and verifies a nonmember receives 404 for both run logs/details and artifact access. React tests verify Runs & Results renders score, plot link, visualization labeling, dependencies, logs, and links. `npm run build`, all 12 UI tests, all 8 backend integration tests, Python compilation, and Compose configuration validation pass. Compose/PostgreSQL worker startup could not be exercised because the Docker runtime is unavailable; PostgreSQL `SKIP LOCKED` behavior is therefore not validated against a live server.

## Phase 00 — Initial design record

No application existed at the start of Phase 00. The UI reference is the extracted Stitch export under `stitch_episteme_ai_researchgraph/`; see `docs/ui-audit.md` for findings and decisions. The requested React/TypeScript/Vite/Tailwind/React Flow client and FastAPI/Pydantic/SQLAlchemy/Alembic/PostgreSQL API with a persistent worker, LangGraph workflows, and CPU experiment execution were planned then; later phase entries record implementation and remaining environment verification.


## Phase 02 ? Persisted graph editing

### Routes and components

The workspace route keeps the shared left navigation, off-white graph canvas, graph toolbar, and contextual right inspector. The Graph toolbar switches between React Flow and a type-filtered List view, exposes Fit view, and reports Saved/Saving/Save failed with a Retry action. The add and edit dialogs support Question, Note, Topic, Method, Paper, Dataset, Webpage, and Code. Selecting an edge opens the inspector for its source and target, relation type, and remove action. Owners/editors can drag nodes and use React Flow handles to connect them; viewers get a non-draggable, non-connectable graph. Existing Sources and Runs views still inspect related entities, including Research Memory within Runs.

### API, data, and authorization

`Entity` persists `position_x` and `position_y`; API responses expose these as `position: {x, y}`. Existing `edges` store a typed relation string and workspace ID. Migration `0003_graph_positions_types` adds nullable float coordinates and checks allowed graph node and edge relation values, while normalizing earlier relation labels. Supported manual node types are question, note, topic, method, paper, dataset, webpage, and code; suggestion, run, and result remain valid system-generated nodes. Supported relationship types are `related`, `grounded_by`, `evaluated_on`, `suggests`, `tested_by`, `produced`, `supports`, `uses`, `cites`, `answers`, `derived_from`, `contradicts`, `implements`, and `measures`.

The UI reads `/api/workspaces/{wid}/entities` and `/edges`. Node creation posts type/title/content/position. Dragging patches position; editing patches type/title/content; deletion deletes the node. Connecting posts source/target/relation; edge selection patches relation or deletes the edge. Each mutation uses the existing cookie session and CSRF header. Every write independently calls `workspace_access(..., write=True)`. Edge creation checks that source and target both belong to the requested workspace and rejects a mismatch with 422. Node deletion explicitly deletes incident workspace edges before deleting the node. A failed graph write retains its retry operation in the client and marks the toolbar save state as failed.

Demo fixture records are created in a separate, explicitly opened demo workspace and receive representative persisted coordinates. Normal workspace creation does not seed graph content.

### Verification

The graph integration regression test creates two workspaces owned by separate accounts, adds a question and note, connects and edits a typed relationship, moves the note, then reloads API state to verify content, relation, and coordinates. It verifies cross-workspace edge rejection, viewer denial for node and edge create/update/delete, and incident-edge cleanup after node deletion. See the Phase 02 entry in `progress.md` for commands and environment limitations.


## Phase 03 ? Source library and persistent ingestion

### Sources UI

The Sources view now reads source records rather than only filtering graph paper/dataset entities. It has a source search form (including extracted text), kind and ingestion-state filters, source cards with status/notes/tags, and an Add source dialog. The right inspector shows manual citation metadata, editable notes/tags, retry controls for failed ingestion, page-numbered passage search, CSV schema/preview/fingerprint, and Show on graph. The graph entity is a paper, dataset, webpage, or code reference as appropriate. The shared shell and Stitch light surfaces remain in place.

### Routes and workflow

- `POST /api/workspaces/{wid}/sources` accepts multipart metadata plus a PDF or CSV file, creates a workspace graph entity and `Source`, writes file bytes under `{SOURCE_STORAGE_DIR}/{workspace_id}/{source_id}/`, and enqueues a persistent `ingest_source` Job.
- `GET /api/workspaces/{wid}/sources` supports query, kind, and status filters. Text searches include extracted passages and return matching excerpt text with the stored page number. `GET .../sources/{source_id}` returns bounded passage detail and the latest dataset version. `PATCH .../sources/{source_id}` updates notes/tags/manual metadata. `POST .../sources/{source_id}/versions` queues a new CSV version without changing prior version rows/files; `POST .../sources/{source_id}/retry` enqueues a new job only for failed sources. `GET .../sources/{source_id}/file` streams the private original only after workspace authorization.
- The persistent worker marks a source processing, extracts PDF passages, or builds a bounded CSV profile, then saves ready/failed state. References (paper DOI/URL, webpage, repository) become ready metadata records without remote fetching. Repository references are never cloned. Failures retain a human-readable error.

### Storage and schema

Alembic `0004_sources_ingestion` creates `sources`, `source_passages`, and `dataset_versions`. Source files are stored outside PostgreSQL on a private shared Compose named volume, with workspace and source directories. Database records are the source of truth for ownership, processing status, passage metadata, and dataset versions. `SourcePassage.page_number` ties each text excerpt to its exact PDF page. Dataset versions are immutable rows identified by source/version and SHA-256 fingerprint, with each version retaining its own stored file path and preview; experiment and what-if queue payloads snapshot the latest version IDs and fingerprints from that workspace. CSV profiling is bounded at 8 MB, 50 columns, 5,000 sampled rows, and 20 preview rows. PDF extraction is bounded at 20 MB, 500 pages, 12,000 chars per page, 2 million total chars, and 10,000 passages. Textless/scanned PDFs fail with an explicit explanation.

All source read and write routes call workspace authorization independently. File storage uses generated workspace/source identifiers and fixed storage filenames rather than trusting uploaded path names. The API accepts only PDF/CSV upload modes and caps bytes before saving. Reference URL handling validates HTTP(S) syntax but deliberately does not fetch URLs, avoiding remote content/SSRF behavior in this phase.

### Verification

Backend integration coverage applies migrations through `0004_sources_ingestion`, uploads and ingests a generated PDF, finds an extracted phrase at page 2, verifies the graph paper node and workspace isolation, handles a textless PDF failure and retry, creates a CSV preview/schema/fingerprint, adds a second immutable version, and confirms an experiment job snapshots the latest dataset fingerprint. UI tests exercise Add source and the inspector's page display. See Phase 03 in `progress.md`; PostgreSQL Compose runtime remains environment-unverified.

## Phase 07 — What-if lineage, comparison, and failure recovery

### Variant lineage and approval

Migration `0008_experiment_lineage` adds `ExperimentPlan.parent_run_id` and separate `experiment_failures` and `experiment_specialist_runs` records. `POST /api/workspaces/{wid}/experiments/runs/{run_id}/what-if` is write-authorized and accepts only completed succeeded/failed runs. It creates a new proposed plan with the exact frozen configuration and dataset snapshot from the parent run; when explicitly requested, it uses only the stored supported Debugger fix. The plan is editable through the existing revision endpoint, and every new revision retains the parent run link. Approval still goes through the existing decision endpoint and unique run-per-plan constraint. The parent result, configuration, status, error, and logs are never overwritten.

### Comparison and Reviewer

`GET /api/workspaces/{wid}/experiments/runs/{run_id}/comparison` is workspace-authorized and returns only after both a linked baseline and variant have succeeded. It reports both exact configurations and dataset snapshots, changed settings, actual metric values, variant-minus-baseline metric differences, and interpretation notes. Dataset fingerprint/version, feature, preprocessing, and missing-value changes are called out because they affect score comparability. Runs renders the Stitch-style side-by-side comparison with changed settings highlighted. When a linked variant and successful baseline are both available, the Controller records its activation reason and completion, then activates the Reviewer and persists its comparison result and completion.

### Failure history and Debugger

Every failed worker run has a separate `ExperimentFailure` row that snapshots its error, failure category, proposed fix (if supported), retry plan/run links, and current outcome. The Controller records why it evaluated the failure. For the supported insufficient-usable-rows-after-`drop_rows` case, it activates the Debugger, which proposes `mean_impute` without changing the saved dataset, features, method, cluster count, seed, or metrics. The researcher can create a separate plan from that fix, edit it, and approve it; only approval queues the retry. Retry completion updates the original failure history but leaves the failed run and its execution logs immutable. Unsupported failures remain inspectable without speculative fixes. Related prior fixes are queried only within the same workspace and shown with their retry outcome.

### Verification

The backend integration suite applies migration `0008_experiment_lineage`, executes real K-means baseline `k=3` and variant `k=4` runs, compares their measured silhouette metrics, confirms Reviewer activation, reproduces the sparse-CSV `drop_rows` failure, applies the Debugger recommendation in a separately approved plan, verifies retry success, and checks that the original failure/logs remain unchanged. It also checks earlier same-workspace fixes are returned for review. The React test covers copied settings, new editable revision, approval, and the comparison surface. Live PostgreSQL/Compose behavior remains unverified where Docker is unavailable.

## Phase 08 — Search, saved graph views, and Activity

### Workspace search

The global Search dialog calls `GET /api/workspaces/{wid}/search?q=...&page=...&page_size=...`. `workspace_search` calls `workspace_access` before constructing result queries; each query then filters by the same `workspace_id`. PostgreSQL matches text with `to_tsvector('simple', concat_ws(...)) @@ plainto_tsquery('simple', ...)`; SQLite uses an `ILIKE` fallback for integration tests. Results are paginated by group and include object identifiers and open targets for graph entities, sources, `SourcePassage` excerpts (including stored page number and parent source), and `ExperimentRun` records with their question/plan links. Selecting an excerpt opens its source inspector using the searched text; selecting a run opens the run detail panel.

### Saved views and Focused Topic

Migration `0009_search_views_activity` creates `saved_graph_views` with workspace, creator, name, JSON filter snapshot, and timestamps. `GET/POST /api/workspaces/{wid}/graph-views` list/create; `PATCH/DELETE /api/workspaces/{wid}/graph-views/{view_id}` rename/delete. Read routes require membership; mutations require owner/editor. A focused topic ID is validated against a topic in the same workspace. Filter snapshots persist `node_types`, `relation_types`, and `focused_topic_id`. The Graph toolbar reopens filters from a selected view. Focused Topic uses this same filter state and graph/list surfaces, displaying the selected topic plus its direct neighbors.

### Activity and workflow state

Migration `0009_search_views_activity` also adds optional `Activity.object_type` and `object_id` links while retaining old events. Activity queries remain workspace-authorized and return up to 500 newest rows. Source creation, processing, completion, and retry events point to source records. Agent review completion points to a review, and each agent proposal and human proposal decision points to its proposal; run approval and worker queued/running/succeeded/failed/cancelled events point to the experiment run. The UI's existing five-second polling refreshes the timeline and shows a connection state. Pause/Redirect are deliberately absent until a worker workflow has a durable checkpoint and verified control/resume semantics.

### Verification

The Phase 08 API regression in `backend/tests/test_auth_workspaces.py` checks exact excerpt/page search, saved-view CRUD and restored filters, run-worker claim and Activity linking, and a nonmember denial. Frontend tests use normal Search and Graph toolbar entry points to open an excerpt and reopen filters. See `progress.md` for command results and the Windows worker / live PostgreSQL limitations.

## Phase 09 — Markdown reports and read-only snapshots

### Report generation and field selection

Migration `0010_report_snapshots` persists each generated Markdown report as a `ReportSnapshot` containing its workspace, creator, title, selected options, exact Markdown, lifecycle state, and timestamps. `ReportOptionsIn` rejects unknown fields and accepts independent choices for source links, researcher notes, accepted graph relationships, experiment configurations, measured metrics, and limitations; researcher notes default off. `POST /api/workspaces/{wid}/reports/snapshots/preview` builds the preview on the server from saved workspace records and stores it as a draft. The UI shows that exact immutable text before download or publication. `GET /api/workspaces/{wid}/reports/snapshots/{snapshot_id}/download` streams the saved Markdown for an authorized workspace member.

The serializer selects only source URL/DOI metadata (not upload paths), note content only when selected, accepted `Edge` rows (not pending proposals), saved plan/run configurations, and recorded run metrics. Each included run retains its stable run ID, plan ID, dataset version ID, and fingerprint. It does not query `SourcePassage`, source storage paths, run logs, or artifact records. Metric-unavailability reasons appear only when limitations are selected; unsupported values are never fabricated. Markdown text escapes raw HTML and structural Markdown characters, and source links are limited to HTTP(S) URLs without embedded credentials. The existing full JSON research-trail export remains a distinct, explicitly warned private download and is not part of a Markdown snapshot.

### Snapshot publication, revocation, and boundary

Only the workspace owner may list published/revoked snapshot metadata, publish a draft, or revoke a link. `POST /api/workspaces/{wid}/reports/snapshots/{snapshot_id}/publish` locks the draft, changes it to `published`, stores a unique SHA-256 digest of a 256-bit random token, and returns the raw token once. The stored Markdown/options cannot be edited after preview; later workspace changes do not mutate a published snapshot. `POST /api/workspaces/{wid}/reports/snapshots/{snapshot_id}/revoke` changes state and records a revocation timestamp; repeat revocation is idempotent.

`GET /api/shared/{token}` is the only public content route. It returns only the selected snapshot title and Markdown when the token digest matches a published snapshot, with `Cache-Control: no-store`; unknown and revoked links return 404. It has no workspace-membership/session dependency and does not issue access to private workspace APIs. The `/share/{token}` SPA route uses `credentials: omit`, loads no workspace catalog, and renders Markdown as text rather than executable HTML. Owner/editor/viewer membership remains required for workspace previews and downloads; previews are not public until an owner explicitly publishes.

### Verification

The new SQLite integration test applies migration `0010_report_snapshots`, compares report fields and the actual metric/run/dataset identifiers with saved records, checks opt-in notes and opt-out fields, and verifies that upload paths, excerpt text, logs, and artifact paths stay excluded. It checks download bytes match the preview, owner-only publish/revoke, unique hashed token storage, signed-out endpoint scope, snapshot immutability after workspace edits, and 404 after revocation. React coverage verifies selected-field preview, explicit review before publication, signed-out rendering through the public endpoint without workspace API calls, and revoked-link messaging. `npm run build`, all 17 UI tests, the focused Phase 09 backend integration test, Python compilation, and Compose configuration validation pass. Full backend discovery ran 11 tests with one error in the existing concurrent plan-approval test (`UNIQUE constraint failed: experiment_runs.plan_id`); the Phase 09 test passes independently. SQLite migration/API behavior is verified; live PostgreSQL concurrency and Compose runtime remain unverified without Docker.

## Phase 10 — Final screen map and responsive UI

The shared light-themed shell connects Sign In/Sign Up, the workspace picker, and the Graph, Sources, Runs, and Activity views. Graph supports React Flow and a semantic list alternative; entity, relation, and suggestion details stay in contextual inspectors. Runs contains typed planning, revision/approval history, persisted queue status, results, what-if lineage, and comparison. Export/Share remain dialogs with a server-rendered Markdown preview and a separate signed-out read-only snapshot route.

The cleanup removes navigation counts, the decorative Graph List count, duplicate empty-list Add actions, and the empty Research Memory summary that repeated the Runs explanation. The top-level Add shortcut appears only when Graph or Sources has content; an empty list keeps one primary next-step action. Run state labels and descriptions come from the persisted backend status, including queued/running/terminal distinctions. Demo data and provider labels stay explicit; new non-demo workspaces do not display fixture records.

`src/responsive-a11y.css` adds visible focus styling, higher-contrast secondary text, a tablet sidebar toggle/backdrop (701–950px), and phone adjustments (≤700px) for the sticky view navigation, scrollable graph toolbar, list view, inspectors, dialogs, and touch targets. Modal focus management captures the opener before setting the requested initial field, traps Tab within the dialog, closes on Escape, and restores focus after the dialog is removed. Auth errors use `aria-invalid`, `aria-describedby`, and alert roles. Dialog headings, navigation labels, current-view state, and the graph list are exposed semantically.

### Verification

The frontend suite passes 18 tests, including sign-up field errors, dialog focus trapping/restoration, empty-graph node creation, source upload entry, report dialogs, approval queue state, saved result details, and variant comparison. A focused backend regression verifies the seeded demo email passes normal validation and migrates the former address without changing its password. Browser validation visited the demo Graph, Sources, Runs, Activity, Graph List, and approval flow. At 1440px and 768px, document width equaled viewport width; the 768px navigation opened to the viewport edge and closed via its labeled control. At 390px, document width was 375px and the mobile proposal could be approved; the backend returned `queued`, and the UI accurately showed that the worker had not yet claimed it. Keyboard Tab navigation activated `:focus-visible` on a navigation button with a 2.4px indigo outline. Representative text contrast measured 4.76:1–5.90:1 on white, with active navigation at 6.96:1. The temporary browser worker was not started for this screen review, so no additional score is claimed. No page errors were observed after a clean reload. Desktop Graph and mobile Runs screenshots were captured in the submission.


## Phase 10A ? Research chat, retrieval, and private memory

`src/ResearchChat.tsx` is mounted by the authenticated workspace shell. It reuses the session-cookie/CSRF request helper and existing graph/experiment APIs. The white chat layout has a desktop history column, a small-screen collapsible drawer, a bounded message scroller/composer, safe Markdown/GFM tables and code, and native modal dialogs for previews/citations/memory. Raw HTML is not enabled; remote Markdown images are not fetched. The model has no tools. PDF text cannot directly invoke graph changes, fetch another workspace, or access server secrets.

Migration `0011_research_chat` adds three PostgreSQL-compatible tables:

- `chat_conversations`: workspace/user owner, title, archived state, scope, selected source IDs, memory opt-in, branch parent/question IDs, rolling summary and timestamps. Branch IDs are descriptive lineage so an independently created branch remains usable after deleting its original.
- `chat_messages`: stable user/assistant pair per request key, scope and source selection, inherited context source IDs, content, validated citations, provider label, generation state/error, generation token and timestamps. A unique `(conversation_id, request_key, role)` prevents duplicate turns. A partial unique index allows only one generating reply per conversation in PostgreSQL and SQLite.
- `chat_memories`: explicit user/workspace-owned text, enabled flag, creation timestamp. These are not agent `research_memory`, are never created automatically, and are not shared with other workspace members.

Chat routes are registered from `app/research_chat.py` against the existing `current` and `workspace_access` dependencies. Every mutation uses the existing CSRF check; a conversation/message requires both current membership and user ownership. Source selection and excerpt retrieval join sources to their live graph entities in the same workspace. There is no separate per-source ACL in the existing application: workspace membership is the current source permission boundary. Graph mutations use the existing editor/owner checks.

| Method | Path below `/api/workspaces/{wid}/chat` | Behavior |
|---|---|---|
| GET / POST | `/conversations` | Private history (`q`, `archived`) / new conversation |
| GET / PATCH / DELETE | `/conversations/{cid}` | Reopen, settings/rename/archive, permanent message+summary deletion |
| POST | `/conversations/{cid}/messages` | Idempotent send with content, request_key, scope, source_ids, use_memory |
| POST | `/conversations/{cid}/messages/{mid}/stop` | Compare-and-set cancellation; late generation result discarded |
| POST | `/conversations/{cid}/messages/{mid}/retry` | Regenerate the saved assistant slot without duplicating the question |
| POST | `/conversations/{cid}/branch` | Copy preceding complete authorized turns and send edited question in a new conversation |
| GET | `/excerpts/{eid}` | Resolve exact current stored passage, source title and page |
| GET / POST | `/memories` | List / explicitly save private workspace memory |
| PATCH / DELETE | `/memories/{mid}` | Edit/enable/disable / delete owned memory |

Each send commits the question and generating reply before starting a daemon generation thread with its own DB session. PostgreSQL row locking serializes sends and controls; uniqueness constraints also protect SQLite and retry races. A generation token and conditional final UPDATE prevent stopped/deleted/retried work from publishing stale results. A thread is not a durable external job: a process restart retains the question and marks abandoned generation as failed after 100 seconds on reopen/poll, allowing explicit retry. Polling is used because the existing provider workflow has no streaming transport. Stop cancels publication; an already-issued outbound provider request can continue until its 65-second timeout. No partial text is treated as a completed answer.

Context assembly includes the latest 12 complete authorized turns, an extractive rolling summary of up to 80 older messages (500 characters each plus source IDs), and the four earlier messages with the highest lexical overlap with the current question (up to 2,500 characters each). The earlier-message ranking searches all older complete turns, including ones outside the summary window. Failed/stopped generations are excluded. Retry context stops at the target reply, so later questions cannot leak backward. User/workspace memories are looked up anew, bounded to 30 enabled entries, only when the conversation opts in. General scope uses no new paper retrieval; selected scope retains source IDs for pronoun follow-ups. Memory deletion/disable affects future lookups; it does not rewrite earlier message content.

Grounded retrieval reuses `SourcePassage` IDs, page numbers, and text from the existing PDF ingestion worker. Per authorized ready source, it ranks bounded matching passages (up to 80 keyword matches plus three opening passages) using lexical overlap, including recent question terms for follow-ups. It takes up to three passages per paper with at most 30 excerpts of 2,800 characters total per excerpt; round-robin selection reserves a first passage per paper before additional passages. The payload identifies sources without selected evidence. This is bounded lexical retrieval, not semantic/vector search or visual figure interpretation; irrelevant lexical matches and large workspace coverage remain limits.

Historical turns carry both their original selection and separate inherited source provenance. Summaries and relevant-history results are rebuilt only from currently authorized live sources. Deleted-source answers are redacted on reopen, and the old excerpts cannot be opened. Deleting a conversation physically removes its messages and derived summary; no cross-conversation history retrieval exists. A branch is an independent snapshot of authorized preceding turns, clearly identified to the user. Explicit memories and confirmed graph notes are separate artifacts and survive deletion of their originating chat.

`AI_PROVIDER=mistral` uses only the server's `AI_API_KEY` and `AI_MODEL` (default `mistral-small-2603`) at the fixed HTTPS Mistral endpoint. A dedicated system instruction treats PDF text, messages, and memory as untrusted data and requests JSON Markdown with exact excerpt IDs. Credentials are never included in model context or browser data. Citation IDs in the structured list and inline UUID markers must be in the retrieved evidence set. Before persistence, each passage/source/page identity is checked against current stored evidence and membership. This validates reference identity, not the truth or entailment of every model sentence. Complete grounded responses with available evidence must cite it; missing/invalid citations fail safely and can be retried. `AI_PROVIDER=demo` produces labeled extractive evidence previews. Live provider failures are sanitized; HTTP 402, 401/403 and 429 have actionable messages. Existing graph review `AGENT_PROVIDER` configuration is independent.

Chat graph previews call existing entity/edge routes only after explicit user confirmation. Experiment previews create a question and a proposed clustering plan using `/experiments/plans/propose`. If plan proposal fails after question creation, the UI explains that the question remains and can be used from Runs. No chat path invokes the experiment decision/approval endpoint. The existing approval idempotency handler now also catches the initial run flush, fixing a concurrent approval race revealed during this phase's regression run.
# Research Team and Experiment Learning (29 November 2026)

`team_api.py` reuses the existing LangGraph runtime, `PaperAnalysis` / `PaperConnectionRun` ingestion jobs, reviewed paper graph connections, versioned `ExperimentPlan` decisions, and leased `ExperimentRun` CPU worker. Migration `0013_research_team` adds `research_workflows`, `agent_handoffs`, and JSON provenance columns on plans/failures; it does not rewrite existing workspaces or credentials.

Each LangGraph invocation advances one persisted checkpoint in a database transaction. The ingestion worker polls pending workflows, locks them with `FOR UPDATE SKIP LOCKED`, and commits the transition together with any queued jobs/output references. A unique workspace/request key makes workflow creation idempotent. A unique workflow/agent key prevents duplicate handoff rows. Activity records include workflow IDs and link into the Research Team view. Its output controls open existing Source evidence, Graph review, Plan and Run interfaces.

| Agent | Persistent inputs | Persistent outputs and boundary |
|---|---|---|
| Paper Agent | Selected workspace Source IDs and exact stored excerpt snapshots | Analysis IDs with methods, datasets, evaluation setup, literature-reported metrics, findings, limitations, missing details and validated page citations. Existing Mistral/demo provider is reused. |
| Graph Agent | Completed Paper Agent analysis IDs, structured findings, authorized graph nodes and both papers' excerpts | Reviewed `PaperConnection` suggestions; shared-method links assert methods only. Stored descriptions flag differences/missing datasets, splits, metrics and protocols. Accept alone creates an accepted graph edge; Edit and Dismiss preserve decisions. |
| Experiment Agent | Question, selected findings, exact dataset version/schema and retrieved experiment history | Registered clustering-template plan with full configuration, dataset snapshot and history provenance. No run exists until the existing backend approval route authorizes the saved revision. |
| Evaluation Agent | Frozen worker configuration, dataset, measured results/logs, earlier completed runs and failures | Persisted handoff with baseline/variant comparison, interpretation limits, exact suggested diff and next action. `POST research-team/{id}/next-step` makes one idempotent draft, never a job; existing approval is still required. |

Workflow statuses checkpoint paper jobs, graph jobs, approval and completion. No model request is held inside the workflow-row transaction: existing workers perform paper/graph inference outside that transition. Failed paper/graph jobs surface as `needs_attention`; Resume requeues failed jobs with the same authorized evidence snapshot. Interrupted jobs follow the existing stale-job policy and can be resumed. Expired experiment leases use the existing bounded worker recovery. Loss of creator write access halts advancement. Edited plan revisions retain provenance; a workflow follows only revisions carrying its own workflow ID, not unrelated plans for the same question.

## Memory retrieval and proof

`experiment_memory.py` retrieves at most 200 workspace failures by registered template ID/version, then filters by exact dataset fingerprint or identical ordered column schema and, for recovery, normalized error type. It ranks proven successful corrections ahead of unexecuted or unsuccessful suggestions, then exact dataset matches ahead of schema-only matches, with recency as the tie-breaker. Retrieval returns up to eight records with failed/retry run IDs, original settings, dataset/schema, exact diff, logs, decision reasons, all retry attempts and actual outcomes. The bounded search is deliberate; it is not a semantic/vector memory index.

The planner retrieves history **before** returning defaults, and the failure handler retrieves history **before** proposing a fix. Recommendations explain which prior run applies and cite its successful retry. Only the registered supported missing-value policy change is transferred automatically into a **draft**. Other datasets and feature lists are never copied from history. Numeric features are validated server-side against the selected dataset; text inputs are rejected before execution. Runtime recovery supports insufficient rows after dropping missing values; other failures preserve evidence and require researcher correction rather than invented fixes.

Failure memory stores normalized error text/type, immutable original configuration, template, dataset snapshot and logs. Retry plans/decisions/runs remain separate records linked by `parent_run_id`; rejected and failed attempts are retained. Proof is recomputed from actual succeeded, same-workspace retry runs whose frozen configuration equals the proposed fix and whose dataset fingerprint matches the original. It does not trust a model's confidence or a textual success label. A later rejected or unsuccessful attempt cannot erase an earlier matching success; all attempts remain visible. Recommendation snapshots on a plan preserve what the researcher saw at proposal time.

## Approval and evidence boundaries

Every team route uses existing session/CSRF/workspace membership checks; mutations require owner/editor access. Source IDs, question IDs, exact dataset versions, graph endpoints, citations, and run references are scoped on the backend. Citation snapshots are revalidated against current stored text and page metadata before analysis publication and experiment approval. This validates reference identity, not the semantic correctness of every model claim.

The registered worker executes frozen approved settings only. The existing unique run-per-plan constraint plus row locks keep repeated approval idempotent. Rejection, graph edits, draft creation and next-step suggestions enqueue no experiment. No arbitrary generated code is executed. Measured metrics are labeled separately from literature-reported paper results; pre-run proposals explicitly state that no local result exists. The clustering template has no held-out split: it computes internal metrics on usable observations, with deterministic silhouette sampling capped at 1,000 rows. Dataset, preprocessing, features and seed differences are surfaced; score differences do not explain causes without controlled evidence.

Paper/Graph agents use existing server-side `AI_PROVIDER`/Mistral settings. Demo fixture outputs are visible in Sources and handoffs. Experiment planning/recovery/evaluation use deterministic registered policies, with real scikit-learn computation in the worker. No credentials are introduced into frontend bundles. The native browser-control helpers were unavailable during acceptance; Playwright with installed headless Chrome exercised the actual app instead.

## Agent Accuracy, Collaboration and Learning contracts (migration 0014)

`agent_accuracy.py` defines Pydantic `RecordRef` and `AgentContract` envelopes plus statement categories: paper-reported, locally measured, researcher-provided, agent inference, unknown and conflicting. Existing `AnalysisResult`, `ConnectionsResult` and `ClusteringConfiguration` remain the role-specific schemas. Each task includes workspace/workflow/task/role, input/output IDs and snapshot versions, excerpts/runs/memory, validation/missing evidence/assumptions/warnings/review state, provider/model/prompt version and execution state. `AgentTask` timestamps and the existing durable handoff records connect these envelopes to Activity. Worker failure and comparison policies also create Evaluation tasks outside the team workflow.

`agent_learning.py` persists `AgentFeedback` separately from private chat memory. Records store role, authorized target, snapshot conditions/version, reviewer, decision type, old/corrected value, corrected citations, rationale and strategy. A researcher decision never becomes scientific verification. Exact source corrections can replace a field on later extraction; cross-source corrections supply reminders only. The highest-ranked recent applicable correction for a field wins, with earlier records retained. Source, excerpt, node, run and feedback availability are rechecked on retrieval/display; stale details are redacted and excluded, while audit tombstones preserve action history.

Paper retrieval now ranks bounded passages by question terms and research-section cues. Exact normalized spans and context-bound numeric checks prevent unsupported numbers from being published. Ambiguous paraphrases remain inference needing review. Metric records retain value/unit/partition, attribution cues and exact conditions; conflicting values remain visible and reviewable. This is a conservative evidence guard, not a general entailment model or a proof that a paper is correct. Scans, unreadable figures/tables, unknown attribution and missing fields remain explicit limitations. Provider prompts treat both source text and feedback as untrusted data and expose no action tools or credentials.

Graph validation normalizes explicit method usage, rejects negated mentions, checks dataset identity/version, requires both sides' citations, considers population/split/metric/protocol and weakens ambiguous precise relations. Symmetric pairs and accepted edges are deduplicated. Decision reasons affect later ranking and precise/weak relation selection, but changed evidence is assessed anew. Accepted edges retain citations and a researcher-decision signal; changed citations are redacted and marked stale. Stable proposal ordering prevents an Edit/Accept action from moving the next card under the researcher.

Dataset versions gain immutable-at-ingestion diagnostics: missing numeric cells, complete numeric rows and per-column missing-row masks. Preflight computes usable rows for the selected features and surfaces known failure risks on the saved revision. The registered worker remains authoritative for actual clustering labels, metric prerequisites, measured values, artifacts and dependency versions. Experiment history retrieval filters template/version, fingerprint or schema, features, method, preprocessing and metrics; recovery also matches normalized error type. A multi-setting successful retry is not isolated causal evidence, and it is not automatically reduced to a single presumed cure.

`evaluation_learning.py` retrieves compatible reviewed evaluations and measured follow-ups linked through `evaluation_run_id`/`parent_run_id`. Compatibility checks template, fingerprint, features, preprocessing, metric and protocol before prioritizing outcomes. Lower-scoring/failed follow-up counts are avoided; successful outcomes can prioritize a nearby count, and discouraged options can lead to a single-seed repeat. Rankings never establish significance, causation or wider generalization. Differences are computed in code; incompatible dataset, split/protocol, metric definition/unit or sampling conditions withhold a ranking.

The existing LangGraph/checkpoint worker now pauses for graph review by default. An explicit opt-out permits independent stage use without accepting graph links. Sources exposes individual extraction/connection stages; Runs retains individual plan/preflight/approval; standalone evaluation is available through the learning API. Adapted evaluation drafts have a row-locked task-to-plan reference, so repeat drafting returns the same plan. All execution still crosses the existing backend decision endpoint and unique run-per-plan constraint. Corrected paper findings mark dependent draft plans stale and block approval until reanalysis/new proposal. Rejected, failed and inconclusive attempts remain separate records.

| Method | Workspace-scoped path | Boundary |
|---|---|---|
| POST | `/agent-learning/feedback` | Writer only; validates target, exact corrected evidence and role/type compatibility |
| GET | `/agent-learning/feedback`, `/feedback/{id}` | Authorized history/original; stale/inaccessible details redacted |
| GET | `/agent-learning/tasks` | Typed task provenance; references rechecked at display |
| POST | `/agent-learning/preflight` | Registered clustering configuration against authorized dataset version; no job |
| POST | `/agent-learning/evaluate/{run_id}` | Writer only; persisted interpretation from saved measured records; no job |
| POST | `/agent-learning/evaluations/{task_id}/propose` | Writer only; input-version recheck, one idempotent editable draft, no job |

Paths are beneath `/api/workspaces/{wid}` and use existing session, CSRF and membership checks. Feedback retrieval is bounded to 150 candidate records, eight returned records and 16,000 serialized context characters; experiment history uses its existing bounded candidate window. Private Research Chat conversation/user memories are not queried by these workspace feedback policies. The four-agent team shares existing server-only Mistral settings; deterministic planning, validation/evaluation and CPU computation do not require separate credentials.

Evaluation design is in `backend/evaluation/inputs.json` and separately stored `expected.json`. The harness captures role-by-role pre-upgrade and updated deterministic behavior; API/database tests cover memory toggles, incorrect/unrelated feedback, stale/deleted references, evidence support, approval and measured follow-up outcomes. A live-provider transport check is distinct from these fixture-backed tests. HTTP 402 blocked live role-accuracy measurement; no measured percentage is generalized beyond the synthetic rubric.

Startup adds explicit `--demo --demo-db` native loopback PostgreSQL provisioning, leaving configured databases/credentials unchanged. Separate checked web/API ports allow an isolated Vite process alongside an existing server. App authentication remains enabled. This disposable trust-authenticated demo cluster is not the production deployment path; production Compose verification is still open.


The isolated demo launcher sets a separate `episteme_synthetic_demo_session` cookie, so signing into the synthetic demo preserves an existing original-app session on loopback. The normal session-cookie default is unchanged. This isolation was verified in the browser acceptance run.
