#!/bin/sh
# Every five minutes: asks the demo's health from outside, as a visitor would, and pings
# PING_URL (a dead man's switch, such as healthchecks.io) when it's well. The switch tells you
# when the pings stop: the demo is down, or the machine is.
set -eu
url=${DEMO_URL:-https://demo.gethumpback.app}
: "${PING_URL:?set PING_URL to the ping address of the health check}"
curl -fsS -m 15 "$url/api/health" | grep -q '"status":"ok"'
curl -fsS -m 15 -o /dev/null "$PING_URL"
