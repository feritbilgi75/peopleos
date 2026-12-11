# ADR-008: React + TypeScript SPA, same-origin with the API, generated API types

- **Status:** Accepted · **Related:** FR-PLAT-003, QA-SEC-005/006, QA-USE-001

## Decision
Vite + React 19 + TypeScript, Tailwind v4 with design tokens, Radix primitives (accessible dialogs/menus/tabs), TanStack Query for server state, React Router, React Hook Form + Zod. Served from the same origin as the API (Vite proxy in dev, nginx in Compose) so cookies stay `SameSite=Strict` and CORS stays closed. API types generated from OpenAPI.

## Alternatives
Server-rendered templates (Project #1 style; weaker interaction quality); separate API origin with CORS + bearer tokens (token in JS reach).

## Consequences
+ Rich, accessible UI; contract drift caught by CI. − Browser client in TypeScript (backend still Python per PDF; see RC-002).

## Note (2026-12-11): a service worker for the app shell only
`frontend/public/sw.js` stores the app shell (the HTML page, the hashed files under `/assets/`, the brand files, the favicon and the manifest) so that the app opens without a network. It never answers `/api/` or `/health`, never touches a request that is not a GET, and stores only same-origin 200 answers to an allow-listed set of static paths; JSON, error pages and answers marked `no-store` or `private` are refused. The cache name carries the build id, and a new worker waits until the person taps "Update available". It is registered in the production build only (`src/app/pwa.ts`), and `nginx.conf` serves `/sw.js` with `Cache-Control: no-cache`. We chose this over an offline data mode because a stored signed-in answer would stay on a shared or lost device after sign-out (T61). Consequence: HR data cannot be read or written offline; offline the app shows an offline screen and a banner. See FR-ESS-010.
