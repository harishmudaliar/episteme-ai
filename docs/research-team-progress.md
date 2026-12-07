# AI Research Agent Team and Experiment Learning progress

Date: 29 November 2026 (Asia/Calcutta).

Implemented migration 0013, four persistent agent handoffs, LangGraph checkpoint advancement in the ingestion worker, Sources/Graph/Runs/Activity integration, paper evaluation setup and metric-origin labels, backend citation revalidation at approval, workspace-scoped ranked fix retrieval, preserved failure/retry evidence, and idempotent reviewable Evaluation Agent next-step drafts. Existing Mistral configuration, registered CPU template, permissions and database contents were reused.

## Actual acceptance results

| Check | Observed result |
|---|---|
| Frontend | Production build passed; 29/29 existing React tests passed. Fixed two unsupported Testing Library `exact` options that blocked TypeScript compilation. |
| Backend | Full suite passed 25/25. The two new team tests also passed after adding concrete evaluation suggestions; they cover all agents, exact pages, stale citations, graph decisions, approved CPU execution, repeated approval, rejection, supported recovery, learned memory and account isolation. |
| PostgreSQL | Native isolated PostgreSQL 18.4 cluster on loopback port 55433; migrations 0001–0013 passed. Existing configured database/credentials were untouched. |
| UI/API/database/workers | Headless installed Chrome drove the actual Vite/FastAPI app against PostgreSQL and separate ingestion/experiment workers. All nine browser acceptance checks passed. No mocked HTTP responses. |
| Paper evidence | Three synthetic two-page PDF fixtures uploaded through Sources UI. Stored page 1 methods and page 2 evaluation/metrics inspected. Demo labels visible; no published-paper validity claim. |
| Graph control | Opened citations from both papers in UI; accepted one shared-method edge and dismissed another. No performance claim inferred. |
| Approval | UI approved frozen CPU plan; repeated API approval returned the same run and one persisted run existed. Rejected later plan created no run. |
| Failure and retry | Sparse 10-row CSV with two complete rows failed under drop_rows / k=3. UI displayed exact drop_rows→mean_impute diff; approved retry succeeded; original error/logs and retry outcome persisted. |
| Learning | A later matching proposal displayed the proven correction and cited the successful retry. Failed/rejected/unexecuted attempts retain their actual outcomes. |
| Repeated failure on final worker | After restarting the dedicated CPU worker, a later matching failure persisted normalized error text and the exact fix diff, ranked the earlier proven correction first, and cited its successful retry in the recommendation. [Evidence](research-team-evidence/repeat-failure.json). |
| Comparisons | Completed variant comparison explicitly flagged different dataset fingerprints and seeds. No held-out split exists in the registered clustering template; paper results are labeled separately. |
| Persistence | Browser reload retained handoffs. API and ingestion worker were actually stopped/restarted; an earlier workflow waiting for approval resumed to four handoffs and a saved measured result. Its next-step endpoint returned one draft on repeated requests; rejection queued no run. |
| Isolation | A second authenticated account received denial for workflows, runs and experiment-memory routes. |
| Layout | Desktop 1440×1000 and mobile 390×844 captured; no JavaScript page errors, horizontal page overflow or navigation/content overlap. Screenshot review caught and corrected the pre-existing vertically stacked mobile navigation. |

Final browser workspace: `7ca4b709-8b77-47df-a5ce-92c782ac22ee`; workflow: `57194ca5-4d9b-428c-8a85-1f50a6c165b3`. Full configurations, run IDs, fingerprints, measured metrics and comparison conditions are in [report.json](research-team-evidence/report.json). Restart verification is in [restart.json](research-team-evidence/restart.json). Screenshots: [baseline](research-team-evidence/baseline.png), [learned memory](research-team-evidence/learned-memory.png), [handoffs](research-team-evidence/handoffs.png), [mobile](research-team-evidence/mobile.png).

Locally measured synthetic 120-row baseline: silhouette 0.8161921284; Calinski–Harabasz 1062.9276852365; Davies–Bouldin 0.2497396696. Sparse 10-row CSV retry: silhouette 0.4958453488; Calinski–Harabasz 10.25; Davies–Bouldin 0.2488621096. Both use K-means v1, standard scaling, mean imputation, k=3, seed=17, all usable rows and no test split. Different datasets make these descriptive scores, not a claim of improvement. Installed acceptance runtime used Python 3.14, NumPy 2.4.3 and scikit-learn 1.8.0; the repository's pinned container dependencies were not silently changed.

## Remaining boundaries

Live Mistral output quality and production Docker/Compose deployment remain unverified. The original configured PostgreSQL account failed authentication and Docker's daemon was unavailable, so acceptance used the separate native PostgreSQL cluster. Native browser helpers were unavailable; actual UI checks used Playwright. Fixtures establish persistence/control behavior and measured CPU computation, not model reasoning quality. This work does not complete unrelated slide-deck/submission release gates.

Reproduce with the README demo steps and `scripts/research-team.e2e.mjs`; the demo script creates disposable local accounts/workspaces. Runtime fixtures, database cluster, generated artifacts and package caches are ignored. Checked-in evidence contains only synthetic demo data, not session tokens or account credentials.

Final verification also fixed a pre-existing asynchronous React test race by waiting for the revision approval button to become enabled before clicking. The final frontend suite passed 29/29; full backend discovery passed 25/25 and the two team tests passed again after the last evidence-display changes. The production build passed with the existing large-bundle advisory. `scripts/verify-team-repeat-failure.py` reproduces the final-worker history check using only the browser test's disposable account.

## Electron/web release follow-up - 29 November 2026

The new Electron NSIS x64 package installed and launched on Windows 11. A disposable account created a workspace and saved a research question through the packaged renderer and API. The four-agent paper-to-export workflow was not run in the Electron client; Docker runtime and worker-backed release acceptance remain open. See root `progress.md` for separate Web and Electron acceptance results.
# Follow-on accuracy and learning upgrade — 29 November 2026

Migration 0014 extends the team with role-specific feedback, typed provenance, conservative claim support and numeric context, graph review gating, selected-column diagnostics, compatible outcome adaptation and stale-reference handling. The fixed synthetic rubric improved 5/12→12/12 expected-behavior checks; 31 backend tests, 29 React tests and 12 actual UI/API/native PostgreSQL/worker checks passed. Full demo-stack restart and expanded mobile contracts were verified. Live Mistral still returned HTTP 402. [Detailed current progress and limitations](agent-accuracy-progress.md).



## Repair follow-up: 7 December 2026

The real Compose PostgreSQL/API/workers and production Nginx browser now pass disposable-account PDF extraction, persisted graph/citations, demo chat with follow-up/reopen, measured CPU experiments, failure/retry, export and account isolation. Migration head is 0014_agent_learning. The paper worker now receives the server AI settings; backend/.env is the default server secret source. Latest Mistral authentication/model-list checks pass, but completions return HTTP 402 (credits/billing); public Vercel auth returns database-unavailable 503 and its root serves FastAPI 404. These do not pass live/hosted acceptance. See [current client matrix, commands, evidence and exact blockers](repair-progress-2026-12-07.md). Earlier phase observations retain their historical scopes.
