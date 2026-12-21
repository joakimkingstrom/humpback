# Architecture

How Humpback is put together. For running it, see the [wiki](https://github.com/joakimkingstrom/humpback/wiki); for how individual features behave, [how-it-works.md](how-it-works.md).

```
            ┌──────────── traefik (optional, profile) ────────────┐
            │                                                      │
browser ──► frontend  (FastAPI: /api + built React SPA)            │
               │  ▲                                                │
               ▼  │                                                │
              db (Postgres) ◄── worker (same image, job runner)    │
               ▲                    │                              │
           db-init (migrations)     ├──► Plex servers (users')     │
                                    ├──► fanart.tv / MusicBrainz   │
                                    └──► searxng (internal only)   │
```

### Services (compose.yaml)

| Service | Image | Role |
|---|---|---|
| `db` | `postgres:18` | Primary store. Healthcheck with `pg_isready`. Started with memory and disk settings for 2 GB or more and an SSD (`POSTGRES_SHARED_BUFFERS` and three more in `.env`). |
| `db-init` | app image | Runs `alembic upgrade head`, then exits. Others depend on `service_completed_successfully`. |
| `frontend` | app image | FastAPI (uvicorn) serving `/api/*` and the static SPA build. Only service with a published port (`HUMPBACK_LISTEN`). |
| `worker` | app image | Procrastinate worker (Postgres-backed queue, supports periodic tasks; no Redis needed). |
| `media` | app image | The music folder's files, for the web app to play from a library of Humpback's own (`humpback media`). The music folder read-only, no database, and a network of its own; answers only requests the web app signed. |
| `searxng` | `searxng/searxng` | Profile `search`. No published port, internal network only. |
| `traefik` | `traefik:v3` | Profile `traefik`. For people without an existing reverse proxy; its one route is an inline config (no Docker socket). Labels on `frontend` are for a Traefik you already run. |

One Docker image is built from the repo (multi-stage: Node builds the SPA → Python runtime image copies `dist/`). `frontend`, `worker`, `media` and `db-init` differ only in `command`.

Networks: `db` (`internal: true`, no internet: db, db-init, frontend, worker), `media` (`internal: true`: frontend, media) and `default` (frontend, worker, searxng, traefik).

Container hardening (as in other stacks): non-root user, `read_only: true` + `tmpfs: /tmp`, `cap_drop: ALL`, `no-new-privileges`, healthchecks on every long-running service.

### Repo layout

```
humpback/                         # repo
├── compose.yaml                     # db, db-init, frontend, worker (+ searxng, traefik profiles)
├── compose.override.example.yaml    # running behind an existing Traefik
├── compose.build.yaml               # building the images from this folder instead
├── .env.example
├── Dockerfile                       # multi-stage: web build + python runtime, one image
├── searxng/settings.yml
├── backend/
│   ├── pyproject.toml / uv.lock     # uv-managed, Python 3.15 (the image)
│   ├── alembic.ini                  # for `alembic revision --autogenerate` in development
│   ├── scripts/spikes/              # probes run against a real Plex server while building
│   ├── tests/
│   └── src/humpback/
│       ├── cli.py                   # humpback web | worker | media | migrate | healthcheck | openapi
│       ├── config.py                # pydantic-settings
│       ├── migrate.py               # Alembic + procrastinate schema management
│       ├── migrations/              # Alembic revisions
│       ├── worker/                  # procrastinate app + periodic tasks, a module per area (tasks keep the name humpback.worker.<function>)
│       ├── api/                     # FastAPI app, middleware, routes and schemas (packages by area where they grew)
│       ├── auth/                    # access policy, sessions, the setup code
│       ├── db/                      # SQLAlchemy 2.0 models (a package by area), instance settings
│       ├── plex/                    # plex.tv + Plex server clients, connection picker
│       ├── security/                # token encryption, signing
│       ├── sync/                    # library mirror
│       ├── library/                 # what queries on the mirror share: who sees what, how plays count
│       ├── ratings/                 # rating queues, rating writes
│       ├── history/                 # listening history: Plex play capture, imports, scrobbling, stats
│       ├── artwork/                 # artist images and album covers; the safe outbound fetcher
│       ├── playlists/               # smart playlists: definitions, builder, schedule
│       ├── tags/                    # music files: scans, the tag editor, pictures in files
│       ├── live/                    # upcoming gigs: JamBase, Ticketmaster, Data Thistle, calendar links
│       ├── gigs/                    # gigs been to: imports, exports, places, stats
│       └── *.py                     # smaller areas: achievements, notifications, previews, Tidal, ...
└── frontend/
    ├── package.json                 # Vite 8, React 19, TypeScript 7, oxlint, Prettier, vitest
    └── src/
        ├── api/                     # openapi-fetch client, generated schema.d.ts, query hooks
        ├── auth/                    # accounts, sessions, invites
        ├── components/              # layout, UI primitives, shared pieces
        └── pages/                   # one per route
```

Frontend libraries: React Router, TanStack Query, Tailwind v4, `openapi-fetch` with types generated by `openapi-typescript` (`npm run gen:api`; run via `npx` because it needs TypeScript 5 while the app uses 7). Installable as an app through a small hand-written service worker (`public/sw.js`).

## Core idea: a local mirror of the Plex library

Almost every feature (weighted rating queues, "top 10 artists in genre X", popularity percentiles, similar-artist expansion, metadata backup) is a database query once the library is mirrored locally, and slow or impossible against the Plex API. So **library sync is built first** and the metadata-backup feature is a by-product.

- Full sync: walk the music section(s) for artists, albums and tracks, including genres, moods, styles, popularity, MBIDs and similar artists.
- Incremental sync: periodic job using `updatedAt` (metadata) and `lastViewedAt` / `lastRatedAt` (personal state) greater than the last sync; manual "sync now" button.
- Per-user state (ratings, play counts, last played) is per Plex account. It is synced with *each user's* token into a separate table.
- Ratings written in the app go to Plex first, then the mirror is updated (Plex stays the source of truth).

### Data model (first cut)

The tables as first planned; `db/models.py` has them all as they are now.

- `users`: Plex account id, username, thumb, `is_instance_admin`
- `sessions`: server-side sessions (id, user_id, expires_at, user agent)
- `libraries`: machine identifier, name, owner account id
- `library_connections`: user ↔ server, encrypted access token, `is_owner`, preferred connection URI, selected music section(s)
- `server_settings`: library path mapping (Plex path → container path), capability flags
- `artists`, `albums`, `tracks`: keyed by `(library_id, item_key)`; title, sort title, parent keys, MBID/guid, year, duration, summary, popularity (tracks: Plex `ratingCount`; albums/artists: derived from their tracks), thumb path, `raw jsonb`
- `tags` + `item_tags`: genres/moods/styles (normalised, per server)
- `similar_artists`: `(library_id, artist_key, similar_name, similar_key nullable, source)`
- `user_item_state`: `(user_id, library_id, item_type, item_key)` → user_rating, view_count, last_viewed_at
- `rating_events`: append-only log (enables undo and history)
- `artist_artwork`: status (todo/custom/done), source, transform settings jsonb, image hash, updated_by
- `playlists`: owner, server, Plex playlist key, name, `definition jsonb`, schedule, last build result
- `sync_runs`: job bookkeeping and progress for the UI
- `listens`: one row per play per user: time, artist/album/track names as played, MBIDs, duration, source + source reference, matched `(library_id, track item_key)` (nullable), `duplicate_of`, ListenBrainz submission status
- `listen_imports`: import jobs (Last.fm, ListenBrainz) with resumable cursor, progress and counts
- `user_integrations`: per-user Last.fm username, encrypted ListenBrainz token, scrobbling on/off

## Authentication, multi-user & security

### Sign-in
A name and a password (Argon2id), or a passkey. Sessions are server-side.

### Connecting a Plex account (to bring its library over)
1. Signed in, the Plex PIN flow: `POST plex.tv/api/v2/pins` → redirect to `app.plex.tv/auth#?clientID=…&code=…&forwardUrl=…` → poll/confirm the PIN → user token.
2. `GET plex.tv/api/v2/resources?includeHttps=1` → list servers (with per-server access tokens) → user picks a server and music library.
3. Connection picker: the backend tests the server's connections in order (local → remote → relay) **from the backend's point of view** and stores the first that responds.

### Instance access control
- The first account made becomes the instance admin, with the one-time setup code the web app logs while there's no account (and only under the `INITIAL_ADMIN` name, when set).
- Everyone after joins by an invite link an admin makes. Accounts have a name and a password (and passkeys); a Plex account can be connected to one, only to bring a Plex library over.

### Security requirements
- **Tokens never reach the browser.** Plex and plex.tv tokens are encrypted at rest (AES-GCM, key from `APP_SECRET_KEY`) and only used by the backend.
- **Image proxy only for allowed Plex paths.** `/api/libraries/{id}/image?path=/library/metadata/123/thumb/…` checks session ↔ server, accepts only `/library/…` and `/photo/:/transcode` paths, and resizes through Plex's transcoder. No "fetch any URL" endpoint.
- **Safe outbound fetcher** for fanart.tv, search results and user-provided URLs: http(s) only, DNS resolution checked against private/loopback/link-local ranges (blocks requests into the internal network, i.e. SSRF), max size (e.g. 15 MB), content-type sniffing with Pillow, timeouts everywhere.
- **Scrobble servers people set themselves** (Libre.fm and other GNU FM servers, ListenBrainz-compatible ones like Maloja) may be on the home network, so they don't go through the public-only fetcher. Instead every request's host is checked (`history/scrobblers.server_address`: not this machine, link-local or cloud metadata addresses, or Humpback's own services) and connected to at the address checked (`artwork/fetch.GuardedTransport`), so a name that later points elsewhere (DNS rebinding) gets nothing.
- **Uploads:** size limit, re-encoded through Pillow (strips anything that isn't an image), stored under random names.
- **Authorization:** every request is scoped to a `(user, server)` pair the user owns a token for, and writes use *that user's* token, so Plex enforces its own permissions. Server-wide actions (artist images, folder writes) require `is_owner`, i.e. the server admin.
- **Sessions:** httpOnly, `Secure`, `SameSite=Lax` cookie; state-changing requests also require a custom header (CSRF protection).
- **Rate limits:** sign-in endpoints, image search, bulk jobs (per user, per server).
- **Tests:** per-user isolation tests (user A cannot read or modify user B's playlists, ratings or servers).

### Capability flags per server
Some features only work when the app runs next to the Plex server:
- `can_write_artwork_to_folders`: requires the music share mounted into the container plus a path mapping.
- `is_owner`: required for changing artist posters.

The UI hides or disables features based on these flags rather than failing.

## More than one web process

`WEB_WORKERS` (1 by default) runs the web app as that many processes: uvicorn starts them,
shares the port between them, and brings back any that stops. One process uses one core at
most and serves about 25 people clicking at the same moment; past that, pages slow down.
More processes move the limit to the database, so they pay off for as long as Postgres has
cores to spare.

Whether another would help is measured (`humpback/server_stats/busy.py`). Each web process
times, every second, how late its event loop comes back, and every five seconds how long a
thread takes to come free; the minute's longest wait goes into the web app's Server stats row
(`server_samples.slow_ms`). A minute with a wait over half a second is a busy one. When the web
app was busy for 15 of the last 60 minutes, the admins get one notification (`busy:web`) with
what to do: set `WEB_WORKERS` one higher when the container has a core to spare and the machine
isn't busy as a whole, or why that wouldn't help. It's resolved after three calm hours. Server
stats shows the busy minutes on the web app's row.

What a process used to keep in its own memory, and all of them have to agree on, is shared
through the database (`humpback/shared.py`):

| What | How it's shared |
|---|---|
| One writer per play queue | `shared.lock`: a Postgres advisory lock, held for the edit |
| Converting a track, making an Apple TV screen | `shared.lock` per file: one process makes it, the others wait and find it made. Each writes to a file of its own until it's whole |
| Requests to MusicBrainz, AcoustID, LRCLIB, Nominatim, Ticketmaster and setlist.fm | `shared.gate`: the next free moment is handed out by the database (`rate_gates`), so the web processes and the worker keep to each service's limit together (before, each process kept to it alone) |
| A share link's allowance for the day, and its counts of plays and openings | Columns and a small table (`share_links.bytes_today`, `share_visitors.opened_at`, `share_play_starts`), decided in the statement that notes them |
| The setup code, Tailscale's serving, the watch on a disconnect, the check on how busy the web app is | One process does them: the first to ask (`shared.leading`) |
| The Tailscale address | Learnt from the database by the processes that didn't see it added |
| The connection pool | `DB_POOL_SIZE` and `DB_POOL_OVERFLOW` are the web app's in all: each process takes its share |

What stays each process's own, on purpose: caches (each fills its own, and they expire); the
rate limits on the API's routes (guards against runaway use, not exact quotas: with W
processes someone can make up to W times as many requests of a kind); and how many
conversions run at once (two per process).

## Database connections

The web app and the worker each keep a pool of connections (`DB_POOL_SIZE`, 10, and up to
`DB_POOL_OVERFLOW`, 20, more when busy); the web app's processes share theirs between them. Both turn JIT off on their own connections
(compiling a query costs more than it saves at these sizes), whatever Postgres is used. The
web app also stops a statement that has run for `DB_STATEMENT_TIMEOUT` seconds (60; 0 for
never); the worker's jobs aren't limited.

## Keeping the database in check

Postgres's own autovacuum cleans up dead rows and reuses their space. On top of that, a daily
worker job (`prune-history`, `maintenance.py`) removes what nothing reads once it's old:
- finished jobs in the queue (procrastinate's `procrastinate_jobs`, with their events):
  successful ones after 7 days, failed, cancelled or aborted ones after 30;
- records of finished background tasks (`file_scans`, `sync_runs`, `artwork_jobs`) after 90
  days, always keeping the latest 5 of each kind;
- edits to music files (`tag_change_sets`, with their `tag_changes`) 90 days after they were
  written. That's the undo history: what every changed tag and lyrics file was and became, in
  full. An edit can be undone from Tag history for 90 days; after that its record goes (the
  files aren't touched) and it can't be undone from the app. Without this the history was
  a third of a database's size.

Everything else is kept: listens, play sessions, lyrics found, release groups.

## Versions and releases

- Every image built from `main` gets a version: major.minor from `backend/pyproject.toml`, then
  the number of commits (`.github/scripts/version.sh`). It's passed into the build, reported by
  `/api/health`, shown on Home → Status, and the page offers a reload when the server's version
  changes under it.
- A release (Actions → Release) names the newest published build: a `v<version>` tag and GitHub
  release with notes from the commits since the last one, and the image tag `stable`.
- For 0.2 or 1.0, change the version in `backend/pyproject.toml`.
