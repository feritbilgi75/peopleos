# ADR-008: React + TypeScript SPA, same-origin with the API, generated API types

- **Status:** Accepted · **Related:** FR-PLAT-003, QA-SEC-005/006, QA-USE-001

## Decision
Vite + React 19 + TypeScript, Tailwind v4 with design tokens, Radix primitives (accessible dialogs/menus/tabs), TanStack Query for server state, React Router, React Hook Form + Zod. Served from the same origin as the API (Vite proxy in dev, nginx in Compose) so cookies stay `SameSite=Strict` and CORS stays closed. API types generated from OpenAPI.

## Alternatives
Server-rendered templates (Project #1 style; weaker interaction quality); separate API origin with CORS + bearer tokens (token in JS reach).

## Consequences
+ Rich, accessible UI; contract drift caught by CI. − Browser client in TypeScript (backend still Python per PDF; see RC-002).
