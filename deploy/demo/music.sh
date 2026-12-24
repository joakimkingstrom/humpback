#!/usr/bin/env bash
# Downloads albums at random from the Internet Archive's netlabels collection, licensed CC BY,
# CC BY-SA or CC0 only, with their covers, and writes who to credit for each.
#
#   deploy/demo/music.sh [how many, 100] [where to, /srv/demo-music]
#
# Needs `ia` (uv tool install internetarchive) and jq. Takes each album's own uploaded music:
# MP3, Ogg, Opus or AAC, or FLAC where there's nothing else. Albums uploaded only as WAV are
# left out (the Archive's copies of them have no tags). Albums between SMALLEST_MB (50, so not
# singles) and LARGEST_MB (1024) megabytes, counting the Archive's own copies. Run it again to
# add more: albums already there are left out of the pick. Each album goes in a folder named
# after its Internet Archive item.
set -euo pipefail

count=${1:-100}
dest=${2:-/srv/demo-music}
smallest=$((${SMALLEST_MB:-50} * 1024 * 1024))
largest=$((${LARGEST_MB:-1024} * 1024 * 1024))
pictures='*.jpg|*.jpeg|*.png'

command -v ia >/dev/null || { echo "ia is missing: uv tool install internetarchive" >&2; exit 1; }
command -v jq >/dev/null || { echo "jq is missing" >&2; exit 1; }
mkdir -p "$dest"
list=$(mktemp)
trap 'rm -f "$list" "$list.pick"' EXIT

# Every album in the collection with its licence (about 80,000: a couple of minutes). The
# search can't filter by licence itself: a wildcard in an address counts as a regex there.
echo "Listing the netlabels collection…"
ia search 'collection:netlabels AND mediatype:audio' \
  -f creator -f title -f licenseurl -f item_size >"$list"

jq -r --argjson smallest "$smallest" --argjson largest "$largest" '
  select((.licenseurl // "")
    | test("creativecommons\\.org/(licenses/by(-sa)?/|publicdomain/zero/)"))
  | select((.item_size // 0) >= $smallest and (.item_size // 0) < $largest)
  # (Not radio shows or DJ mixes: they are not albums.)
  | select(((.title // "") | test("radio show|podcast|episode|dj mix|mixtape"; "i")) | not)
  | .identifier' "$list" |
  while read -r id; do [ -e "$dest/$id" ] || echo "$id"; done |
  sort -R >"$list.pick"

echo "Downloading $count albums to $dest, picked at random from $(wc -l <"$list.pick" | tr -d ' ')…"
credits="$dest/CREDITS.tsv"
[ -e "$credits" ] || printf 'artist\talbum\tlicence\tlink\n' >"$credits"

got=0
while [ "$got" -lt "$count" ] && read -r id; do
  # The files uploaded, not the Archive's own copies, thumbnails and spectrograms.
  uploaded=$(ia list "$id" -c name,source 2>/dev/null | awk -F'\t' '$2 == "original" { print $1 }') || true
  if grep -qiE '\.(mp3|ogg|oga|opus|m4a)$' <<<"$uploaded"; then
    music='*.mp3|*.MP3|*.ogg|*.oga|*.opus|*.m4a'
  elif grep -qiE '\.flac$' <<<"$uploaded"; then
    music='*.flac|*.FLAC'
  else
    continue # (only WAV, or a zip)
  fi
  if ! ia download "$id" --destdir="$dest" --source=original \
    --glob="$music|$pictures" --exclude='__ia_thumb.jpg' -R 3 -q; then
    echo "  $id didn't download: another instead" >&2
    rm -rf "${dest:?}/$id"
    continue
  fi
  got=$((got + 1))
  echo "[$got/$count] $id"
  jq -r --arg id "$id" 'select(.identifier == $id)
    | [.creator // "", .title // "", .licenseurl, "https://archive.org/details/\(.identifier)"]
    | map(if type == "array" then join(", ") else . end) | @tsv' "$list" >>"$credits"
done <"$list.pick"

[ "$got" -eq "$count" ] || echo "Only $got albums could be found." >&2
echo "Done. Who to credit is in $credits."
