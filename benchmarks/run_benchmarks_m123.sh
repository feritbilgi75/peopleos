#!/usr/bin/env bash
# Reproducible benchmark for Modules 1-3 (core_hr, talent, analytics), read-heavy typical endpoints.
# Same method as run_benchmarks.sh: Locust headless, 10/50/100 users, same duration, same CSV
# format. Differences, on purpose: its own temporary SQLite database (never the dev database),
# its own port, ONE uvicorn worker, no PostgreSQL needed. Runs on Windows (Git Bash) or Unix.
#
# The script seeds the temporary database (`seed --reset --history`), starts the server on
# $BENCH_PORT, runs 3 scenarios x 3 user counts, writes raw CSVs to benchmarks/results/raw/,
# appends (or replaces) the "Modules 1-3" section of benchmarks/results/SUMMARY.md, then stops
# ONLY the server it started and deletes the temporary database.
#
# Usage: benchmarks/run_benchmarks_m123.sh [duration_seconds]
#   BENCH_EMPLOYEES (default 1000)  fictional employees to seed
#   BENCH_PORT      (default 8765)  server port
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DUR="${1:-60}"
EMPLOYEES="${BENCH_EMPLOYEES:-1000}"
PORT="${BENCH_PORT:-8765}"
OUT="$ROOT/benchmarks/results"
RAW="$OUT/raw"
mkdir -p "$RAW"

WORK="$(mktemp -d)"
if command -v cygpath >/dev/null 2>&1; then WORK_URL="$(cygpath -m "$WORK")"; else WORK_URL="$WORK"; fi
export PEOPLEOS_DATABASE_URL="sqlite+pysqlite:///$WORK_URL/bench_m123.db" \
       PEOPLEOS_ENVIRONMENT=development \
       PEOPLEOS_LOGIN_RATE_LIMIT_PER_MINUTE=100000 PEOPLEOS_COPILOT_RATE_LIMIT_PER_MINUTE=100000 \
       PEOPLEOS_LOG_LEVEL=WARNING

# Use the virtualenv's executables directly so the PID we start is the server's own PID.
if [ -x "$ROOT/backend/.venv/Scripts/python.exe" ]; then
  PY="$ROOT/backend/.venv/Scripts/python.exe"
else
  PY="$ROOT/backend/.venv/bin/python"
fi

SERVER=""
cleanup() {
  if [ -n "$SERVER" ] && kill -0 "$SERVER" 2>/dev/null; then
    WINPID="$(cat "/proc/$SERVER/winpid" 2>/dev/null || true)"
    kill "$SERVER" 2>/dev/null || true
    [ -n "$WINPID" ] && taskkill //PID "$WINPID" //F >/dev/null 2>&1 || true
    sleep 1
  fi
  rm -rf "$WORK"
}
trap cleanup EXIT

cd "$ROOT/backend"
"$PY" -m alembic upgrade head >/dev/null
"$PY" -m app.seed --reset --employees "$EMPLOYEES" --history | tee "$RAW/seed_m123.txt"

"$PY" -m uvicorn app.main:app_factory --factory --host 127.0.0.1 --port "$PORT" --workers 1 \
  --no-access-log >"$RAW/server_m123.log" 2>&1 &
SERVER=$!
for _ in $(seq 1 90); do curl -sf "http://127.0.0.1:$PORT/health/ready" >/dev/null && break; sleep 1; done
curl -sf "http://127.0.0.1:$PORT/health/ready" >/dev/null || { echo "server did not become ready"; exit 1; }

run() { # name users spawn_rate class tag
  echo ">> $1: $2 users, ${DUR}s"
  "$PY" -m locust -f "$ROOT/benchmarks/locustfile_m123.py" --headless -H "http://127.0.0.1:$PORT" \
    -u "$2" -r "$3" -t "${DUR}s" --tags "$5" --csv "$RAW/$1" --only-summary "$4" \
    >"$RAW/$1.txt" 2>&1 || true
}
# 1 user = unloaded baseline (not in the Module 4 run); 10/50/100 = the standard levels.
for n in 1 10 50 100; do
  rate=$n; [ "$n" -gt 10 ] && rate=$((n / 2))
  run "m1_$n" "$n" "$rate" Module1User m1
  run "m2_$n" "$n" "$rate" Module2User m2
  run "m3_$n" "$n" "$rate" Module3User m3
done
# 100 users again, but signing in at 5 users/s instead of 50/s (a 20 s ramp instead of a 2 s burst),
# because the burst can overload a single SQLite worker before any endpoint is measured.
run "m1_100slow" 100 5 Module1User m1
run "m2_100slow" 100 5 Module2User m2
run "m3_100slow" 100 5 Module3User m3

"$PY" "$ROOT/benchmarks/summarize_m123.py" "$RAW" "$EMPLOYEES" "$DUR" "$OUT/SUMMARY.md"
