#!/usr/bin/env bash
# Per-run Postgres over a private local socket. No shared database credentials.
set -euo pipefail
export PATH="/usr/lib/postgresql/16/bin:$PATH"
export PGHOST="$(mktemp -d)" PGDATABASE=postgres PGUSER=postgres
initdb --no-locale -E UTF8 -U postgres -D "$PGHOST/data" --auth-local=trust --auth-host=reject
pg_ctl -D "$PGHOST/data" -o "-k $PGHOST -c listen_addresses='' -c jit=off" -l "$PGHOST/log" -w start
trap 'pg_ctl -D "$PGHOST/data" -m fast -w stop' EXIT
export RATINGS_DATABASE_URL="postgresql://postgres@localhost/postgres?host=$PGHOST&sslmode=disable"
mkdir -p .ratings-cache
psql -X -v ON_ERROR_STOP=1 -c 'create role anon; create role authenticated;'
psql -X -v ON_ERROR_STOP=1 -f ratings/daily/sql/ratings_schema.sql
if [[ -s .ratings-cache/season.dump ]]; then
  pg_restore --data-only --no-owner --no-privileges --single-transaction --disable-triggers -d postgres .ratings-cache/season.dump
fi
args=()
if [[ "${RECHECK:-false}" == true ]]; then args+=(--recheck-season); fi
python ratings/daily/daily_ratings.py "${args[@]}"
python ratings/daily/export_ratings.py player-ratings.csv
python ratings/daily/validate_feed.py player-ratings.csv
pg_dump -Fc --schema=ratings --data-only --no-owner --no-privileges -f .ratings-cache/season.dump
echo 'publish=true' >> "$GITHUB_OUTPUT"
