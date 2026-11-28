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

`docker compose up --build` starts these services. `db` is PostgreSQL. `migrate` and `seed` are one-shot jobs. `backend` is uvicorn with 2 workers. `worker` runs the outbox relay and three scheduled jobs, on the data network only. `web` is nginx. The `seed` job runs `python -m app.seed --employees 240`. It does not pass `--history`, so the attrition model is not trained in the Compose stack. The `data` network is `internal: true` — PostgreSQL has no published port. Only `web:8080` is published. For local development without Docker, PostgreSQL 16 runs natively and the Vite dev server proxies `/api` (see README).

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

The team members are named. We split the eight units evenly: each of the four members owns two units and reviews two others. The split was drawn at random with `docs/report/assign_work.py` (seed 20261127), which also prints it. The table shows first names. Each row is an architectural unit with clear interfaces, so ownership can be split along it.

| Architectural unit | Interfaces owned | Owner | Reviewer |
|---|---|---|---|
| Kernel + deployment (Compose, CI) | `app/core`, Dockerfiles, `.github/workflows` | Ferit | Deniz |
| Identity, audit and security tests | `/auth/*`, `/me`, `Principal`, `require()`, `/audit/*`, `AuditService` | Deniz | Mert |
| Core HR directory adapter + directory UI | `CoreHRDirectory` port, `/directory/*` | Burakhan | Ferit |
| Web client shell + design system | `frontend/src/layouts`, `components/ui`, tokens | Mert | Deniz |
| Module 4 — Copilot | `LLMProvider`, `/copilot/*` | Ferit | Burakhan |
| Module 4 — Workflow engine | state machine, outbox, `/workflows/*` | Deniz | Mert |
| Module 4 — Decision support & engagement | `/decision/*`, `/engagement/*` | Burakhan | Ferit |
| Architecture documentation, report, benchmark | `docs/` | Mert | Burakhan |

Modules 1, 2 and 3 were built on 28 Nov 2026 in 15 work packages (WP-1a to WP-3e). The file ownership of each package is in [`plans/OWNERSHIP.md`](plans/OWNERSHIP.md). The table above has no team owner for these units yet. The team has not recorded who owns and who reviews each slice.

The Docker smoke test of the CI workflow (job "Docker compose smoke test") passed on 27 Nov 2026 in run 46065953231. It ran before Modules 1–3 existed. Nobody has run `docker compose up --build` on the development machine.
