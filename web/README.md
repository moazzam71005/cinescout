# CineScout web

React + Vite + TypeScript UI. See the repo README for running the full app.

- `npm run dev` — dev server on :5173, proxies `/api` to :8000
- `npm test` — Vitest unit tests · `npm run e2e` — Playwright flows (recorded synthetic fixture, no server needed)
- `npm run gen:api` — regenerate `src/api/schema.d.ts` from `../api/openapi.json` (server owns the contract)

Design: `CINESCOUT_DESIGN.md` in the research repo (apple-design + ui-ux-pro-max).
