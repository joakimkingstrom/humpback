#!/bin/sh
# Saves the demo's database as it is now, for the nightly reset (reset.sh) to go back to.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
cd "$here/../.."
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > "$here/saved.dump.new"
mv "$here/saved.dump.new" "$here/saved.dump"
echo "Saved: $here/saved.dump"
