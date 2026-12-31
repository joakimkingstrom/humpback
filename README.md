<h1>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="branding/humpback/png/lockup-on-dark-transparent-2000.png">
    <source media="(prefers-color-scheme: light)" srcset="branding/humpback/png/lockup-2000.png">
    <img src="branding/humpback/png/lockup-2000.png" alt="Humpback" width="450">
  </picture>
</h1>

A self-hosted music server and player for your own folders of music. Several people can share one server, each with an account of their own.

**Documentation:** every feature, the services Humpback uses, and the API reference are on [gethumpback.app](https://gethumpback.app).

> [!WARNING]
> Humpback is in active development, and things can change quickly, sometimes several versions in one day. Before you update, read the [release notes](https://github.com/joakimkingstrom/humpback/releases), and take regular [backups](#backups).

https://github.com/user-attachments/assets/947488cf-db47-4580-a35b-ebc6b685a138

<sub>A tour of Humpback: a minute and a half, without sound. Also on [gethumpback.app](https://gethumpback.app/#see-it-in-action).</sub>

## What Humpback does

- **Play**: Humpback's own player.
  - Your library as tiles, and as a table of tracks.
  - Now Playing, with lyrics and karaoke.
  - Gapless fades, casting, and keyboard shortcuts.
  - Radios of your own, with DJs.
- **Other apps**: your library also plays in any Subsonic or OpenSubsonic app, such as Symfonium or Feishin. Create a password for each in your profile.
- **Friends' libraries**: pair two Humpback servers, and share a library with named people on the other. It becomes part of their library, and plays straight from yours.
- **Metadata, your way**: genres, release dates, labels, release types, countries, and band members, from MusicBrainz. Friends' servers share what they've looked up, so each thing is looked up only once.
  - You choose field by field: never, fill blanks, suggest, or replace.
  - Titles are only ever suggested. Your files aren't changed unless you ask for it.
- **Mix tapes and CDs**: record one for someone, with a note and a picture. They open it as a link in their browser.
- **Rate**: swipe cards on a phone, rate fifteen at a time on a computer, or play Guess the intro. You rate tracks, albums, and artists, and your ratings are your own.
- **History**: every scrobble, and what you import from Last.fm and ListenBrainz.
  - Stats, a map, streaks, Rediscover, and Rewind.
  - Scrobbles can also go on to Last.fm, ListenBrainz, and others.
- **Playlists**: playlists with rules keep themselves up to date. Import others from files, Spotify, and Tidal.
- **New music and gigs**: releases from the artists you follow, what's missing, requests (with Lidarr), and gigs near you.
- **Artwork and music files**: artist logos, album covers, tags, lyrics, renames, and duplicates. You see every change before it's made, and can undo it.

| | |
| --- | --- |
| ![Now playing: the cover, and the progress curve](docs/screenshots/now-playing.png) | ![Recording a mix tape](docs/screenshots/mixtape.png) |
| ![The Tracks page](docs/screenshots/tracks.png) | ![The radio editor, with its DJs](docs/screenshots/station.png) |

<sub>The listening history in the screenshots is made up. Album covers and artist pictures belong to their owners.</sub>

## Running with Docker

1. Copy the example settings:

   ```bash
   cp .env.example .env
   ```

2. In `.env`, fill in `APP_URL`, `APP_SECRET_KEY`, and `POSTGRES_PASSWORD`, and set `MUSIC_MOUNT` to your music folder. The comments in the file explain each one.
3. Start Humpback:

   ```bash
   docker compose up -d
   ```

4. Open `APP_URL`, and create your account with a name, a password, and the **setup code**. This first account becomes the admin, and the code makes sure it's yours.
   - The web app writes the code to its log: `docker compose logs frontend`.
   - There's a new code at each start, until the first account exists.
5. **Get started** then asks where your music is.

Everyone after you joins with an invite link an admin creates. To allow only one name for the first account, set `INITIAL_ADMIN`.

### The services

| Service | What it does |
|---|---|
| `db` | The database (PostgreSQL 18) |
| `db-init` | Brings the database up to date, then stops |
| `frontend` | The web app and its API (port 8080) |
| `worker` | Background jobs, and scanning your music folders |
| `media` | Reads the music files for the web app, read-only |
| `echo` | Takes part in humpback.network, when that's turned on in Settings |
| `searxng` | Optional (`--profile search`): image search for artist logos, inside Docker only |
| `traefik` | Optional (`--profile traefik`): HTTPS with Let's Encrypt, in front of Humpback |
| `tailscale` | Optional (`--profile tailscale`): Humpback on your tailnet over HTTPS, and on the internet with Funnel |
| `cloudflared` | Optional (`--profile cloudflared`): Humpback on the internet through a Cloudflare Tunnel, with no port opened |
| `sonic` | Optional (`--profile sonic`): works out what your music sounds like (`humpback-sonic`, see `analyser/`). It only reads the files. |

The optional services start with `--profile <name>`. To start them with a plain `docker compose up -d` too, list them in `.env`:

```bash
COMPOSE_PROFILES=tailscale,traefik
```

Already running Traefik? Copy `compose.override.example.yaml` to `compose.override.yaml`, and change it to fit.

### The images

Compose pulls Humpback's published images from the GitHub Container Registry, one for each kind of service:

- `humpback-web`: the web app.
- `humpback-worker`: the worker, echo, and the database updates.
- `humpback-media`: the media service.
- `humpback-sonic`: the sonic analyser.

Each image holds only what its service uses. They're "distroless": Python, the libraries Humpback needs, and Humpback, with no shell or package manager. So `docker compose exec frontend humpback …` works, but a shell doesn't.

They follow the releases: the `stable` tag is always the newest. To stay on one, set `HUMPBACK_VERSION` in `.env` to its version (such as `0.6.2769`).

To update, pull the newer images and start again:

```bash
docker compose pull
docker compose up -d
```

To build the images from this folder instead, add `compose.build.yaml`: set `COMPOSE_FILE=compose.yaml:compose.build.yaml` in `.env` (with `compose.override.yaml` between them if you have one), then run `docker compose up -d --build`.

### On a phone

Open your Humpback address in Safari, and choose **Share → Add to Home Screen** (in Chrome: **⋮ → Add to Home screen**). Opened from its icon, Humpback runs full screen like an app, and starts on the Rate page. You can change that in **Settings → Common**.

### Optional services

Humpback needs only a folder of music. Every other service is optional, from Last.fm and ListenBrainz to fanart.tv, Spotify, and Lidarr. Add their keys in **Settings → Common → Services**, or in `.env` (see the comments in `.env.example`).

[Services Humpback uses](https://gethumpback.app/services/) lists them all, with what each is for, what it needs, and what's sent to it.

Your music folder (`MUSIC_MOUNT`, plus `MUSIC_MOUNT_2` and `MUSIC_MOUNT_3` for more) is read-write in the **worker** container only, and read-only everywhere else. The worker edits tags, and saves lyrics and pictures beside your music, in the folders where you allow it.

### Backups

Back up regularly, and before every update. **Settings → Backup** makes one file with the database (ratings, history, playlists, accounts, and settings), and the pictures and fonts kept on the server. Download it, or keep it in your music folder, in `.humpback-backup`. It can also be made every day or week, keeping the last few.

These aren't in it, so keep copies of them yourself:

- **`.env`**. Without its `APP_SECRET_KEY`, a restore can't read the saved keys and tokens for other services.
- **Your music files**, if you've allowed Humpback to change them (in a folder's settings, under **Settings → Library → Folders**). You can undo every change from Tag history, but that isn't a backup.

The sonic analysis's results are large, so they're only included if you choose. Without them, the analyser has to go through your music again after a restore, which can take days for a large library.

Keep the file private: it holds everyone's history and accounts.

To restore a backup, stop Humpback, restore the file, and start again. Everything in Humpback is replaced by what's in the backup.

```bash
docker compose stop frontend worker echo sonic
docker compose run --rm worker humpback restore /music/.humpback-backup/FILE
docker compose up -d
```

For a file you've downloaded, put it beside `compose.yaml`, and use this as the second line:

```bash
docker compose run --rm -v "$PWD":/backup:ro worker humpback restore /backup/FILE
```

The same version of Humpback can restore it, or a newer one. If a restore fails, the database stays as it was.

### Who can sign in

Everyone has an account of their own, with a name and a password. Passkeys and your own sign-in provider (OpenID Connect, set up in **Settings → Users**) are other ways in. New people join only with an invite link an admin creates.

### Coming from Plex

**Get started** can import a Plex library once: ratings, play counts, playlists, radios, and what Plex knows about your artists and albums. Admins import everything, and everyone else their own ratings and play counts. Nothing else needs Plex.

## Development

You'll need Python 3.14 or later with [uv](https://docs.astral.sh/uv/), Node 24 or later, and a PostgreSQL database.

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

- **Formatting:** `uv run ruff format` in `backend`, and `npm run format` (Prettier) in `frontend`.
- **API types:** after changing API routes or schemas, run `npm run gen:api` in `frontend`.
- **Database migrations:** `cd backend && uv run alembic revision --autogenerate -m "…"`.

There's more for developers in [`docs/`](docs): the [architecture](docs/architecture.md), [how the features work](docs/how-it-works.md), and [ideas](docs/ideas.md).

**Screenshots** in this README and on the website are from a real server, signed in as a demo user with made-up scrobbles, ratings, and gigs. They never show the size of the library, the address of the server, or anything about a real listener.

To see a change without a server, the app can also run with its API mocked, on made-up music with drawn covers:

- `cd frontend && npm run screenshots` saves screenshots in `frontend/screenshots-out/`.
- It needs Chrome. On anything but macOS, set `CHROME` to its path.
- The mocks are in `frontend/scripts/screenshots/mocks.tsx`.

A pull request that changes a feature comes with an update to the [documentation](https://gethumpback.app).

### Versions and releases

Every image built from `main` gets the next version number (`0.6.<commits>`), shown in **Settings → About**. Each release has the API's `openapi.json` attached, and the website's API reference is made from it.

## Credits

- IP geolocation by [DB-IP](https://db-ip.com) (IP to City Lite, CC BY 4.0), downloaded to the server monthly. Lookups never leave the server.
- Country shapes from [Natural Earth](https://www.naturalearthdata.com) (public domain); rebuild with `frontend/scripts/world-map.mjs`.
- Artist logos from [fanart.tv](https://fanart.tv).
- Artist IDs and releases from [MusicBrainz](https://musicbrainz.org) (CC0), and release covers from the [Cover Art Archive](https://coverartarchive.org).
- Fingerprints by [Chromaprint](https://acoustid.org/chromaprint), matched by [AcoustID](https://acoustid.org).
- Fonts from [Google Fonts](https://fonts.google.com).

Images keep their own terms, and logo packs record where each one came from.

## Licence

Humpback is free software, under the [GNU Affero General Public License](LICENSE), version 3 or (at your option) any later version. It comes with no warranty.

The Affero licence asks one thing more than the GPL. If you change Humpback, and let other people use your copy over a network, they must be able to get your version's source code. **Settings → About** links to it.

The name and the logo aren't part of that: they're under [their own terms](branding/LICENSE.md). Use them to point to Humpback. A changed version needs a name and a logo of its own.

The models the sonic analyser downloads have terms of their own (see `analyser/README.md`): some are for non-commercial use only.
