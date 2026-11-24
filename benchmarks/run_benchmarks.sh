#!/usr/bin/env bash
# Reproducible benchmark: seeds a dedicated database, starts the backend with production-like
# settings (4 uvicorn workers, no reload, no SQLite), runs Locust headless at several
# concurrency levels, and writes CSVs + a Markdown summary to benchmarks/results/.
#
# Requirements: PostgreSQL reachable at $BENCH_DB_URL (database must exist), uv, backend deps.
# Usage: benchmarks/run_benchmarks.sh [duration_seconds]
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DUR="${1:-60}"
BENCH_DB_URL="${BENCH_DB_URL:-postgresql+psycopg://peopleos@localhost:54329/peopleos_bench}"
EMPLOYEES="${BENCH_EMPLOYEES:-5000}"
PORT=8100
OUT="$ROOT/benchmarks/results"
mkdir -p "$OUT/raw"

cd "$ROOT/backend"
export PEOPLEOS_DATABASE_URL="$BENCH_DB_URL" PEOPLEOS_ENVIRONMENT=development \
       PEOPLEOS_LOGIN_RATE_LIMIT_PER_MINUTE=100000 PEOPLEOS_COPILOT_RATE_LIMIT_PER_MINUTE=100000 \
       PEOPLEOS_LOG_LEVEL=WARNING
uv run alembic upgrade head >/dev/null
uv run python -m app.seed --reset --employees "$EMPLOYEES"

uv run uvicorn app.main:app_factory --factory --host 127.0.0.1 --port $PORT --workers 4 \
  --no-access-log >"$OUT/raw/server.log" 2>&1 &
SERVER=$!
trap 'kill $SERVER 2>/dev/null || true' EXIT
for _ in $(seq 1 60); do curl -sf "http://127.0.0.1:$PORT/health/ready" >/dev/null && break; sleep 1; done

run() { # name users spawn_rate class tags
  echo ">> $1: $2 users, ${DUR}s"
  uv run locust -f "$ROOT/benchmarks/locustfile.py" --headless -H "http://127.0.0.1:$PORT" \
    -u "$2" -r "$3" -t "${DUR}s" --tags "$5" --csv "$OUT/raw/$1" --only-summary "$4" \
    >"$OUT/raw/$1.txt" 2>&1 || true
}
run read_10 10 10 ReaderUser read
run read_50 50 25 ReaderUser read
run read_100 100 50 ReaderUser read
run login_20 20 20 LoginUser login
run experience_50 50 25 ExperienceUser experience

uv run python "$ROOT/benchmarks/summarize.py" "$OUT/raw" "$EMPLOYEES" "$DUR" > "$OUT/SUMMARY.md"
cat "$OUT/SUMMARY.md"
