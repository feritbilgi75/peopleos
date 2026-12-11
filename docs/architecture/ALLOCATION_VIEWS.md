# Allocation Views

Allocation views map software elements to non-software environments: hardware/execution platforms (deployment), file systems/installation units (install), and people (work assignment).

## 1. Deployment style

### Proposed production

![Deployment production](../diagrams/rendered/deployment-production.svg)

| Environment | Software allocated | Trust zone | Notes |
|---|---|---|---|
| Employee device | Browser running the SPA | Untrusted | Only HTTPS 443 to the edge |
| Edge zone | Load balancer + WAF, static hosting/CDN | DMZ | TLS 1.3 termination, rate limiting at edge |
| Application zone (Kubernetes) | `api` Pods ×3, `worker` Pods ×2 (same image) | Private | Horizontal Pod Autoscaler on CPU/latency |
| Data zone | Managed PostgreSQL (primary + standby, PITR), Redis, object storage, KMS | Private, no internet egress | Encryption at rest; backups 35 days |
| External | LLM provider (optional), corporate IdP | Untrusted / partner | LLM egress only from worker zone through allow-listed NAT; DPA required |

### Implemented prototype

![Deployment prototype](../diagrams/rendered/deployment-prototype.svg)

`docker compose up --build` starts these services. `db` is PostgreSQL. `migrate` and `seed` are one-shot jobs. `backend` is uvicorn with `WEB_CONCURRENCY` workers (2 by default in `.env.example`). `worker` runs the outbox relay and five scheduled jobs, on the data network only. Because that network is `internal: true`, the optional access webhook of Module 2 (`PEOPLEOS_ACCESS_PROVISIONER=webhook`) could not reach an outside URL from the Compose stack as shipped; the Compose files also do not pass the `PEOPLEOS_ACCESS_*` settings, so the stack runs in the default `recorded` mode. An operator who switches the webhook on has to add the settings and an outgoing route for the API and worker containers. `web` is nginx. The `seed` job runs `python -m app.seed --employees 240 --history`, so the attrition model is trained in the Compose stack. The `data` network is `internal: true` — PostgreSQL has no published port. Only `web:8080` is published. For local development without Docker, PostgreSQL 16 runs natively and the Vite dev server proxies `/api` (see README).

| Aspect | Prototype | Production (proposed) |
|---|---|---|
| Replicas | 1 API container (2 processes) + 1 worker container | 3+ API, 2+ worker |
| TLS | None (localhost) | Everywhere, `PEOPLEOS_COOKIE_SECURE=true` (enforced by config validator) |
| Sessions / rate limits | PostgreSQL / in-process | PostgreSQL / Redis |
| Secrets | `.env.example` (demo only) | Secrets manager |
| Observability | JSON stdout, `/api/v1/system/metrics` | OpenTelemetry → metrics + logs backend |
| Database HA | Single container + volume | Managed, standby, PITR |

## 2. Install style

![Install](../diagrams/rendered/install.svg)

| Source artifact | Installable unit | Installed in | Configuration |
|---|---|---|---|
| `backend/app/**`, `pyproject.toml`, `uv.lock` | `peopleos-backend` image (`backend/Dockerfile`, python:3.12-slim, non-root uid 10001) | `backend`, `migrate`, `seed` containers | `PEOPLEOS_*` env vars (`backend/app/core/config.py`) |
| `backend/migrations/**` | inside backend image | applied to PostgreSQL by `alembic upgrade head` | `PEOPLEOS_DATABASE_URL` |
| `frontend/src/**`, `package-lock.json` | static bundle `dist/` inside `peopleos-web` image (nginx) | `web` container | `nginx.conf` (CSP, proxy) |
| `.env.example` | env file | all backend containers | Never holds real secrets |
| `docker-compose.yml` | orchestration descriptor | Docker host | `POSTGRES_PASSWORD` override |

Dependencies are pinned: `backend/uv.lock`, `frontend/package-lock.json` (exact versions in `package.json`).

## 3. Work assignment style

This is a plan of ownership, not a record of who wrote which part. The team members are named in the report cover: Mert Okhan İbrahimağaoğlu, Hüseyin Deniz Kurtulan, Burakhan Kaldırım and Ferit Bilgi. We split 12 architectural units evenly: each member owns three units and reviews three others, and nobody reviews their own unit. The split was drawn at random with `python -I docs/report/assign_work.py` (fixed seed 20261127, the same result on every run). The table is exactly the output of that script; it is the same as Table 9 of the report. The table shows first names. Each row is an architectural unit with clear interfaces, so ownership can follow it. The "Interfaces" column names the code of each unit; it is not a statement about who wrote it.

| Architectural unit | Interfaces | Owner (plan) | Reviewer (plan) |
|---|---|---|---|
| Kernel, deployment and CI | `app/core`, Dockerfiles, `.github/workflows` | Ferit | Burakhan |
| Identity, audit and security tests | `/auth/*`, `/me`, `Principal`, `require()`, `/audit/*`, `AuditService` | Deniz | Mert |
| Web client shell and design system | `frontend/src/layouts`, `components/ui`, tokens | Burakhan | Deniz |
| Architecture documents, report, benchmark | `docs/` | Mert | Ferit |
| Module 1: HRIS, organisation and directory | `/hr/*` (HRIS, organisation), `/directory/*`, `CoreHRDirectory` | Ferit | Burakhan |
| Module 1: time and leave, payroll, self-service | `/hr/*` (time, payroll, self-service), `LeaveLedger` | Deniz | Mert |
| Module 2: recruiting, onboarding and offboarding | `/talent/*` (recruiting, lifecycle) | Burakhan | Ferit |
| Module 2: performance, learning, careers | `/talent/*` (performance, learning, career), `SkillsDirectory` | Mert | Deniz |
| Module 3: dashboard, forecasts, scenarios | `/analytics/*` (dashboard, planning) | Ferit | Deniz |
| Module 3: attrition and skills | `/analytics/*` (attrition, skills) | Deniz | Ferit |
| Module 4: HR Copilot and decision support | `LLMProvider`, `/copilot/*`, `/decision/*` | Burakhan | Mert |
| Module 4: workflow engine and engagement | state machine, outbox, `/workflows/*`, `/engagement/*` | Mert | Burakhan |

Reading it: each member owns 3 units and reviews 3 units. The student numbers of the members are on the report cover; the team still has to confirm that they are right (see STAKEHOLDERS.md §3).

Modules 1, 2 and 3 were built on 28 Nov 2026 in 15 work packages (WP-1a to WP-3e). The file ownership of each work package during the build is in [`plans/OWNERSHIP.md`](plans/OWNERSHIP.md). It is a different thing from the plan above: the plan assigns ownership of the 12 units for the report; `OWNERSHIP.md` says which build agent could edit which files.

The Compose files and a CI job "Docker compose smoke test" exist. This development machine has no Docker, so `docker compose up --build` was never run here. An earlier project note records one passing run of that CI job on 27 Nov 2026 (run 46065953231). It ran before Modules 1–3 existed, and we could not re-check it on 10 Dec 2026. No CI run covers Modules 1–3 yet.
