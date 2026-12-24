# For save.sh and reset.sh: the review server's containers, found by the checkout they were
# started from. So it doesn't matter how they were started: `docker compose up` here (project
# "humpback") or a tool such as Komodo, which names the project itself.
root=$(cd "$(dirname "$0")/../.." && pwd -P)

# The container of a service (db, db-init, frontend, worker), running or not.
container() {
  found=$(docker ps -aq \
    --filter "label=com.docker.compose.project.working_dir=$root" \
    --filter "label=com.docker.compose.service=$1" | head -n 1)
  [ -n "$found" ] || { echo "No $1 container started from $root." >&2; exit 1; }
  echo "$found"
}

db=$(container db)

# psql in the database container, reading what's piped in. (Notices left out: dropping the
# schema lists every table.)
psql() {
  docker exec -i "$db" sh -c "PGOPTIONS='-c client_min_messages=warning' psql -U \"\$POSTGRES_USER\" -d \"\$POSTGRES_DB\" -q -v ON_ERROR_STOP=1 $*"
}
