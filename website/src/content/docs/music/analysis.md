---
title: Sonic analysis
description: What each track sounds like, worked out from the audio on your own machine.
---

Humpback can listen to your music: an analyser works out what each track sounds like, from the audio, on your own machine. Nothing is sent anywhere, and it only reads your files.

## What it works out

For every track:

- **What kind of music it is**: scores for 400 styles (Doom Metal, Trip Hop, Celtic…), and numbers for comparing tracks with each other.
- **Moods and character**: aggressive, relaxed, happy, sad, party, danceable, acoustic, electronic, and sung or instrumental.
- **Measurements**: loudness, tempo, key, where the sound really starts and ends, how long the ending fades, and where the frequencies stop (which gives away a "lossless" file made from an MP3).
- **A description of every ten seconds**, in numbers that can be compared with words.

## What uses it

- **Sounds like**, for tracks and for artists.
- **Radios and DJs**: what plays next, and the bridge from one track to another. See [Radios and DJs](/play/radios/).
- **The dials**, which place every track between the two words at a dial's ends, and dials of your own (**Settings → Common → Sonic analysis → Custom dials**).
- **Levelling by loudness**, so tracks and albums play at the same level.
- **Subsonic apps** that ask what sounds like a track.

For a library read through Plex, sounds like and Plex's stations go by Plex's own sonic analysis instead.

## Turning it on

The analyser is a container of its own, the `sonic` profile. It needs `MUSIC_MOUNT`, which it only reads:

```bash
docker compose --profile sonic up -d
```

Or add `sonic` to `COMPOSE_PROFILES` in `.env`. The first start downloads its models (about 90 MB, and 500 MB more for the words). **Settings → Common → Sonic analysis** shows how far it has come, and has its choices:

- **How many tracks at once**: a processor core each, half the machine's unless you say otherwise. A track takes about a gigabyte of memory while it's being analysed.
- **How thorough**:

  | Level | What's heard | Time |
  | --- | --- | --- |
  | Quick | The whole track is skimmed; its loudest half-minute is analysed | About a quarter |
  | Good | The whole track, with every other ten seconds described | About four fifths |
  | Thorough (the default) | Everything | 1 |

- **Quick first** does everything at Quick before anything at the level you chose: the whole library is usable in a quarter of the time, and gets better behind your back.

Before its first look the analyser times twenty of your tracks, and the page shows how long each level would take for your library.

## How it behaves

- **What you play most is analysed first**, whichever folder it's in. That's why Get started asks for your listening history before the analysis.
- **Only new and changed files** are analysed, when it looks again each hour. It can be stopped at any moment and carries on from where it was.
- **Results belong to the audio, not the file name**: rename, move or retag a file and it isn't analysed again.
- **Every [music folder](/music/folders/) is read**, into the same results.
- **Tracks over 30 minutes** are analysed on their first 30.

## How long it takes

About five seconds of one core for a four-minute track. Expect a library of 100,000 tracks to take two to three days the first time on a four-core machine, and longer on a small NAS.

## Without an analyser

A server with no analyser of its own can use a friend's: when a library is [shared with you](/friends/sharing/), its analysis comes with it.

## The models

Some of the models the analyser downloads are for non-commercial use only (the Essentia models from Universitat Pompeu Fabra, CC BY-NC-SA 4.0). The analyser's own README has the list.
