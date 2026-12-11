---
title: Services it uses
description: Every outside service Humpback can use, what for, what it needs, and what's sent.
---

Humpback needs only your Plex server. Each of these is optional, used only when it's turned on or has a key, and only from the server (your browser talks to Humpback alone, except where said). Keys go in **Settings → Common → Services** or `.env`.

## Plex

**For:** everything: your libraries, sign-in, playback, ratings, plays, playlists, radios, mixes, sonic analysis.
**Needs:** a Plex account; Plex Pass for radios, mixes, DJs and sonic features.
**Sent:** requests to your Plex server with each person's own token, and to plex.tv for sign-in and the servers you can reach.

## Listening history and scrobbling

| Service | For | Needs | Sent |
| --- | --- | --- | --- |
| **Last.fm** | Importing your history; scrobbling | An API key (import, and from 1 December 2026 a key whose owner has Last.fm Pro); its shared secret for scrobbling; you sign in on last.fm | Your username; your plays (artist, track, album, time) when scrobbling |
| **ListenBrainz** | Importing your history; scrobbling; sending your whole history | Your user token | Your plays |
| **Libre.fm, Maloja, Koito, Multi-Scrobbler** | Scrobbling | Their address and token | Your plays |

## Music information

| Service | For | Needs | Sent |
| --- | --- | --- | --- |
| **MusicBrainz** | New and upcoming releases, missing albums, band members, where artists are from, album release tags | A contact (an email address or a web page), which MusicBrainz asks every app for: set it on **Settings → Common → Services** or with `MUSICBRAINZ_CONTACT`. Nothing is asked of MusicBrainz until there is one | Artist and release IDs and names |
| **Wikidata and Wikipedia** | Band members' short bios and photos | Nothing | Member IDs |
| **SecondHandSongs** | Which tracks are covers, and whose | Nothing | Track titles and artist names |
| **LRCLIB** | Lyrics, for writing to files | Nothing | Track title, artist, album and length |
| **AcoustID** | Identifying files by how they sound | A free application key | Audio fingerprints and lengths |

## Artwork and images

| Service | For | Needs | Sent |
| --- | --- | --- | --- |
| **fanart.tv** | Artist logos, backgrounds and photos; album covers; playlist image photos | A free API key | MusicBrainz IDs |
| **Deezer, iTunes, Cover Art Archive** | Album covers | Nothing | Artist and album names (Cover Art Archive: release IDs) |
| **Tidal** | Album covers; reading public Tidal playlists | A free app's client ID and secret (developer.tidal.com) | Artist and album names; playlist links |
| **Spotify** | Reading public Spotify playlists, for importing | An app's client ID and secret | Playlist links |
| **Unsplash** | Photos for playlist images | An app's access key | Search words |
| **SearXNG** | Image search for logos | Your own SearXNG (the `search` profile) or its address | Search words, to your SearXNG |
| **Google Fonts** | Fonts for text logos and playlist images | Nothing | Font names (fonts are downloaded to the server and kept) |

## Gigs

| Service | For | Needs | Sent |
| --- | --- | --- | --- |
| **JamBase** | Upcoming gigs | A Data API key (free for non-commercial use; 1,000 requests a month, capped by `JAMBASE_MONTHLY_CAP`) | Artist names, and the place you set |
| **Ticketmaster** | Upcoming gigs (a second source) | A free Discovery API key | Artist names, and the place you set |
| **Data Thistle** | UK listings | A free account's access and refresh tokens | Artist names |
| **setlist.fm** | The gigs you've been to, and setlists | A free, non-commercial API key | Your setlist.fm username; artist names |
| **Open-Meteo** | Finding your place by name | Nothing | Only the text you type |
| **OpenStreetMap Nominatim** | Putting venues on the gig map | Nothing | Venue names and cities (one request a second, results shared) |

## Running it

| Service | For | Needs | Sent |
| --- | --- | --- | --- |
| **Lidarr** | Downloading and monitoring albums, adding artists | Its address and API key | Albums and artists to add, to your Lidarr |
| **Tailscale** | Reaching Humpback on your tailnet, with https | A Tailscale account (the `tailscale` profile) | What Tailscale needs to connect the container |
| **GitHub** | Checking for a newer version (**Settings → About**) | Nothing | A request for the latest release |
| **DB-IP** | Where you listen (the map) | Nothing: its free database is downloaded to the server monthly | Nothing: lookups stay on the server |
| **Chromecast** | Casting | A Chromecast | Your browser sends the stream's address to the device |

Data from these services keeps its own terms: logo packs record where each logo came from, and MusicBrainz data is CC0.
