# Website push and deployment follow-up: 7 December 2026

The preserved local stack is healthy, migration head is `0014_agent_learning`, the production Vite build passes and `dist/index.html` exists. The complete backend suite passes 35 tests. The frontend suite passes 29 tests after correcting an asynchronous test to wait until Generate proposal is enabled; its previously intermittent click did not submit while data was loading. The affected App tests also pass separately (18).

The reviewed repair source was pushed without a force push to existing GitHub `main` at `d4b73cd2fd6885fc6d8f31d4e6c8589413166981`, on top of `c707b37`. Git Credential Manager supports the push even though GitHub CLI is signed out. A staged-file scan against configured server secrets passed; no tracked file exceeds 5 MB. `.gitignore` now excludes installers, Vercel local state and env variants. Private runtime data and a desktop capture potentially showing private upload titles were excluded.

A signed-in native Chrome session gives Vercel dashboard access. The team is `harishmudaliars-projects`. Existing projects:

- `episteme-ai` owns `https://episteme-ai-virid.vercel.app` and its previous production deployment was built from `backend` at an older repository commit (`b555916...`). Its root returns FastAPI 404; API health returns 200.
- `episteme-ai-o85y` owns `https://episteme-ai-o85y.vercel.app` and was built from `backend` at `c707b37`. Its root returns FastAPI 404; API health returns 200.

The deployment repair reuses `episteme-ai` for React and preserves `episteme-ai-o85y` for FastAPI. Root `vercel.json` and the explicit `vercel.web.json` both build `npm run build:web`, output `dist`, and route `/api/:path*` to `https://episteme-ai-o85y.vercel.app/api/:path*` before the React fallback. The backend project retains root `backend` so the root frontend config does not replace it.

The fresh local live-provider browser run passed UI signup/signin/workspace refresh, a real PDF upload and worker extraction, saved source, sanitized live-provider failure display, Markdown export, second-account isolation and signout. Current source/experiment demo acceptance is separately recorded in `repair-progress-2026-12-07.md`. Latest live completions remain provider HTTP 402; demo results are not live outputs.

Production project settings, deployment commit and public-browser outcomes are recorded below as they are observed.


Vercel build settings were saved in the existing episteme-ai project: root empty (repository root), framework Vite, build npm run build:web, output dist, install npm ci. Git settings explicitly display Error: Project Link not found for harishmudaliar/episteme-ai and provide a Reconnect button. Automatic approval review rejected clicking Reconnect because it initiates an authorization flow without approved permission scope. No alternate authorization or deployment bypass was attempted. Reconnection needs user approval and completion of any GitHub authentication/permission prompt. The intended scope is this existing repository only.


## Public-browser verification and current handoff

The frontend configuration was pushed to GitHub main at `7a2e1e5fafbe7c7953e1edc11d606dfc092b8f70`. A fresh Chrome session then observed root HTTP 404 with no React UI, nested `/workspace/public-verification` HTTP 404, and the preserved API's disposable signup/signin HTTP 503 (database unavailable). No successful production deployment of this commit has been observed. Do not describe the frontend as live. Existing production deployments still reference their earlier imports until reconnection/deployment succeeds.

| Check | Current local production web | Current hosted web |
|---|---|---|
| React rendering / nested refresh | PASS | FAIL: 404 |
| Signup / signin / session refresh | PASS | FAIL: API 503 |
| PDF upload / worker extraction / saved passage | PASS | BLOCKED by unavailable hosted auth/database |
| Approved measured CPU experiment / result refresh | PASS: silhouette 0.8161921284, 120 synthetic rows | BLOCKED |
| Live Mistral answer | BLOCKED: provider HTTP 402 | BLOCKED; hosted key/output not verified |

Fresh local test records and the public Chrome probe are in `docs/deployment-evidence-2026-12-07`. No test credentials or upload files are published. Final production build passes and dist/index.html exists. Full backend tests: 35/35; frontend: 29/29; affected App tests after the fixture-token changes: 18/18. The source and docs were pushed normally, preserving existing remote commits. Generated installers remain ignored.

### Exact remaining actions

1. In [the existing frontend Git settings](https://vercel.com/harishmudaliars-projects/episteme-ai/settings/git), approve and complete **Reconnect** to **harishmudaliar/episteme-ai only**, including any GitHub confirmation yourself. The visible fault is **Project Link not found**. An asynchronous approval request is pending; automatic approval review blocked the agent from starting this authorization flow. Do not grant broader repository access merely to deploy this project.
2. Once connected, confirm production branch **main**, then deploy the latest GitHub main commit. The project already has repository root, Vite, npm ci, npm run build:web and dist saved. Root vercel.json proxies API traffic to episteme-ai-o85y first and supplies the React fallback. Verify the deployment's Source SHA matches GitHub main after any final documentation push.
3. In the preserved API project **episteme-ai-o85y > Settings > Environment Variables**, provide a reachable production **DATABASE_URL**, server-side **AI_API_KEY**, **AI_PROVIDER=mistral**, **AI_MODEL=mistral-small-2603**, **COOKIE_SECURE=true**, and **CORS_ORIGINS=https://episteme-ai-virid.vercel.app** where required. Do not use local-only database addresses or expose secrets through VITE_ variables. Apply Alembic migrations on the hosted database.
4. Connect the existing paper **worker**, **experiment-worker**, and durable source/experiment storage to that same hosted database/API. No working hosted worker/storage deployment has been verified. Preserve the existing API domain and data while repairing these services.
5. Resolve Mistral Studio credits/billing (completion HTTP 402), then retry one real source-grounded UI action. Repeat the public signup-to-PDF-to-measured-experiment workflow before calling the full website working.
