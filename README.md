<h1>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="branding/humpback/png/lockup-on-dark-transparent-2000.png">
    <img src="branding/humpback/png/lockup-2000.png" alt="Humpback" width="450">
  </picture>
</h1>

A self-hosted music server and player for your own folders of music. Its own player has radios and DJs. There are also mix tapes and CDs to share as a link, fast rating, your listening history with stats, playlists with rules, new releases, requests, gigs, and tools for artwork, tags, and lyrics. Several people can use one instance, each with their own account.

**Documentation, every feature, the services it uses, and the API reference: [gethumpback.app](https://gethumpback.app).**

> [!WARNING]
> Humpback is in active development, and things can change quickly, sometimes several versions in one day. Before you update, read the [release notes](https://github.com/joakimkingstrom/humpback/releases), and take regular [backups](#backups).

![Play mode's home: recently played albums, your radios, the sidebar and the player bar](docs/screenshots/play-home.png)

## What it does

- **Play**: Humpback's own player. A home page of widgets, your library as tiles and a Tracks table, now playing with lyrics and karaoke, gapless fades, your own radio stations with DJs, casting, and keyboard shortcuts.
- **Other apps**: a music folder's library also plays from any Subsonic or OpenSubsonic app (Symfonium, Feishin, …), with a password created for each in your profile.
- **Friends' libraries**: pair two Humpback servers, and share a library with named people on the other: it becomes part of theirs, and plays straight from yours.
- **Metadata, your way**: genres, release dates, labels, release types, countries, and band members from MusicBrainz, and from friends' servers so each thing is looked up once. You choose field by field: never, fill blanks, suggest, or replace. Titles are only ever suggested, and your files aren't changed.
- **Mix tapes and CDs**: record one for someone, with a note and a picture, and send it as a link they open in the browser.
- **Rate**: swipe cards on a phone, fifteen at a time on a computer, or play Guess the intro. Ratings are yours, on every track, album, and artist.
- **History**: every scrobble, plus what you import from Last.fm and ListenBrainz, with stats, a map, streaks, Rediscover, and Rewind. Scrobbles can go on to Last.fm, ListenBrainz, and others.
- **Playlists** with rules, refreshing themselves; imports from files, Spotify, and Tidal.
- **New music and gigs**: releases from the artists you follow, what's missing, requests (with Lidarr), and gigs near you.
- **Artwork and music files**: artist logos, album covers, tags, lyrics, renames, and duplicates, all previewed and undoable.

All of it is described on the [website](https://gethumpback.app).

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

Open `APP_URL` and create your account: a name and a password. The first account becomes the instance admin. To make sure that's you, it has to enter the **setup code** the web app writes to its log while there's no account. Find it with `docker compose logs frontend`; there's a new code at each start until the instance is claimed. `INITIAL_ADMIN` can also limit it to one name. Everyone after joins by an invite link an admin creates. Then Get started asks where your music is: set `MUSIC_MOUNT` in `.env` to your music folder first (see the comments in `.env.example`).

Services:

| Service | What it does |
|---|---|
| `db` | Postgres 18 |
| `db-init` | Applies database migrations, then exits |
| `frontend` | The web app and its API (port 8080) |
| `worker` | Background jobs, and the scans of your music folders |
| `media` | Reads the music files for the web app, mounted read-only |
| `searxng` | Optional (`--profile search`): image search for artist logos, internal only |
| `traefik` | Optional (`--profile traefik`): HTTPS reverse proxy with Let's Encrypt |
| `tailscale` | Optional (`--profile tailscale`): Humpback on your tailnet over HTTPS, and on the internet with Funnel |
| `cloudflared` | Optional (`--profile cloudflared`): Humpback on the internet through a Cloudflare Tunnel, with no port opened |
| `echo` | Takes part in humpback.network, when that's switched on in Settings |
| `sonic` | Optional (`--profile sonic`): sonic analysis of your music (`humpback-sonic`, see `analyser/`), which it only reads |

The optional ones start with `--profile <name>` (`search`, `traefik`, `tailscale`, `cloudflared`, `sonic`). To have a plain `docker compose up -d` start them too, list them in `.env`:

```bash
COMPOSE_PROFILES=tailscale,traefik
```

Already running Traefik? Copy `compose.override.example.yaml` to `compose.override.yaml` and adjust.

### The images

Compose builds Humpback from this folder the first time it starts: an image for each kind of service, with only what that service uses. They are `humpback-web` for the web app, `humpback-worker` for the worker, echo and the database's migrations, `humpback-media` for the media service, and `humpback-sonic` for the sonic analyser. They're "distroless": Python, the libraries it needs and Humpback, with no shell or package manager. So `docker compose exec frontend humpback …` works, but a shell doesn't. To update, fetch the newer code and build again:

```bash
git pull
docker compose up -d --build
```

### On a phone

Open your Humpback address in Safari and choose **Share → Add to Home Screen** (Chrome: **⋮ → Add to Home screen**). Opened from its icon, it runs full screen like an app and starts on the Rate page (Settings → Common changes that).

### Optional services

Humpback needs only a folder of music. Last.fm, ListenBrainz, fanart.tv, Tidal, Spotify, AcoustID, JamBase, Ticketmaster, setlist.fm, Data Thistle, Unsplash, Lidarr, SearXNG and Tailscale are each optional: their keys go in **Settings → Services** or `.env` (see the comments in `.env.example`). What each is for, what it needs and what's sent to it is on the website: [Services it uses](https://gethumpback.app/services/).

Your music folder (`MUSIC_MOUNT`, and `MUSIC_MOUNT_2` and `MUSIC_MOUNT_3` for more) is mounted read-write in the **worker** container only. That's where tags are edited, and lyrics and pictures saved beside your music, when you allow that for a folder. Everywhere else it's read-only.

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

- **Your music files**, if you've allowed Humpback to change them (a folder's settings, in Settings → Library → Folders). Every change can be undone from Tag history, but that isn't a backup.

### Who can sign in

Everyone has an account of their own: a name and a password, with passkeys and a sign-in provider of your own (OpenID Connect, set up in Settings → Users) as other ways in. New people join only by an invite link an admin makes.

### Coming from Plex

Get started can import a Plex library once: ratings, play counts, playlists, radio stations, and what Plex knows of your artists and albums. Admins import everything; anyone else, their own ratings and play counts. Nothing else needs Plex.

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
uv run humpback echo         # humpback.network's rounds and buoy (only while taking part)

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

A pull request that changes a feature comes with an update to the [website](https://gethumpback.app)'s docs.

### Versions and releases

Every image built from `main` gets the next version number (`0.2.<commits>`), shown on Settings → About. Each release has the API's `openapi.json` attached; the website's API reference is drawn from it.

## Credits

- IP geolocation by [DB-IP](https://db-ip.com) (IP to City Lite, CC BY 4.0), downloaded monthly to the server; lookups never leave it.
- Country shapes from [Natural Earth](https://www.naturalearthdata.com) (public domain); rebuild with `frontend/scripts/world-map.mjs`.
- Artist logos from [fanart.tv](https://fanart.tv), artist IDs and releases from [MusicBrainz](https://musicbrainz.org) (CC0), release covers from the [Cover Art Archive](https://coverartarchive.org), fingerprints by [Chromaprint](https://acoustid.org/chromaprint) and matched by [AcoustID](https://acoustid.org), fonts from [Google Fonts](https://fonts.google.com). Images keep their own terms; logo packs record where each one came from.

## Licence

Humpback is free software, under the [GNU Affero General Public License](LICENSE), version 3 or (at your option) any later version. It comes with no warranty. The Affero licence asks one thing more than the GPL: if you change Humpback and let other people use your copy over a network, they must be able to get your version's source. Settings → About links to it.

The name and the logo aren't part of that: they're under [their own terms](branding/LICENSE.md). Use them to point at Humpback; a changed version needs a name and a logo of its own.

The models the sonic analyser downloads have terms of their own (see `analyser/README.md`): some are for non-commercial use only.
