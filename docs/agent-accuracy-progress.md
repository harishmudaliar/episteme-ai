# Agent Accuracy, Collaboration and Learning

Date: 29 November 2026 (Asia/Calcutta). This is retrieval and adaptation from persisted evidence, researcher feedback and measured outcomes. Mistral weights are unchanged.

## Measured before/after behavior

The same synthetic inputs and separately stored expected-answer rubric were run before application changes and afterward. No expected answers were supplied to provider prompts or workspace memory. Counts are **specific deterministic behavior checks**, not a live-model accuracy percentage or scientific validity estimate. Missing pre-upgrade output fields/checks count as failed rubric cases. The unsupported-number baseline reflects the original identity-only citation validator, not an observed live hallucination rate.

| Role | Baseline | Updated | Fixed cases |
|---|---:|---:|---|
| Paper | 1 / 4 | 4 / 4 | Supported number retained; unsupported number rejected; test value/unit/partition separated; missing baseline explicitly unknown |
| Graph | 1 / 3 | 3 / 3 | K-means/kmeans identity; exact dataset identifier/version; weaker link for different versions |
| Experiment | 1 / 2 | 2 / 2 | Sparse-data preflight; rejection of text-only feature schema |
| Evaluation | 2 / 3 | 3 / 3 | Deterministic metric delta; withheld incompatible ranking; explicit unavailable metric |
| Total | 5 / 12 | 12 / 12 | Same input JSON and expected JSON |

Artifacts: [baseline](agent-accuracy-evidence/baseline.json), [updated](agent-accuracy-evidence/updated.json). Inputs and expected answers are in `backend/evaluation/inputs.json` and `expected.json`. Expected answers were checked against the synthetic source text and calculations; there was no independent expert adjudication. These cases do not measure broad scientific reasoning, OCR or live Mistral quality.

## Implemented behavior

Paper extraction now separates objective, method, dataset, population, sample size, preprocessing, split, baselines, metric definitions, evaluation setup, findings and limitations. Numeric metric records retain the exact condition sentence, value, unit and partition. Explicit prior-work/author cues determine attribution; unclear attribution stays unspecified. Conflicting reported values under matching extracted conditions are retained and flagged for review. Exact quoted spans are classified as paper-reported; unsupported numbers fail publication; ambiguous paraphrases remain agent inference requiring review. This conservative checker does not claim general semantic entailment.

Passage retrieval favors question terms and methods/results/evaluation/limitations cues under a fixed context budget. Reviewed paper corrections store source snapshots, old/new values, corrected citations and rationale. Compatible layout corrections become reminders to check the current paper, and a test/validation correction can prioritize its current held-out test sentence. Values never transfer between papers. The newest applicable correction for each field wins; older contradictory corrections remain auditable. Metadata-only sources require readable text; abstracts and selected excerpts retain their scope. Figure/table/OCR limitations remain visible.

Graph candidates use normalized explicit method usage and explicit dataset/version identity. Negated method mentions do not establish method use. Both endpoints need current citations. Strong performance relations require explicit comparable population, protocol, dataset/version, metric and finding direction; ambiguous cases weaken to RELATED_TO. Symmetric duplicates and already accepted links are filtered. Accept, Edit and Dismiss record researcher decisions, old/new relation/explanation and reasons; they do not establish scientific truth. Prior decisions affect ranking and selection, while changed evidence is reassessed. Proposal order is stable across decisions.

Experiment plans include versioned missing-value diagnostics and selected-column preflight. The backend warns when drop_rows leaves too few rows, validates numeric columns, retrieves fixes by compatible template/version, dataset/schema, feature selection, method, preprocessing and metrics, and preserves all approval/retry outcomes. Only a one-setting supported correction is automatically transferred into a draft; multiple changes retain attribution uncertainty. The CPU worker remains the source of measured values and prerequisites are checked against actual labels.

Evaluation computes deltas in code, withholds ranking for incompatible conditions/units/definitions/samples, retains unavailable metrics, and separates local from literature results. Reviewed misleading/unhelpful recommendations and compatible measured follow-up outcomes affect later suggestions. A lower-scoring or failed count is not immediately recommended again; if nearby counts are discouraged, the next draft proposes a controlled seed repeat. This is an untested recommendation, not evidence of causation or significance. Adapted proposals are editable, idempotent per evaluation task, and require the existing approval route before execution.

Migration `0014_agent_learning` adds task provenance, shared feedback and dataset diagnostics, plus USES_SAME_DATASET. Typed contracts retain task/workflow/workspace/role, IDs and snapshot versions, citations/runs/memory, validation, uncertainty, provider/model/prompt version, status and timestamps. Standalone extraction, graph review, experiment execution/failure and evaluation also record tasks. Activity links to the workflow or the relevant source/run/plan. Invalidated evidence redacts citation displays, stale plans cannot be approved, and obsolete feedback remains as a redacted audit entry excluded from retrieval. Private Research Chat memory stays separate.

## Actual verification

| Check | Observed result |
|---|---|
| Backend | Full discovery passed **31/31**. The six new accuracy/learning tests also passed after relevant changes. They exercise supported/unsupported claims, partition/units, conflict/attribution, memory on/off, newest correction precedence, cross-paper isolation, stale references/edges/tasks, graph review gating, correction/rejection memory, measured follow-up adaptation, idempotent draft creation and selected-column missing masks. |
| Frontend | Production build and **29/29** React tests passed. Existing light Stitch UI, authentication and workspace roles remain. Large-bundle advisory remains. |
| Real app | **12/12** browser acceptance checks passed using installed headless Chrome, React/Vite, FastAPI, isolated native PostgreSQL 18.4 and separate ingestion/experiment workers. No mocked application HTTP responses. |
| Paper UI | Uploaded three readable synthetic papers, opened stored excerpts, saved a correction, reanalyzed with it, and disabled memory to restore the unadapted result. |
| Graph UI | Opened both-paper evidence, edited an explanation, accepted one method-only edge and dismissed two suggestions. The experiment draft waited until all pending graph suggestions were reviewed. |
| Experiments | Approved and executed a real baseline; repeated approval returned one run. A sparse 10-row CSV failed after dropping to two usable rows for k=3; approved mean-imputation retry succeeded and stayed linked. Later compatible draft cited that success before execution. |
| Evaluation UI | Researcher feedback changed a proposed k=4 follow-up to k=2. The adapted proposal opened prefilled/editable, repeated drafting returned one plan, and rejection queued no run. Incompatible comparison flagged dataset and seed differences. |
| Isolation | The demo uses a separate session cookie and preserves an existing original-app cookie. Another authenticated account was denied workflows, experiment memory, feedback, tasks, sources, runs and private plot artifacts. |
| Restart | API, both workers, web and isolated PostgreSQL were restarted. Authenticated state matched exactly: **13 feedback, 20 tasks, 8 plans, 4 runs, 2 graph edges, 4 sources, 6 cited passages**. Plot bytes and the original `backend/.env` file were unchanged. |
| Layout | Desktop 1440×1000, mobile 390×844 and expanded task contracts checked. No page JavaScript errors, horizontal page overflow or navigation overlap. |

Browser workspace `48112861-79bf-4469-acda-0bf93bf472cd`, workflow `373e044d-20d9-4d1b-8838-055aa98076b7`. [Complete browser report](agent-accuracy-evidence/report.json), [restart proof](agent-accuracy-evidence/restart.json), [layout proof](agent-accuracy-evidence/layout.json). Screenshots: [paper correction](agent-accuracy-evidence/paper-correction.png), [evaluation feedback](agent-accuracy-evidence/evaluation-feedback.png), [learned fix](agent-accuracy-evidence/learned-memory.png), [task contract](agent-accuracy-evidence/task-contracts.png), [mobile contract](agent-accuracy-evidence/mobile-contracts.png).

The measured 120-row synthetic baseline silhouette was **0.8161921284**; the 10-row imputed CSV retry was **0.4958453488**. Both use K-means v1, k=3, seed=17, standard scaling, mean imputation and all usable rows with **no held-out split**. Different datasets make this descriptive evidence, not an improvement comparison. Dependency versions are frozen in the worker results; the installed acceptance runtime differs from the pinned container requirements, so this is not container-release verification.

## Commands and remaining limits

Baseline, before application changes:

```powershell
python scripts/evaluate-agent-accuracy.py --output docs/agent-accuracy-evidence/baseline.json
```

Updated checks:

```powershell
python scripts/evaluate-agent-accuracy.py --output docs/agent-accuracy-evidence/updated.json
Push-Location backend
python -m unittest discover -s tests
Pop-Location
npm run build
npm test
python scripts/create-accuracy-fixtures.py
python backend/dev.py --demo --demo-db --db-port 55434 --api-port 8002 --web-port 5174
```

In another terminal, set `EPISTEME_UI_URL=http://127.0.0.1:5174`, `EPISTEME_AGENT_ACCURACY=1`, `EPISTEME_DEMO_COOKIE=1`, `EPISTEME_FIXTURE_DIR=backend/data/accuracy-demo-fixtures`, and `EPISTEME_EVIDENCE_DIR=backend/data/accuracy-demo-evidence`, then run `node scripts/research-team.e2e.mjs`. It creates disposable local accounts/workspaces. `verify-accuracy-restart.py --capture` followed by an actual demo restart and `verify-accuracy-restart.py` compares state; set its process DATABASE_URL to the isolated demo URL and leave the original environment file untouched. `verify-accuracy-layout.mjs` inspects expanded contracts using that disposable profile.

The existing configured PostgreSQL account still fails authentication. An explicit `--demo-db --demo` path now starts an isolated native PostgreSQL cluster on loopback without resetting credentials or modifying the configured database. It also permits a second Vite process on separately checked ports; the original app is not stopped. This disposable trust-authenticated loopback cluster is only for synthetic demonstration.

The server's configured Mistral credential was reused for a minimal synthetic check and returned **HTTP 402**. [Sanitized provider result](agent-accuracy-evidence/provider.json). No live-agent accuracy, production Docker deployment, OCR/table reconstruction, general semantic entailment or broad benchmark percentage is claimed. No credentials/session tokens are stored in the checked-in evidence. Runtime database, temporary profile, logs and artifacts are ignored.

The Windows Electron release follow-up built and installed the x64 package and verified disposable signup/sign-in, workspace creation and question persistence. The role-to-role paper, graph, experiment, evaluation, and learned recovery workflow was not repeated in the packaged app; see the release acceptance matrix in root `progress.md`.


## Repair follow-up: 7 December 2026

The real Compose PostgreSQL/API/workers and production Nginx browser now pass disposable-account PDF extraction, persisted graph/citations, demo chat with follow-up/reopen, measured CPU experiments, failure/retry, export and account isolation. Migration head is 0014_agent_learning. The paper worker now receives the server AI settings; backend/.env is the default server secret source. Latest Mistral authentication/model-list checks pass, but completions return HTTP 402 (credits/billing); public Vercel auth returns database-unavailable 503 and its root serves FastAPI 404. These do not pass live/hosted acceptance. See [current client matrix, commands, evidence and exact blockers](repair-progress-2026-12-07.md). Earlier phase observations retain their historical scopes.
