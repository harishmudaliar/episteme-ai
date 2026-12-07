# Phase 10A — Research Chat and Conversation Memory

Implementation and verification on 27 November 2026. Feature code is implemented; full release acceptance remains blocked by the external/runtime checks listed below.

## Delivered

- Research Chat navigation and source/graph inspector paper entry points; explicit general, selected-source and workspace scopes; paper attachment/ingestion status above the composer.
- Private persisted conversations, full-text history search, rename, archive/restore, confirmation before permanent deletion, reopen/continue, regenerate/retry, edited-question branches and lineage.
- Safe Markdown with GFM tables/code, copy, timestamps, clickable numbered citations and exact current stored excerpt dialogs. Remote Markdown images are not loaded.
- Recent turns, bounded extractive rolling summaries, lexical retrieval of older turns, preserved source IDs/provenance and current source authorization checks.
- Explicit private workspace memories with preview, manager/edit/disable/delete and new-chat memory opt-out; kept separate from agent Research Memory.
- Server-only Mistral adapter using AI_PROVIDER/AI_MODEL/AI_API_KEY, labeled demo fixtures, persisted generation/error states, stop/retry and idempotent sends.
- Graph note/excerpt and relationship previews with confirmation; experiment draft creates a question and proposed clustering plan through the existing approval flow. Chat never approves a plan.
- Migration 0011, Compose API settings, documented native local environment loading, architecture/data/API documentation, and Phase 11 + 12 release matrix coverage.

## Observed checks

| Check | Result | Scope |
|---|---|---|
| `npm run build` | Passed; 687.64 kB JS / 208.79 kB gzip; existing >500 kB advisory remains | TypeScript + production Vite build |
| `npm test -- --reporter=dot` | 24/24 frontend tests passed (18 existing + 6 chat) in 16.05 s | Auth/workspace regressions; citation/excerpt, graph confirmation, deletion cancel, idempotent retry, source/memory selection, experiment approval boundary, mobile drawer focus |
| `python -m unittest discover -s tests -v` from backend | 18/18 passed in 54.680 s | SQLite migrations through 0011; 12 existing + 6 chat integration flows |
| PostgreSQL 0011 offline SQL | Passed; tables and active-generation unique index compile | PostgreSQL dialect only; live database still blocked |
| Python compile | Passed for app/migrations/tests | No traversal of unrelated inaccessible worker scratch directories |
| `docker compose config --quiet` | Passed | Configuration parsing, not image/runtime acceptance |
| Browser entry point | Chrome opened `http://127.0.0.1:5173`, sign-in screen observed | Authenticated compositor/layout still unverified |
| Running HTTP API + separate ingestion worker | Two synthetic PDF uploads became ready; comparison cited each paper and exact stored title/text/page; follow-up and duplicate send passed | Persisted isolated SQLite runtime, explicitly labeled demo provider |
| Restart persistence | Actual API process restarted twice; new sign-in reopened the four-message PDF conversation and continued it to six messages | Isolated SQLite runtime; same durable file across processes |
| Memory runtime | Explicit memory appeared in a new demo chat; omitted with memory disabled | Normal HTTP routes |
| Graph/experiment runtime | Graph note persisted; clustering plan remained proposed with no run | Existing authenticated HTTP entity/planner routes; UI confirmation independently covered by frontend tests |
| Secret check | Configured server API key absent from built bundles, README and architecture | Compared contents without printing the secret |
| Live Mistral | Reachable outside the restricted sandbox, HTTP 402 | Successful live model answer blocked by provider credits/billing |
| PostgreSQL | Port reachable, configured backend/.env credentials rejected by server | Authentication blocker; no PostgreSQL migration/runtime success claimed |

Final targeted chat regression rerun: **6/6 passed in 7.922 seconds**, including deletion during generation after the full-suite run.

Backend tests also cover two users in the same workspace (private conversation/memory denial), cross-workspace source selection/excerpts, expired generation recovery, late-result rejection after stop, invalid provider citations, provider failure, long-thread older-context retrieval, source deletion redaction and exclusion from future context, branch preservation, archive/search, and conversation/message deletion.

The regression suite exposed an existing concurrent experiment approval race: the first run flush occurred outside its IntegrityError handler. It now occurs inside the existing handler; concurrent approval tests pass.

## Outstanding release gates

1. Configure a working PostgreSQL DATABASE_URL in backend/.env (or correct its PostgreSQL settings), then run migration 0011 and repeat the runtime flow on PostgreSQL. Do not send credentials in chat. The running legacy API on port 8000 was left untouched; the isolated verification API uses 8001.
2. Resolve Mistral HTTP 402, then verify real summaries, follow-up quality, two-paper claims, missing-evidence refusals, prompt-injection resistance, and long-thread semantic recall. Demo fixtures and transport mocks do not establish model reasoning quality.
3. Sign into the local test app, then visually inspect the authenticated chat at desktop and mobile widths, including composer, citation dialogs, history drawer, clipping and keyboard navigation. The browser-access host was unavailable; native Chrome reached the sign-in screen. The computer-use skill forbids operating authentication dialogs, so manual sign-in was requested. No authenticated screenshot/layout result is claimed.
4. The Electron x64 installer is now built and installed. Packaged signup/sign-in and shared API/workspace/question access passed, but saved-chat relaunch, citations, uploads, exports, and full worker-backed chat acceptance remain unverified. See the Electron Desktop and Web Release matrix in root `progress.md`.
5. Run the production Compose/Nginx route with PostgreSQL and the persistent ingestion worker before marking Phase 11 + 12 released. Compose parsing alone is insufficient.

## Implementation limits

Replies use polling instead of token streaming, consistent with the existing provider stack. Stop prevents publication but cannot cancel an already-issued provider HTTP request. A server restart leaves an in-flight reply retryable after a 100-second stale threshold; daemon threads are not a durable job executor. Retrieval is lexical and bounded to 30 excerpts; summaries are extractive. Citation validation proves stored reference identity, not claim entailment. Visual figures/tables and unreadable scans are unavailable unless their text was extracted. Confirmed experiment plans use the existing clustering template rather than arbitrary model-generated executable code.
# Follow-on integration — 29 November 2026

Research Team / Experiment Learning now shares the existing source evidence, Mistral adapter, workspace authorization, experiment approval and worker infrastructure. Migration 0013 is additive. Actual UI/API/PostgreSQL/worker verification passed in an isolated native PostgreSQL demo, including learned failure recovery and restart checkpoints. See [research-team progress](research-team-progress.md) for measured results and screenshots. This later verification does not assert that the earlier live-Mistral or production-Compose gates were resolved.



## Repair follow-up: 7 December 2026

The real Compose PostgreSQL/API/workers and production Nginx browser now pass disposable-account PDF extraction, persisted graph/citations, demo chat with follow-up/reopen, measured CPU experiments, failure/retry, export and account isolation. Migration head is 0014_agent_learning. The paper worker now receives the server AI settings; backend/.env is the default server secret source. Latest Mistral authentication/model-list checks pass, but completions return HTTP 402 (credits/billing); public Vercel auth returns database-unavailable 503 and its root serves FastAPI 404. These do not pass live/hosted acceptance. See [current client matrix, commands, evidence and exact blockers](repair-progress-2026-12-07.md). Earlier phase observations retain their historical scopes.
