# The review server

The server App Review signs in to when it checks the iPhone app
(private/plan-2026-12-23-app-store.md): the real Humpback, with a small library of freely
licensed music and one account for the reviewers. Its address and the account go only to App
Review, in App Store Connect's sign-in details. It isn't a public demo, though it could become
one later.

It's an ordinary Humpback install, with five differences:

- **A locked account**, named in `DEMO_USERS`. The reviewers can use everything, but they can't
  change how it signs in: its password, passkeys, picture, sessions, API tokens, app passwords
  and scrobbling services are locked. So a reviewer can't lock the next one out, and nobody
  else can either if the address gets around.
- **Built here.** No images are published for this branch, so the server builds its own from
  the checkout (`compose.build.yaml`, switched on in `.env`). The first start takes a while.
- **Read-only music.** The worker gets the music folder read-only, so no tags or files can
  change.
- **Off the network.** The echo container doesn't run.
- **Reset every night** to a saved copy, so a review that runs over a few days starts each day
  from the same place. Who's signed in is kept, so a reviewer isn't signed out halfway through.

It's reached through a Cloudflare Tunnel, with no port open on the machine. Apple's reviewers
sign in from addresses nobody can list in advance, so it has to be open to the internet:
**no Cloudflare Access in front**, as they can't get past it. On a home network, give the
machine a network of its own.

## Setting it up

On the demo machine (about 4 cores and 8 GB of memory, for the sonic analysis):

1. Clone Humpback, go to its folder, and check out `apple-review`: the branch with this folder.
2. Copy the files in:
   ```sh
   cp deploy/demo/compose.demo.yaml compose.override.yaml
   cp deploy/demo/env.example .env
   ```
3. Fetch the music (see below), then fill in `.env`: its address, the two secrets, the tunnel's
   token and the music folder. In
   Cloudflare (Zero Trust → Networks → Tunnels), give the tunnel that address as its public
   hostname, with the service `http://frontend:8080`.
4. Start it: `docker compose up -d`. Open the address and make the admin account with the setup
   code from `docker compose logs frontend`.
5. As the admin:
   - Add the music folder (Settings → Library → Folders) and wait for the library.
   - Turn **Tag new arrivals** off for the folder: the music is read-only.
   - Switch the sonic analysis on (Settings → Sonic analysis), and wait for it.
   - Make an invite link, and use it for the account `demo`, with the password for App Review.
6. Sign in as `demo` and make it look lived in: a few playlists and stations, some ratings and
   scrobbles.
7. Save the copy the nightly reset goes back to: `deploy/demo/save.sh`. Save it again after
   changing anything that should stay.
8. Add the nightly reset and the health check to the machine's crontab (`crontab -e`), with the
   server's address and your own ping address:
   ```
   0 4 * * *   cd /path/to/humpback && deploy/demo/reset.sh >> /var/log/humpback-review.log 2>&1
   */5 * * * * DEMO_URL=https://... PING_URL=https://hc-ping.com/... /path/to/humpback/deploy/demo/check.sh
   ```

## The music

`music.sh` fetches albums at random from the Internet Archive's netlabels collection: only those
licensed CC BY, CC BY-SA or CC0, which may be played to anyone as long as they're credited. It
needs `ia` (`uv tool install internetarchive`) and jq:

```sh
deploy/demo/music.sh 100 /srv/demo-music
```

It takes each album's own MP3, Ogg, Opus or AAC files, with its cover, and leaves out singles,
radio shows and albums with no tags. Run it again to add more. Who to credit for each album is
in `CREDITS.tsv` in the music folder.

## Saving and resetting

`save.sh` and `reset.sh` find the containers by the folder they were started from, so they work
however the server was started: `docker compose up -d` here, or a tool such as Komodo, which
names the project itself. The reset reads the saved copy through before anything is dropped,
and puts it back in one transaction: if anything goes wrong, the database is left as it was.

## The health check

`check.sh` asks the server's health from outside, through Cloudflare, as App Review would.
When it answers, the script pings `PING_URL`: a dead man's switch, such as healthchecks.io,
that tells you when the pings stop. That covers the machine being off too.

## Updating

`git pull && docker compose up -d --build`: the images are built from the checkout. The nightly
reset applies the new version's database changes to the saved copy before starting again.
