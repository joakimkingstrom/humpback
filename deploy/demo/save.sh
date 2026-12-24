#!/bin/sh
# Saves the demo's database as it is now, for the nightly reset (reset.sh) to go back to.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
. "$here/containers.sh"
docker exec "$db" sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > "$here/saved.dump.new"
# (Only kept if it reads back whole.)
docker exec -i "$db" pg_restore --list < "$here/saved.dump.new" > /dev/null
mv "$here/saved.dump.new" "$here/saved.dump"
echo "Saved: $here/saved.dump"
