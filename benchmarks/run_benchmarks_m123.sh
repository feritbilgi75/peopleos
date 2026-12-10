#!/usr/bin/env bash
# Reproducible benchmark for Modules 1-3 (core_hr, talent, analytics), read-heavy typical endpoints.
# Same method as run_benchmarks.sh: Locust headless, 10/50/100 users, same duration, same CSV
# format. Runs on Windows (Git Bash) or Unix. Two backends, chosen with BENCH_BACKEND:
#
#   sqlite   (default) temporary SQLite file, ONE uvicorn worker. The worst case: SQLAlchemy's
#            default pool for SQLite is 5 connections + 10 overflow. Raw files: m1_10_*, ...
#   postgres temporary PostgreSQL 16 (embedded `pgserver` binaries) on $BENCH_PGPORT, FOUR uvicorn
#            workers, the app's own pool (20 + 20 per worker). This is the deployment of the Module 4
#            run (run_benchmarks.sh). Raw files: pg_m1_10_*, ...
#
# Either way the script seeds its own temporary database (`seed --reset --history`), starts the
# server on $BENCH_PORT, runs 3 scenarios x (1, 10, 50, 100 users + a slow-ramp 100), writes raw
# CSVs to benchmarks/results/raw/, appends (or replaces) that backend's section of
# benchmarks/results/SUMMARY.md, then stops ONLY the processes it started and deletes its
# temporary data. It never touches the development database or .local/pgdata.
#
# Usage: [BENCH_BACKEND=postgres] benchmarks/run_benchmarks_m123.sh [duration_seconds]
#   BENCH_EMPLOYEES (default 1000)   fictional employees to seed
#   BENCH_PORT      (default 8765)   server port
#   BENCH_PGPORT    (default 54330)  PostgreSQL port (postgres backend)
#   BENCH_MODULES   (default "1 2 3") modules to run, e.g. BENCH_MODULES=3
#   BENCH_PREFIX    (default pg_) raw-file prefix of the postgres backend; "pg7_" = run 7
#   BENCH_PGBIN                      directory with pg_ctl/initdb (default: pgserver in the uv cache)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DUR="${1:-60}"
BACKEND="${BENCH_BACKEND:-sqlite}"
EMPLOYEES="${BENCH_EMPLOYEES:-1000}"
PORT="${BENCH_PORT:-8765}"
PGPORT="${BENCH_PGPORT:-54330}"
MODULES="${BENCH_MODULES:-1 2 3}"
OUT="$ROOT/benchmarks/results"
RAW="$OUT/raw"
mkdir -p "$RAW"

WORK="$(mktemp -d)"
if command -v cygpath >/dev/null 2>&1; then WORK_URL="$(cygpath -m "$WORK")"; else WORK_URL="$WORK"; fi

# Use the virtualenv's executables directly so the PID we start is the server's own PID.
if [ -x "$ROOT/backend/.venv/Scripts/python.exe" ]; then
  PY="$ROOT/backend/.venv/Scripts/python.exe"
else
  PY="$ROOT/backend/.venv/bin/python"
fi

case "$BACKEND" in
  sqlite)
    WORKERS=1; PREFIX=""
    DB_URL="sqlite+pysqlite:///$WORK_URL/bench_m123.db" ;;
  postgres)
    WORKERS=4; PREFIX="${BENCH_PREFIX:-pg_}"
    PGBIN="${BENCH_PGBIN:-}"
    if [ -z "$PGBIN" ]; then
      CACHE="${UV_CACHE_DIR:-${LOCALAPPDATA:-$HOME/.cache}/uv/cache}"
      PGBIN="$(dirname "$(find "$CACHE" -path '*pgserver/pginstall/bin/pg_ctl*' 2>/dev/null | head -1)")"
    fi
    [ -x "$PGBIN/pg_ctl.exe" ] || [ -x "$PGBIN/pg_ctl" ] || { echo "no pgserver binaries found; set BENCH_PGBIN"; exit 1; }
    DB_URL="postgresql+psycopg://peopleos@127.0.0.1:$PGPORT/peopleos_bench" ;;
  *) echo "BENCH_BACKEND must be sqlite or postgres"; exit 1 ;;
esac

export PEOPLEOS_DATABASE_URL="$DB_URL" PEOPLEOS_ENVIRONMENT=development \
       PEOPLEOS_LOGIN_RATE_LIMIT_PER_MINUTE=100000 PEOPLEOS_COPILOT_RATE_LIMIT_PER_MINUTE=100000 \
       PEOPLEOS_LOG_LEVEL=WARNING

SERVER=""
PGSTARTED=""
cleanup() {
  if [ -n "$SERVER" ] && kill -0 "$SERVER" 2>/dev/null; then
    WINPID="$(cat "/proc/$SERVER/winpid" 2>/dev/null || true)"
    # /T: with 4 workers the server PID has child worker processes
    [ -n "$WINPID" ] && taskkill //PID "$WINPID" //T //F >/dev/null 2>&1 || true
    kill "$SERVER" 2>/dev/null || true
    sleep 1
  fi
  if [ -n "$PGSTARTED" ]; then
    "$PGBIN/pg_ctl" stop -D "$WORK/pgdata" -m immediate >/dev/null 2>&1 || true
    sleep 1
  fi
  rm -rf "$WORK"
}
trap cleanup EXIT

if [ "$BACKEND" = postgres ]; then
  "$PGBIN/initdb" -D "$WORK/pgdata" -U peopleos --auth=trust -E UTF8 --locale=C >"$RAW/${PREFIX}init.log" 2>&1
  "$PGBIN/pg_ctl" start -D "$WORK/pgdata" -o "-p $PGPORT -c listen_addresses=127.0.0.1" \
    -l "$RAW/${PREFIX}postgres.log" -w >/dev/null
  PGSTARTED=1
  "$PGBIN/createdb" -h 127.0.0.1 -p "$PGPORT" -U peopleos peopleos_bench
  "$PGBIN/postgres" --version | tee "$RAW/${PREFIX}version.txt"
fi

cd "$ROOT/backend"
"$PY" -m alembic upgrade head >/dev/null
"$PY" -m app.seed --reset --employees "$EMPLOYEES" --history | tee "$RAW/${PREFIX}seed_m123.txt"

"$PY" -m uvicorn app.main:app_factory --factory --host 127.0.0.1 --port "$PORT" --workers "$WORKERS" \
  --no-access-log >"$RAW/${PREFIX}server_m123.log" 2>&1 &
SERVER=$!
for _ in $(seq 1 90); do curl -sf "http://127.0.0.1:$PORT/health/ready" >/dev/null && break; sleep 1; done
curl -sf "http://127.0.0.1:$PORT/health/ready" >/dev/null || { echo "server did not become ready"; exit 1; }

run() { # name users spawn_rate class tag
  echo ">> ${PREFIX}$1: $2 users, ${DUR}s"
  "$PY" -m locust -f "$ROOT/benchmarks/locustfile_m123.py" --headless -H "http://127.0.0.1:$PORT" \
    -u "$2" -r "$3" -t "${DUR}s" --tags "$5" --csv "$RAW/${PREFIX}$1" --only-summary "$4" \
    >"$RAW/${PREFIX}$1.txt" 2>&1 || true
}
# 1 user = unloaded baseline (not in the Module 4 run); 10/50/100 = the standard levels.
for n in 1 10 50 100; do
  rate=$n; [ "$n" -gt 10 ] && rate=$((n / 2))
  case " $MODULES " in *" 1 "*) run "m1_$n" "$n" "$rate" Module1User m1;; esac
  case " $MODULES " in *" 2 "*) run "m2_$n" "$n" "$rate" Module2User m2;; esac
  case " $MODULES " in *" 3 "*) run "m3_$n" "$n" "$rate" Module3User m3;; esac
done
# 100 users again, but signing in at 5 users/s instead of 50/s (a 20 s ramp instead of a 2 s burst),
# because the burst can overload a single SQLite worker before any endpoint is measured.
case " $MODULES " in *" 1 "*) run "m1_100slow" 100 5 Module1User m1;; esac
case " $MODULES " in *" 2 "*) run "m2_100slow" 100 5 Module2User m2;; esac
case " $MODULES " in *" 3 "*) run "m3_100slow" 100 5 Module3User m3;; esac

"$PY" "$ROOT/benchmarks/summarize_m123.py" "$RAW" "$EMPLOYEES" "$DUR" "$OUT/SUMMARY.md" "$BACKEND" "$PREFIX"
