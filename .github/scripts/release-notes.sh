#!/usr/bin/env bash
# Prints a release's notes: release-notes.sh <previous tag, or ""> <commit> <version>
#
# What the release brings is what its pull request into main says (the one from staging,
# written for people who run Humpback): its description, as it is. Under it, folded, the
# commits since the last release (dependency updates separately): the newest MOST of each,
# since GitHub takes notes up to 125,000 characters, and a link to them all. A release made
# of commits pushed to main without a pull request has just the commits.
# NOTES (optional) goes at the very top. Needs GH_TOKEN and REPO (owner/name), and the whole
# history.
set -euo pipefail
previous=$1 sha=$2 version=$3
MOST=300
range=${previous:+$previous..}$sha

# The pull requests merged into main since the last release, newest first (usually one).
pulls=$(
  for merge in $(git log --first-parent --merges --max-count=20 --format=%H "$range"); do
    gh api "repos/$REPO/commits/$merge/pulls" \
      --jq '.[] | select(.base.ref == "main" and .merged_at != null) | .number'
  done | awk '!seen[$0]++'
)
count=$(wc -w <<< "$pulls")

if [ -n "${NOTES:-}" ]; then printf '%s\n\n' "$NOTES"; fi
for pull in $pulls; do
  if [ "$count" -gt 1 ]; then
    printf '# %s\n\n' "$(gh pr view "$pull" --repo "$REPO" --json title --jq .title)"
  fi
  # (Without the line saying what wrote the description, and GitHub's line endings.)
  gh pr view "$pull" --repo "$REPO" --json body --jq .body | tr -d '\r' | { grep -v '^🤖 Generated with' || true; }
  echo
done

if [ -n "$pulls" ]; then
  printf '<details><summary>Every commit in this release</summary>\n\n'
else
  printf '## Changes\n\n'
fi
# The newest MOST lines of a list, then how many earlier ones there are.
newest() {
  head -n "$MOST" <<< "$1"
  local more=$(($(grep -c . <<< "$1" || true) - MOST))
  if [ "$more" -gt 0 ]; then printf -- '- …and %s earlier\n' "$more"; fi
}
# Author, a tab, the line: split into ours and Dependabot's.
log=$(git log --no-merges --format='%an%x09- %s (%h)' "$range")
ours=$(grep -v '^dependabot' <<< "$log" | cut -f2- || true)
if [ -n "$ours" ]; then newest "$ours"; fi
deps=$(grep '^dependabot' <<< "$log" | cut -f2- || true)
if [ -n "$deps" ]; then
  printf '\n## Dependency updates\n\n'
  newest "$deps"
fi
if [ -n "$pulls" ]; then printf '\n</details>\n'; fi

owner=${REPO%%/*}
printf '\nImages: `ghcr.io/%s/humpback-web`, `-worker`, `-media` and `-sonic`, tagged `%s` (also `stable`).\n' \
  "$owner" "$version"
if [ -n "$previous" ]; then
  printf '\nAll changes: https://github.com/%s/compare/%s...v%s\n' "$REPO" "$previous" "$version"
else
  printf '\nAll commits: https://github.com/%s/commits/v%s\n' "$REPO" "$version"
fi
