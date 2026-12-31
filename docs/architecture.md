# Architecture

How Humpback is put together. To run it, see the [documentation](https://gethumpback.app). For how each feature behaves, see [how-it-works.md](how-it-works.md).

```
browser, apps ──► frontend (FastAPI: /api, /rest, and the built web app)
                     │        │
                     │        └──► media (the music files, read-only)
                     ▼
                    db (Postgres) ◄── worker (background jobs; reads and writes the music files)
                     ▲       ▲
                 db-init     └────── echo (humpback.network, when it's turned on)
              (migrations)
```

### Services (compose.yaml)

| Service | Image | Role |
|---|---|---|
| `db` | `postgres:18-alpine` | The database. Checked with `pg_isready`. Its memory and disk settings suit 2 GB or more and an SSD (`POSTGRES_SHARED_BUFFERS` and three more in `.env`). |
| `db-init` | `humpback-worker` | Runs the migrations, then exits. The others wait for it to succeed. |
| `frontend` | `humpback-web` | FastAPI (uvicorn), with the API and the built web app. Of the services that always run, the only one with a published port (`HUMPBACK_LISTEN`). |
| `worker` | `humpback-worker` | The Procrastinate worker. Its queue is in Postgres, so there's no Redis. The only service that can write to the music folders. |
| `media` | `humpback-media` | Sends the music files to the web app (`humpback media`). It has the music folders read-only, no database, and a network of its own, and answers only requests the web app signed. |
| `echo` | `humpback-worker` | Takes part in humpback.network (`humpback echo`), when an admin turns that on. |
| `sonic` | `humpback-sonic` | Profile `sonic`. The [analyser](../analyser/README.md). Reads the music files only. |
| `searxng` | `searxng/searxng` | Profile `search`. No published port. |
| `traefik` | `traefik` | Profile `traefik`, for people without a reverse proxy. Its one route is an inline config, so it needs no Docker socket. The labels on `frontend` are for a Traefik you already run. |
| `tailscale` | `tailscale/tailscale` | Profile `tailscale`. |
| `cloudflared` | `cloudflare/cloudflared` | Profile `cloudflared`. |

The repository's `Dockerfile` builds the web, worker, and media images, and `analyser/Dockerfile` builds the sonic one. All four are distroless: Python and what the service needs, with no shell or package manager.

There are four networks:

- `db`, with no internet access: `db`, `db-init`, `frontend`, `worker`, and `echo`.
- `media`, with no internet access: `frontend` and `media`.
- `echo`: `echo` alone, for its way out to the internet.
- `default`: `frontend`, `worker`, and the optional services.

Humpback's own services run as a user other than root, with a read-only file system, no Linux capabilities, and `no-new-privileges`.

### Repository layout

```
humpback/
├── compose.yaml                     # every service
├── compose.override.example.yaml    # running behind a Traefik you already have
├── compose.build.yaml               # building the images from this folder instead
├── .env.example
├── Dockerfile                       # the web, worker, and media images
├── searxng/settings.yml
├── analyser/                        # humpback-sonic, a program of its own
├── backend/
│   ├── pyproject.toml / uv.lock     # managed with uv
│   ├── alembic.ini                  # for `alembic revision --autogenerate` in development
│   ├── tests/
│   └── src/humpback/
│       ├── cli.py                   # humpback web | worker | media | echo | migrate | restore | …
│       ├── config.py                # the settings from the environment (pydantic-settings)
│       ├── migrate.py, migrations/  # Alembic, and Procrastinate's schema
│       ├── worker/                  # the background jobs, a module for each area
│       ├── api/                     # the FastAPI app, middleware, routes, and schemas
│       ├── auth/                    # sessions, sign-in, and the setup code
│       ├── db/                      # SQLAlchemy models (a module for each area), and instance settings
│       ├── security/                # encrypting tokens, and signing
│       ├── library/                 # what library queries share: who sees what, how plays count
│       ├── player/                  # queues, radios, DJs, converting, and lyrics
│       ├── playlists/               # playlists with rules: definitions, builder, and schedule
│       ├── ratings/                 # rating queues, and ratings
│       ├── history/                 # listening history: imports, scrobbling, and stats
│       ├── artwork/                 # artist logos and album covers, and the safe outbound fetcher
│       ├── tags/                    # music files: scans, the tag editor, and pictures in files
│       ├── live/, gigs/             # upcoming gigs, and gigs people have been to
│       ├── federation/              # paired servers, and humpback.network
│       ├── subsonic/                # the Subsonic API's answers
│       ├── plugins/                 # plugins, and their index
│       ├── server_stats/            # Server stats
│       ├── plex/, sync/             # reading a Plex library, to import it
│       └── *.py                     # smaller areas: achievements, backups, notifications, the quiz, …
├── frontend/
│   ├── package.json                 # Vite, React, TypeScript, oxlint, Prettier, and vitest
│   └── src/
│       ├── api/                     # the API client, its generated types, and the queries
│       ├── components/              # shared parts
│       ├── pages/                   # one for each route
│       ├── player/                  # the web player
│       └── cast/                    # the Chromecast receiver
└── clients/desktop/                 # the desktop app (see its README)
```

The web app uses React Router, TanStack Query, Tailwind, and `openapi-fetch`, with types that `npm run gen:api` makes from the API. A small service worker written by hand (`public/sw.js`) makes it possible to install it.

## The library

The library is what the tags in the music files say, kept in the database. Each scan reads new and changed files, and builds the library's rows again from them. What came from elsewhere (looked-up metadata, chosen pictures, and what was imported from Plex) is kept in tables of its own, and put back on top after every scan.

Artists, albums, and tracks are the same rows for everyone. What's personal, such as ratings and plays, is in `user_item_state`, a row for each person and item. Every library query joins on it, so people only see what's shared with them.

A Plex library can be imported once. It's read into the same tables as a library of its own, and is never played from or written to.

The tables are in `backend/src/humpback/db/models/`.

## Accounts and security

- **Signing in:** a name and a password (Argon2id), a passkey, or the server's OpenID Connect provider. Sessions are kept on the server.
- **The first account** becomes the admin. It needs the setup code, which the web app writes to its log while there's no account. `INITIAL_ADMIN` limits it to one name.
- **Everyone else** joins with an invite link that an admin creates.
- **Tokens for other services never reach the browser.** They're encrypted in the database (AES-GCM, with a key from `APP_SECRET_KEY`), and used only by the server.
- **Library pictures:** `/api/libraries/{id}/image` accepts only a library's own picture paths. No endpoint fetches an address of the caller's choosing unchecked.
- **The safe outbound fetcher** gets pictures from fanart.tv, search results, and addresses people type in. It checks that every address a name has is public, so it can't be used to reach the internal network. It also limits the size to 15 MB, and checks that the answer is a picture.
- **Scrobble servers people set themselves** (Libre.fm and other GNU FM servers, and ListenBrainz-compatible ones such as Maloja) may be on the home network, so they don't go through that fetcher. Instead, every request's host is checked (`history/scrobblers.server_address`: not this machine, link-local or cloud metadata addresses, or Humpback's own services), and the connection goes to the address that was checked (`artwork/fetch.GuardedTransport`). A name that later points elsewhere (DNS rebinding) gets nothing.
- **Uploaded pictures** have a size limit, and are encoded again with Pillow.
- **Cookies** are httpOnly and `SameSite=Lax`, and `Secure` over HTTPS. Requests that change something also need a custom header, against cross-site request forgery.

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
| Requests to MusicBrainz, AcoustID, LRCLIB, Nominatim, Ticketmaster, and setlist.fm | `shared.gate`: the next free moment is handed out by the database (`rate_gates`), so the web processes and the worker keep to each service's limit together |
| A share link's allowance for the day, and its counts of plays and openings | Columns and a small table (`share_links.bytes_today`, `share_visitors.opened_at`, `share_play_starts`), decided in the statement that notes them |
| The setup code, Tailscale's serving, the watch on a disconnect, the check on how busy the web app is | One process does them: the first to ask (`shared.leading`) |
| The Tailscale address | Learnt from the database by the processes that didn't see it added |
| The connection pool | `DB_POOL_SIZE` and `DB_POOL_OVERFLOW` are the web app's in all: each process takes its share |

Each process keeps its own caches (they fill and expire separately); the
rate limits on the API's routes (guards against runaway use, not exact quotas: with W
processes someone can make up to W times as many requests of a kind); and how many
conversions run at once (two per process).

## Database connections

The web app and the worker each keep a pool of connections (`DB_POOL_SIZE`, 10, and up to
`DB_POOL_OVERFLOW`, 20, more when busy); the web app's processes share theirs between them. Both
turn JIT off on their own connections (compiling a query costs more than it saves at these sizes), whatever Postgres is used. The
web app also stops a statement that has run for `DB_STATEMENT_TIMEOUT` seconds (60; 0 for
never); the worker's jobs aren't limited.

## Keeping the database in check

Postgres's own autovacuum cleans up dead rows and reuses their space. On top of that, a daily
worker job (`prune-history`, `maintenance.py`) removes what nothing reads once it's old:
- finished jobs in the queue (procrastinate's `procrastinate_jobs`, with their events):
  successful ones after 7 days, failed, cancelled, or aborted ones after 30;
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
- For 0.7 or 1.0, change the version in `backend/pyproject.toml`.
