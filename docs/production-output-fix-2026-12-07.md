# Production output-directory repair: 7 December 2026

Target frontend project: `harishmudaliars-projects/episteme-ai-o85y`; branch `main`.

## Exact cause

The failed `1d86fb0` deployment (`Dv5e7kUbo7YUXFKjBXmt6sebf3a2`) ran `npm ci` and `npm run build:web`. Its build log explicitly records `tsc -b && vite build --config vite.config.ts`, followed by `dist/index.html`, `dist/assets/index-CE35eesh.css` and `dist/assets/index-D3bmWghi.js`. The build succeeded; Vercel then rejected the deployment because it could not find its configured output directory.

The target project's saved dashboard settings were still **Root Directory = backend, Framework = FastAPI**. npm discovered the parent frontend package and wrote the repository-root `dist`, while Vercel's configured root made it check `backend/dist`. Changing the output to `dist/web` would be incorrect. The correct output is **dist relative to the repository root**.

## Repairs

- Saved target frontend settings: repository root (empty Root Directory field), Vite, install `npm ci`, build `npm run build:web`, output `dist`.
- Made Vite's `build.outDir = dist` and `emptyOutDir = true` explicit.
- Kept API-first rewrites and the SPA fallback; changed the API origin to the existing `https://episteme-ai-virid.vercel.app` service to prevent the target frontend proxying API traffic to itself.
- Preserved the existing `episteme-ai` API project with root `backend`, framework FastAPI, Python dependency installation, and no static output/build override. Added `backend/vercel.json` so the API cannot inherit the frontend's dist requirement. No database volume, app account, upload or provider key was changed.

The API framework configuration follows [Vercel FastAPI guidance](https://vercel.com/docs/frameworks/backend/fastapi) and [project configuration types](https://vercel.com/docs/project-configuration/vercel-json).

## Local verification

Installed from the committed lockfile using `npm ci` (`ELECTRON_SKIP_BINARY_DOWNLOAD=1` skips the unrelated desktop runtime download). The first install encountered files held by the project's development Electron instance; that instance and the project's Vite process were stopped, and the installation succeeded. The production build was rerun after the fix and produces `dist/index.html` plus CSS/JS assets. Exact Windows path: `C:/HARISH/EPISTEME AI (2)/EPISTEME AI/dist/index.html`. Frontend tests: 29/29 PASS. The build emits the existing chunk-size advisory.

Production deployment status, Source SHA and browser/backend acceptance results are appended after verification.
