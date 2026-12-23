#!/bin/sh
# Every night: the demo's database goes back to the saved copy (save.sh), so what visitors
# changed doesn't pile up. Who's signed in is kept, so App Review isn't signed out halfway
# through. The new version's database changes are applied to the copy before starting again.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
cd "$here/../.."
saved="$here/saved.dump"
[ -f "$saved" ] || { echo "No saved copy: run deploy/demo/save.sh first." >&2; exit 1; }
signed_in=$(mktemp)
trap 'rm -f "$signed_in"' EXIT
psql() { docker compose exec -T db sh -c "psql -U \"\$POSTGRES_USER\" -d \"\$POSTGRES_DB\" -q -v ON_ERROR_STOP=1 $*"; }

echo "$(date -u +%FT%TZ) Resetting the demo"
docker compose stop frontend worker
psql -c "'COPY sessions TO STDOUT'" > "$signed_in"
# (Everything goes first, so nothing a newer version added is left behind to trip it up.)
psql -c "'DROP SCHEMA public CASCADE; CREATE SCHEMA public'"
docker compose exec -T db sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --no-owner --single-transaction' < "$saved"
docker compose run --rm db-init
# Who was signed in stays signed in, but for accounts the saved copy doesn't have.
{
  echo 'CREATE TEMP TABLE kept (LIKE sessions); COPY kept FROM STDIN;'
  cat "$signed_in"
  printf '%s\n' '\.'
  echo 'TRUNCATE sessions; INSERT INTO sessions SELECT * FROM kept WHERE user_id IN (SELECT id FROM users);'
} | psql -1 -f - || echo "Who was signed in couldn't be kept: they sign in again." >&2
docker compose up -d
echo "$(date -u +%FT%TZ) Done"
