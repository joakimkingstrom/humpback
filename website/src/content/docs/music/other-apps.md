---
title: Other apps
description: Play your music folder's library from any Subsonic or OpenSubsonic app.
---

A library made from your [music folders](/music/folders/) also plays from any app that works with Subsonic or OpenSubsonic servers: Symfonium, Feishin, Substreamer and the like.

## Connecting an app

1. In **Settings → You → Account → Tokens**, make a password for the app. Humpback makes it up and shows it once.
2. In the app, add a Subsonic server: your Humpback address, your name, and that password.

Each app gets a password of its own, so taking one away signs that app out and nothing else. Your account's own password isn't used: Subsonic's sign-in needs the server to hold the password itself, and Humpback keeps yours only as a hash. An app that supports OpenSubsonic API keys can use the password as the key, without a name.

## What works

- **Browsing** by artist and album (and by folder, for older apps), the album lists, genres, and search.
- **Playing**: the file as it is, or converted to AAC under the bitrate the app asks for.
- **Covers**, and **lyrics** from the files.
- **Playlists**: each person's own, the same ones as in Humpback.
- **Ratings and stars**: Subsonic has a heart and one to five stars; Humpback rates out of ten. A rating there is half the one here. A star is five stars: starring rates it five, and taking the star away clears that rating (any other rating stays).
- **Plays**: what the app reports goes into your [history](/explore/history/), with the app's name as the player.
- **Sounds like**: similar tracks, and a path from one track to another, from the [sonic analysis](/music/analysis/).
- **Friends' libraries** that are [shared with you](/friends/sharing/) are there too. They play; downloading them for offline use is refused.

Podcasts, internet radio, bookmarks and shares aren't things Humpback has: an app asking for them gets an empty list.

## What doesn't

A library read through Plex isn't offered to these apps: use Plexamp or another Plex app for it.
