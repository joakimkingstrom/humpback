---
title: Install
description: Run Humpback with Docker Compose.
---

Humpback runs as a few containers: the web app, a worker for background jobs, a small service that hands music files to the player, and PostgreSQL. You need Docker with Compose, and either a folder of music or a Plex Media Server it can reach.

## With Docker Compose

```bash
git clone https://github.com/joakimkingstrom/humpback.git
cd humpback
cp .env.example .env
# Fill in APP_URL, APP_SECRET_KEY and POSTGRES_PASSWORD (see the comments in the file)
docker compose up -d
```

- **`APP_URL`**: the address people open Humpback at.
- **`APP_SECRET_KEY`**: a long random secret (`openssl rand -hex 32`). What Humpback keeps secret is encrypted with a key derived from it, so keep it safe and don't change it.
- **`POSTGRES_PASSWORD`**: the database's password.

The first start builds the image from the folder you cloned, which takes a few minutes.

## The first account

Open your `APP_URL`. The first account becomes the admin, and to make sure that's you it asks for the **setup code** the web app writes to its log while nobody has signed in:

```bash
docker compose logs frontend
```

Enter the code and choose a name and a password, or sign in with Plex if you have a Plex account. A new code is made each time the app starts until someone has claimed it. Everyone after you comes in by an invite link you make, or by signing in with Plex if you allow it: see [Accounts and who can sign in](/start/sign-in/).

A **Get started** window then takes you through the first steps: your music, bringing things over from Plex, your listening history, the sound analysis, and whether to take part in [the open network](/friends/pairing/#the-open-network) (off unless you say so). Each can be skipped, and all of them are in Settings afterwards.

## Your music folder

Set `MUSIC_MOUNT` in `.env` to your music folder, and run `docker compose up -d` again:

```bash
MUSIC_MOUNT=/mnt/media/music
```

It's mounted at `/music` in the worker (which reads the tags, and changes files only if you allow it), read-only in the media service (which hands files to the player), and read-only in the analyser. The web app itself never touches music files. Then add it in **Settings → Common → Library → Folders**, or in the Get started window.

Music in more than one place? `MUSIC_MOUNT_2` and `MUSIC_MOUNT_3` are mounted the same way at `/music2` and `/music3`. They make one library: see [Music folders](/music/folders/).

With a Plex server instead, connect it after signing in with Plex (**Settings → Common → Plex**) and tick its music library. `MUSIC_MOUNT` is then only needed for the [music file](/explore/music-files/) features.

## The optional parts

Each is a container of its own behind a Compose profile. Start one with `--profile`, for example `docker compose --profile sonic up -d`, or list the ones you want in `.env` so a plain `docker compose up -d` starts them every time:

```bash
COMPOSE_PROFILES=sonic,tailscale
```

| Profile | What it adds |
| --- | --- |
| `sonic` | [Sonic analysis](/music/analysis/) of your music folder: what each track sounds like. |
| `tailscale` | Humpback on your Tailscale network over HTTPS, and on the internet with Funnel. |
| `traefik` | An HTTPS reverse proxy with a Let's Encrypt certificate for your own domain. |
| `search` | SearXNG, for finding artist logos. |

### On your tailnet

The `tailscale` profile puts Humpback on your Tailscale network at `https://humpback.<tailnet>.ts.net`, with a certificate Tailscale gets and renews: no reverse proxy needed. Turn on MagicDNS and HTTPS certificates in the tailnet's admin console first. **Settings → Common → Tailscale** signs it in and turns Serve and Funnel (the internet) on or off.

### HTTPS with Traefik

The `traefik` profile runs Traefik in front of Humpback, with a Let's Encrypt certificate for your own domain. Set `HUMPBACK_HOST` (the domain, pointing at this machine) and `TRAEFIK_ACME_EMAIL` in `.env`, and also `HUMPBACK_LISTEN=127.0.0.1:8080` and `FORWARDED_ALLOW_IPS=172.16.0.0/12`. Already run Traefik? Copy `compose.override.example.yaml` to `compose.override.yaml` and adjust it instead.

Behind any reverse proxy, set `FORWARDED_ALLOW_IPS` to the proxy's address. Without it Humpback sees every visitor at the proxy's address, so sign-in limits are shared by everyone and every play reads as heard on the home network.

### Image search

The `search` profile runs SearXNG next to Humpback, for finding artist logos. It needs `SEARXNG_SECRET` in `.env`. Or point `SEARXNG_URL` at your own.
