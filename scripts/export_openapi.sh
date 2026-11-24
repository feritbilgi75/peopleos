#!/usr/bin/env bash
# Regenerates backend/openapi.json and the frontend's typed API contract from the live
# FastAPI app, so frontend and backend models cannot drift (CI fails on a diff).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT/backend"
uv run python -c "
import json; from app.main import create_app; from app.core.config import Settings
print(json.dumps(create_app(Settings(environment='test', database_url='sqlite+pysqlite:///:memory:', log_level='ERROR')).openapi(), indent=1))" > openapi.json
cd "$ROOT/frontend" && npm run --silent gen:api
