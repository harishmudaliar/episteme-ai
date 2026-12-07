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
