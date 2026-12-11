# The website's docs, for now

The pages of Humpback's website (gethumpback.app), kept here until they move to the website's
own repository. They're [Starlight](https://starlight.astro.build) content: `src/content/docs/`
holds the pages, and `astro.config.mjs` the site's settings and its sidebar.

This folder isn't a site that builds by itself: the rest of the Starlight project (its
`package.json`, styles, the `ThemeShot` component and the screenshots the `.mdx` pages show) is
in the website's repository. To move the docs there, copy `src/content/docs/` and
`astro.config.mjs` over that repository's own.

## Where the pages came from

- **Started from the website as it was for Plekstender** (its `main`), with the name, the
  addresses and the Settings paths brought up to date.
- **Rewritten for Humpback**: the home page's text, What Humpback is, Install, Accounts and who
  can sign in, Settings and keys, Updating and backups.
- **New**: Your music (music folders, bringing a library over from Plex, sonic analysis,
  metadata, other apps) and Friends' servers (pairing, sharing a library, metadata between
  servers).
- **Added to**: Music news (no more news about an artist), Playlists (made by hand), History
  (Humpback's own plays).

## Still to do

- **Play and Explore pages** were written when every library came through Plex. They're right
  for a Plex library; for a library made from music folders, each needs a read for what's
  different (ratings and playlists kept in Humpback, no Plex mixes or stations).
- **On a computer** (`start/desktop.md`) describes the desktop app signing in with Plex.
- **Addresses that are guesses**: the demo (`demo.gethumpback.app`) and the Chromecast
  receiver's page (`gethumpback.app/cast/receiver.html`).
- **In `astro.config.mjs`**, the logo and stylesheet are still the website repository's files
  by their old names (`plekstender-mark-*.svg`, `plekstender.css`).
- **Screenshots**: none of the new pages has one.
- **The API page** still says the reference is drawn from a release's `openapi.json`; no
  release has been made from this repository yet.
