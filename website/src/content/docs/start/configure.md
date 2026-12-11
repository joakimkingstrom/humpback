---
title: Settings and keys
description: The .env file, and the services you can add keys for.
---

Humpback works with nothing but your music folder or a Plex server. Everything else is optional: each service it can use needs a key or an account, set either in `.env` or by an admin in **Settings → Common → Services** (the setting there wins). What each service is for, what it needs and what's sent to it is on [Services it uses](/services/).

## The `.env` file

| Setting | What it's for |
| --- | --- |
| `APP_URL` | The address people open Humpback at. |
| `APP_SECRET_KEY` | A long random secret; what Humpback keeps secret (Plex tokens, service keys, passwords for other apps) is encrypted with a key derived from it. |
| `POSTGRES_PASSWORD` | The database's password (`POSTGRES_USER`, `POSTGRES_DB` to change the defaults). |
| `ACCESS_MODE` | Who can sign in with Plex until you change it in Settings: `servers` (default), `allowlist` or `open`. See [Accounts and who can sign in](/start/sign-in/). |
| `INITIAL_ADMIN` | The first account becomes the admin, with a setup code the web app writes to its log (`docker compose logs frontend`). With this set, only this Plex username or email may claim it by signing in with Plex. |
| `TZ`, `LOG_LEVEL` | Time zone and logging. |
| `POSTGRES_SHARED_BUFFERS`, `POSTGRES_EFFECTIVE_CACHE_SIZE`, `POSTGRES_WORK_MEM`, `POSTGRES_RANDOM_PAGE_COST` | How the database uses the machine. The defaults (512 MB, 1 GB, 16 MB, 1.1) suit 2 GB of memory or more and an SSD. See [the database](#the-database). |
| `DB_POOL_SIZE`, `DB_POOL_OVERFLOW` | Database connections the web app and the worker each keep open (10), and how many more each may open when busy (20). |
| `DB_STATEMENT_TIMEOUT` | The web app stops a database query that has run for this many seconds (60; 0 for never). Background jobs aren't limited. |
| `WEB_WORKERS` | How many processes the web app runs as (1). One serves about 25 people clicking at the same moment; each more uses another processor core, and the database needs cores of its own (on a 6-core machine, 2 or 3). They share the pool above, so raise `DB_POOL_SIZE` and `DB_POOL_OVERFLOW` with it (for 4 processes: 24 and 32). |
| `HUMPBACK_PORT`, `HUMPBACK_LISTEN` | Where the web app is published. Behind a reverse proxy on the same host, use `127.0.0.1:8080` so nobody can go around it. |
| `FORWARDED_ALLOW_IPS` | The proxies whose forwarded addresses are trusted. Without it, behind a proxy, everyone shares the sign-in limits and every play reads as heard on the home network. |
| `EXTRA_ORIGINS` | Other addresses Humpback is opened at (comma-separated); the Tailscale one is added by itself. |
| `MUSIC_MOUNT` | Your music folder: the library of Humpback's own, and with Plex the [music files](/explore/music-files/) features. See [Music folders](/music/folders/). |
| `MUSIC_MOUNT_2`, `MUSIC_MOUNT_3` | More music folders, mounted at `/music2` and `/music3`. |
| `SONIC_JOBS`, `SONIC_LEVEL`, `SONIC_QUICK_FIRST` | For the [sonic analysis](/music/analysis/) (the `sonic` profile): tracks at once, how thorough, and a quick pass first. Settings has them too. |
| `TAILSCALE_HOSTNAME`, `TAILSCALE_AUTHKEY` | Its name on your tailnet, and a key to join without signing in. |
| `COMPOSE_PROFILES` | The optional parts a plain `docker compose up -d` starts, comma-separated: `sonic`, `tailscale`, `traefik`, `search`. See [Install](/start/install/#the-optional-parts). |
| `HUMPBACK_HOST`, `TRAEFIK_*` | For the bundled Traefik (the `traefik` profile) or your own. |

### The database

Postgres runs in its own container, started with settings for a machine with 2 GB of memory or more and an SSD. You only need to change them for a large library on a machine with memory to spare, or for spinning disks:

- **More memory:** about a quarter of the machine's memory as `POSTGRES_SHARED_BUFFERS` and half as `POSTGRES_EFFECTIVE_CACHE_SIZE`. On an 8 GB machine that's `2GB` and `4GB`.
- **Spinning disks:** `POSTGRES_RANDOM_PAGE_COST=4`.

Change them in `.env`, then run `docker compose up -d`, which restarts the database.

### Service keys

These can all be set in **Settings → Common → Services** instead:

`LASTFM_API_KEY`, `LASTFM_SHARED_SECRET`, `FANART_API_KEY`, `ACOUSTID_API_KEY`, `UNSPLASH_ACCESS_KEY`, `MUSICBRAINZ_CONTACT`, `JAMBASE_API_KEY` (and `JAMBASE_MONTHLY_CAP`), `TICKETMASTER_API_KEY` (and `TICKETMASTER_DAILY_CAP`), `SETLISTFM_API_KEY`, `SPOTIFY_CLIENT_ID`, `SPOTIFY_CLIENT_SECRET`, `SEARXNG_URL`, `SEARXNG_SECRET`.

## In the app

Settings has five tabs, and a search that looks through them all:

- **Common**: the library and its [music folders](/music/folders/), the [sonic analysis](/music/analysis/), and what admins look after: users and access, [humpback.network](/friends/pairing/), services (the keys above, per service), Tailscale and Plex.
- **Explore**: playlist image looks, fonts, games.
- **Play**: the player, the layout, casting, public links, keyboard shortcuts.
- **You**: your profile, appearance, account (password, passkeys, scrobbling, passwords for other apps, news feeds), import and export.
- **About**: the version, and the jobs running in the background.

Two you'll use most:

- **Settings → Play → Player**: Play mode's sidebar, fades, radios, layout, casting, keyboard shortcuts. See [Player settings](/play/settings/).
- **Settings → You → Appearance**: theme and style (Soft, Pop or your own: see [Styles and themes](/start/themes/)), accent colour, colours from what's playing (the accent and a tint of the background from the cover playing, changing slowly from track to track), the background behind pages (album covers or a colour, with blur). The sun or moon in the header has the theme, colours from what's playing and the background too.
