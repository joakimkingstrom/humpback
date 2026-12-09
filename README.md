<h1>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="branding/humpback/png/lockup-on-dark-2000.png">
    <img src="branding/humpback/png/lockup-2000.png" alt="Humpback" width="450">
  </picture>
</h1>

A self-hosted music server and player, for a folder of music of your own or alongside your Plex & Plexamp library. A player of its own, with radios, DJs and Plex's mixes; mix tapes and CDs to give someone as a link; fast rating; your listening history with stats; playlists with rules; new releases, requests and gigs; and tools for artwork, tags and lyrics. Several people can use one instance, each with their own Plex account.

**Documentation, every feature, the services it uses, and the API reference: [plekstender.com](https://plekstender.com).**

Humpback isn't affiliated with or endorsed by Plex.

> [!WARNING]
> Humpback is in active development, and things can change quickly, sometimes several versions in one day. Before you update, read the [release notes](https://github.com/joakimkingstrom/plekstender/releases), and take regular [backups](#backups).

![Play mode's home: recently played albums, Plex's mixes for you, your radios, the sidebar and the player bar](docs/screenshots/play-home.png)

## What it does

- **Play**: Humpback's own player. A home page of widgets, your library as tiles and a Tracks table, now playing with lyrics and karaoke, gapless fades, your own radio stations with DJs (Humpback's and Plex's), Plex's mixes, casting, and keyboard shortcuts.
- **Mix tapes and CDs**: record one for someone, with a note and a picture, and send it as a link they open in the browser.
- **Rate**: swipe cards on a phone, fifteen at a time on a computer, or play Guess the intro. Ratings go to Plex.
- **History**: every Plex play, plus Last.fm and ListenBrainz, with stats, a map, streaks, Rediscover and Rewind; scrobbling onwards.
- **Playlists** with rules, saved to Plex, refreshing themselves; imports from files, Spotify and Tidal.
- **New music and gigs**: releases from the artists you follow, what's missing, requests (with Lidarr), and gigs near you.
- **Artwork and music files**: artist logos, album covers, tags, lyrics, renames and duplicates, all previewed and undoable.

All of it is described on the [website](https://plekstender.com).

| | |
| --- | --- |
| ![Now playing, with synced lyrics](docs/screenshots/now-playing.png) | ![Recording a mix tape](docs/screenshots/mixtape.png) |
| ![The Tracks page](docs/screenshots/tracks.png) | ![The station editor, with its DJs](docs/screenshots/station.png) |

<sub>All screenshots are from made-up music (`npm run screenshots` in `frontend/`).</sub>

## Running with Docker

```bash
cp .env.example .env
# Fill in APP_URL, APP_SECRET_KEY and POSTGRES_PASSWORD (see comments in the file)
docker compose up -d
```

Open `APP_URL` and sign in with Plex. The first account to sign in becomes the instance admin. To make sure that's you, it has to enter the **setup code** the web app writes to its log while nobody has signed in (`docker compose logs frontend`; a new code at each start until the instance is claimed). `INITIAL_ADMIN` can also limit it to your Plex username or email. Then connect a Plex server and choose its music library.

Services:

| Service | What it does |
|---|---|
| `db` | Postgres 18 |
| `db-init` | Applies database migrations, then exits |
| `frontend` | The web app and its API (port 8080) |
| `worker` | Background jobs |
| `searxng` | Optional (`--profile search`): image search for artist logos, internal only |
| `traefik` | Optional (`--profile traefik`): HTTPS reverse proxy with Let's Encrypt |
| `tailscale` | Optional (`--profile tailscale`): Humpback on your tailnet over HTTPS, and on the internet with Funnel |
| `sonic` | Optional (`--profile sonic`): sonic analysis of the music folder (`humpback-sonic`, see `analyser/`), which it only reads. Its results are measured against Plex’s in Settings → Sonic analysis (for the server’s owner); nothing else in the app uses them yet |

The optional ones start with `--profile <name>` (`search`, `traefik`, `tailscale`, `sonic`). To have a plain `docker compose up -d` start them too, list them in `.env`:

```bash
COMPOSE_PROFILES=tailscale,traefik
```

Already running Traefik? Copy `compose.override.example.yaml` to `compose.override.yaml` and adjust.

### The image

Compose runs the published image, `ghcr.io/joakimkingstrom/humpback:latest` (amd64 and arm64). It's published after each successful CI run on `main` (`latest`, `sha-<commit>`, and version tags), and `stable` follows releases. Pushes to `staging` that pass CI are published as `staging` (and `staging-<commit>`), for trying changes before they reach `main`. To run another tag, or your own build (`docker build -t humpback:local .`), set `HUMPBACK_IMAGE` in `.env`:

```bash
HUMPBACK_IMAGE=ghcr.io/joakimkingstrom/humpback:staging
```

`docker compose pull && docker compose up -d` updates it.

### Coming from Plekstender

Humpback used to be called Plekstender. An install from then keeps everything (the database, artwork, settings), with a few changes by hand, once:

1. Take the new `compose.yaml` (and `.env.example`, to compare).
2. In `.env`:
   - add `COMPOSE_PROJECT_NAME=plekstender`, so Compose keeps using the volumes it made under the old name. Without it, Humpback starts empty (the old volumes are still there: add the line and start again);
   - make sure `POSTGRES_USER` and `POSTGRES_DB` are there, with what they were (`plekstender` unless you chose otherwise);
   - rename the settings that started with `PLEKSTENDER_` to `HUMPBACK_` (`PLEKSTENDER_PORT` is now `HUMPBACK_PORT`, and so on), and `PLEK_SONIC_IMAGE` to `HUMPBACK_SONIC_IMAGE`;
   - if you named an image, it's now `ghcr.io/joakimkingstrom/humpback` (and `humpback-sonic`), with the same tags;
   - with the `tailscale` profile, add `TAILSCALE_HOSTNAME=plekstender` to keep the address it has.
3. `docker compose pull && docker compose up -d`.

Everyone signs in once more, and the desktop app is a new one to install (it takes its settings from the old one).

### On a phone

Open your Humpback address in Safari and choose **Share → Add to Home Screen** (Chrome: **⋮ → Add to Home screen**). Opened from its icon, it runs full screen like an app and starts on the Rate page (Settings → Appearance changes that).

### Optional services

Humpback needs only Plex. Last.fm, ListenBrainz, fanart.tv, Tidal, Spotify, AcoustID, JamBase, Ticketmaster, setlist.fm, Data Thistle, Unsplash, Lidarr, SearXNG and Tailscale are each optional: their keys go in **Settings → Services** or `.env` (see the comments in `.env.example`). What each is for, what it needs and what's sent to it is on the website: [Services it uses](https://plekstender.com/services/).

To read and edit your music files' tags, find lyrics, or save `artist.jpg` next to your music, set `MUSIC_MOUNT` in `.env` to your music folder: it's mounted read-write in the **worker** container only.

### Backups

Back up regularly, and before every update:

- **The database** (ratings, history, playlists, settings): with the stack running,

  ```bash
  docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -Fc "$POSTGRES_DB"' > humpback.dump
  ```

  To restore it, stop the app (`docker compose stop frontend worker`), then run `docker compose exec -T db sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists' < humpback.dump` and start it again.
- **The `data` volume** (fonts, uploads, logo packs, previews, video covers), for example:

  ```bash
  docker run --rm -v humpback_data:/data:ro -v "$PWD":/backup alpine tar czf /backup/humpback-data.tgz -C /data .
  ```

- **Your music files**, if you've allowed Humpback to change them (Settings → Music files → Folder scan). Every change can be undone from Tag history, but that isn't a backup.

### Who can sign in

On Settings → Admin, choose one of:

- **Approved servers** (default): people with access to a Plex server you've approved, such as friends you share your server with.
- **Allowlist**: only the Plex usernames or emails you list.
- **Open**: any Plex account.

Plex tokens are stored encrypted with a key derived from `APP_SECRET_KEY` and are never sent to the browser.

## Development

Requirements: Python 3.14+ with [uv](https://docs.astral.sh/uv/), Node 24+, and a Postgres database.

```bash
# Backend (http://localhost:8080)
cd backend
uv sync
export APP_SECRET_KEY=$(openssl rand -hex 32) APP_URL=http://localhost:5173 \
       DATABASE_URL=postgresql://humpback:humpback@localhost:5432/humpback
uv run humpback migrate
uv run humpback web          # API
uv run humpback worker       # background jobs (separate terminal)

# Frontend (http://localhost:5173, proxies /api to the backend)
cd frontend
npm install
npm run dev
```

Checks:

```bash
cd backend && uv run ruff check . && uv run mypy && \
  TEST_DATABASE_URL=postgresql://…/humpback_test uv run pytest   # wipes that database
  # (quicker: add -n auto; each worker then makes and wipes a database of its own, …_test_gw0 and so on)
cd frontend && npm run lint && npm run format:check && npm run typecheck && npm test
```

Formatting: `uv run ruff format` in `backend`, `npm run format` (Prettier) in `frontend`.

After changing API routes or schemas, regenerate the frontend types with `npm run gen:api`.
New database migrations: `cd backend && uv run alembic revision --autogenerate -m "…"`.

More for developers in [`docs/`](docs): [architecture](docs/architecture.md), [how the features work](docs/how-it-works.md) and [ideas](docs/ideas.md).

Screenshots (for the website and this README) come from the app with its API mocked: made-up music and drawn covers, never a real library. `cd frontend && npm run screenshots` takes them into `frontend/screenshots-out/` (it needs Chrome; set `CHROME` to its path elsewhere than macOS). The mocks are in `frontend/scripts/screenshots/mocks.tsx`.

A pull request that changes a feature comes with one to [plekstender-website](https://github.com/joakimkingstrom/plekstender-website) for its docs.

### Versions and releases

Every image built from `main` gets the next version number (`0.2.<commits>`), shown on Settings → About. Each release has the API's `openapi.json` attached; the website's API reference is drawn from it.

## Credits

- Plex for making the most awesome music server on earth. Extra credit to Elan Feingold for the best music player ever - Plexamp.
- IP geolocation by [DB-IP](https://db-ip.com) (IP to City Lite, CC BY 4.0), downloaded monthly to the server; lookups never leave it.
- Country shapes from [Natural Earth](https://www.naturalearthdata.com) (public domain); rebuild with `frontend/scripts/world-map.mjs`.
- Artist logos from [fanart.tv](https://fanart.tv), artist IDs and releases from [MusicBrainz](https://musicbrainz.org) (CC0), release covers from the [Cover Art Archive](https://coverartarchive.org), fingerprints by [Chromaprint](https://acoustid.org/chromaprint) and matched by [AcoustID](https://acoustid.org), fonts from [Google Fonts](https://fonts.google.com). Images keep their own terms; logo packs record where each one came from.

## Licence

MIT
