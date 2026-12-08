#!/usr/bin/env bash
# Starts a throwaway Postgres 16 cluster without Docker (for environments where Docker
# Hub is not reachable). Prints the WA_TEST_DATABASE_URL to export.
set -euo pipefail

PG_BIN="${PG_BIN:-$(ls -d /usr/lib/postgresql/16/bin 2>/dev/null || dirname "$(command -v pg_ctl)")}"
DATA="${WA_LOCAL_PGDATA:-/tmp/wa-pgdata}"
PORT="${WA_LOCAL_PGPORT:-55432}"
RUN_AS=()
[ "$(id -u)" = "0" ] && RUN_AS=(sudo -u postgres)

if [ ! -d "$DATA" ]; then
  mkdir -p "$DATA" && [ "${#RUN_AS[@]}" -gt 0 ] && chown postgres "$DATA"
  "${RUN_AS[@]}" "$PG_BIN/initdb" -D "$DATA" -U work_assistant --auth=trust >/dev/null
fi
if ! "${RUN_AS[@]}" "$PG_BIN/pg_ctl" -D "$DATA" status >/dev/null 2>&1; then
  "${RUN_AS[@]}" "$PG_BIN/pg_ctl" -D "$DATA" -o "-p $PORT -k /tmp" -l "$DATA/log" start >/dev/null
fi
until "$PG_BIN/pg_isready" -h 127.0.0.1 -p "$PORT" >/dev/null 2>&1; do sleep 0.5; done
"$PG_BIN/psql" -h 127.0.0.1 -p "$PORT" -U work_assistant -d postgres -tAc \
  "SELECT 1 FROM pg_database WHERE datname='work_assistant_test'" | grep -q 1 \
  || "$PG_BIN/createdb" -h 127.0.0.1 -p "$PORT" -U work_assistant work_assistant_test

echo "export WA_TEST_DATABASE_URL=postgresql+psycopg://work_assistant@127.0.0.1:$PORT/work_assistant_test"
