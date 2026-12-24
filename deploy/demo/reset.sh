#!/bin/sh
# Every night: the database goes back to the saved copy (save.sh), so what the reviewers
# changed doesn't pile up. Who's signed in is kept, so App Review isn't signed out halfway
# through. The new version's database changes are applied to the copy before starting again.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
. "$here/containers.sh"
saved="$here/saved.dump"
[ -s "$saved" ] || { echo "No saved copy: run deploy/demo/save.sh first." >&2; exit 1; }
frontend=$(container frontend)
worker=$(container worker)
db_init=$(container db-init)
signed_in=$(mktemp)
restore=$(mktemp)
trap 'rm -f "$signed_in" "$restore"' EXIT
# The saved copy read through first, as SQL: one that can't be read leaves the server as it is.
docker exec -i "$db" pg_restore --no-owner --file=- < "$saved" > "$restore"

echo "$(date -u +%FT%TZ) Resetting the demo"
docker stop "$frontend" "$worker" > /dev/null
# (None to keep when the database is empty, after a reset that went wrong.)
psql -c "'COPY sessions TO STDOUT'" < /dev/null > "$signed_in" 2> /dev/null || : > "$signed_in"
# Everything goes first, so nothing a newer version added is left behind to trip it up. The
# saved copy goes in in the same transaction: if it fails, nothing was dropped.
{
  echo 'DROP SCHEMA public CASCADE; CREATE SCHEMA public;'
  cat "$restore"
} | psql -1 -o /dev/null -f -
# The new version's database changes (db-init runs its migrations and stops).
docker start -a "$db_init"
# Who was signed in stays signed in, but for accounts the saved copy doesn't have.
{
  echo 'CREATE TEMP TABLE kept (LIKE sessions); COPY kept FROM STDIN;'
  cat "$signed_in"
  printf '%s\n' '\.'
  echo 'TRUNCATE sessions; INSERT INTO sessions SELECT * FROM kept WHERE user_id IN (SELECT id FROM users);'
} | psql -1 -f - || echo "Who was signed in couldn't be kept: they sign in again." >&2
docker start "$worker" "$frontend" > /dev/null
echo "$(date -u +%FT%TZ) Done"
