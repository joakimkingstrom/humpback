---
title: Updating and backups
description: Keep Humpback up to date, and keep backups.
---

## Updating

Read the [release notes](https://github.com/joakimkingstrom/humpback/releases) first, take a backup, then:

```bash
git pull                       # the newer code, with compose.yaml and .env.example
docker compose up -d --build   # builds the image again and starts it
```

Look through `.env.example` for settings that are new since last time.

The database is migrated when the app starts. **Settings → About** shows the version you're running and can check for a newer one.

## Backups

Back up regularly, and before every update:

- **The database** (ratings, history, playlists, settings), with the stack running:

  ```bash
  docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -Fc "$POSTGRES_DB"' > humpback.dump
  ```

  To restore it, stop the app (`docker compose stop frontend worker`), then run
  `docker compose exec -T db sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists' < humpback.dump`
  and start it again.
- **The `data` volume** (fonts, uploads, logo packs, previews, video covers):

  ```bash
  docker run --rm -v humpback_data:/data:ro -v "$PWD":/backup alpine tar czf /backup/humpback-data.tgz -C /data .
  ```

  It also holds what Humpback can make again, each kept under a size of its own: preview clips (600 MB), converted tracks (3 GB) and covers from Plex (1 GB), in `previews`, `transcodes` and `cache`. Leave those out if you want a smaller backup.

- **The `sonic` volume**, if you run the [sonic analysis](/music/analysis/): its results. They can be made again from the music, but that takes days for a large library.

- **Your music files**, if you've let Humpback change them. Every change can be undone from Tag history for 90 days, but that isn't a backup.
