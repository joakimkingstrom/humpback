---
title: Casting and AirPlay
description: Play on a Chromecast or an AirPlay device.
---

The cast button on the play bar sends what's playing to:

- **Chromecast** (in Chrome and Edge): Humpback's own screen on the TV, with the cover, the title, the progress, and karaoke when it's open.
- **AirPlay** (in Safari): to your AirPlay speakers, or to an Apple TV, which shows Humpback's now-playing screen (below).

The list of devices is the browser's own. **Settings → Play → Casting** has the options.

## The Chromecast's receiver

The receiver is the page the Chromecast shows while it plays. An admin chooses it in **Settings → Play → Casting**:

- **Humpback's** (the default): the receiver at `gethumpback.app/cast/receiver.html`, registered with Google once for every Humpback, so there's nothing to set up. The music and covers still come straight from your Humpback; only the receiver's page comes from gethumpback.app.
- **Your own**: register Humpback's receiver with Google yourself (a one-off fee; the settings page walks you through it), at one of your Humpback's https addresses.
- **Google's**: Google's default receiver plays the music with its own simple screen (the cover and title, no karaoke).

:::caution
Humpback's receiver depends on gethumpback.app: the Chromecast needs to be able to reach it (on the internet), and its uptime can't be guaranteed. If it isn't reachable, switch to Google's receiver, or register your own.
:::

Either way, the Chromecast fetches each track itself, from the address you opened Humpback at, so cast from an address it can reach (the local one, say, rather than the Tailscale one).

## AirPlay to an Apple TV

An Apple TV shows a still now-playing screen while it plays: the cover, big and blurred behind, with the title, the artist and the album. Humpback makes it for each track as it plays (a second or two, then kept for a while), with the track's sound in full quality for lossless files. An AirPlay speaker, such as a HomePod, just plays the sound. AirPlay started from now playing's button is the sound only; and an Apple TV that drops AirPlay as the screen starts gets the sound only from then on.

The Apple TV fetches each track itself, from the address you opened Humpback at (with a key that works for 12 hours), so AirPlay from an address it can reach: the local one, say, rather than the Tailscale one.

### Karaoke and sing-along over AirPlay

AirPlay sends the Apple TV the track with its still now-playing screen, not the lyrics moving along with it. For karaoke or sing-along on an Apple TV, use the **TV window** (in now playing, or top right in karaoke) and show it on the TV with Screen Mirroring (Control Centre → Screen Mirroring, the Apple TV as a separate display); the sound goes with it, so the lyrics stay in step. See [On a TV or a second screen](/play/karaoke/#on-a-tv-or-a-second-screen).
