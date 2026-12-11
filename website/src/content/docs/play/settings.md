---
title: Player settings
description: Settings → Play → Player.
---

**Settings → Play → Player** (the Settings link in Play) has:

- **Playing**, in three parts:
  - **Tapping and holding**: what tapping a cover does, and what **holding** something does (below).
  - **Autoplay and history**: **autoplay** and the **listening history** (below).
  - **Sound**: the **quality**, **loudness levelling** and the **equaliser** (below).
- **Fades and skipping**: fades between tracks (and gapless albums), and what **Next** does: a click skips (or fades), a long press fades (or skips), and how long a fade is. When a skip fades, the track playing fades out over that long and the next one comes in as a sweet fade brings it in.
- **Radios and MOAR!**: what MOAR! adds (a track that sounds like this one, or another by the artist) and, for one by the artist, how it picks: from deep cuts to favourites. MOAR! never changes the DJ: its tracks are extra.
- **Artists' headers** (the server's owner): the picture and the logo at the top of an artist's page. Each is the most liked one on fanart.tv unless you choose another: any of fanart.tv's, or one you upload. A logo needs a see-through background. The pencil on an artist's page opens the same chooser.
- **Layout**: the sidebar, how much of an artist's picture their page shows at first, whether the round picture is left off when the header has the artist's logo, the mini player's size, which side now playing's cover is on, the track list.
- **Casting**: Chromecast and AirPlay.
- **Public links**: links to albums, tracks and mix tapes (admins turn them on), with the most a link sends (its quality) and how much a day.
- **Keyboard shortcuts**: see [Keyboard shortcuts](/play/shortcuts/).

**Search settings**, above the list, narrows it as you type: Player's pages first, then the rest of the settings (App's, Common, About and your profile), so any setting can be found from here. **Enter** opens the first page left and **Esc** clears the search. On a phone, it narrows the page picker.

## Click and hold

Hold a track, an album or an artist anywhere in Play, with the mouse or a finger. A ring fills around the pointer (above your finger on a touch screen), and when it's full the hold does what you chose. **How long** sets how long that takes, 0.7, 1, 1.5, 2 or 3 seconds (1 to start with).

- **Play next** (the default), **Add to the queue**, **Open the quick menu**, **Go to the artist** or **Go to the album**.
- With nothing playing yet, Play next and Add to the queue simply play it.
- A note says what it did: *Next: Pool*, *Added to the queue: Pool*, *Playing: Pool*, *Going to Paramore*.
- What doesn't fit (an artist to play next, a radio to go to the album of) opens the quick menu instead.

**Swap them** turns it round: a click on a track that plays does the hold's action, and holding it plays it. With nothing playing yet, a click still plays. It isn't there with 2-tap, where a click opens the menu.

A right click opens the quick menu whatever you chose, and so does holding **…**.

## Listening history

**Record what plays** is on by default: what you play goes into Plex's history, and from there into Humpback's and any scrobbling (ListenBrainz, Last.fm). Turned off, nothing played is recorded, for trying things out or listening privately. While it's off, a struck-through clock on the play bar says so (click it to record again). On a staging build the button is always there.

## Autoplay

When what you started ends (an album, a playlist, an artist, a mix), autoplay carries on. It doesn't after tracks you picked one by one, nor after a radio, which goes on by itself.

- **After an album**: the artist's next album (the one released after it, so 1970's is followed by 1971's), the one before, or a radio of its last track. After the artist's newest album, "the next" goes round to the oldest; before the oldest, "the one before" goes round to the newest. After anything else, and after an artist's only album, a radio of the last track plays.
- **Add to Recently played**: whether what autoplay starts goes into the sidebar's Recently played. Off by default.

## Quality

How tracks are sent to you: **Original** (the file as it is), **CD quality** (FLAC, 16-bit), or **320, 256, 192, 128 or 96 kbps**. There are two: one for Wi-Fi and wired, and one for mobile data. Only some browsers say when they're on mobile data (Chrome on Android does, Safari doesn't); where one can't tell, the first is used.

A file above the quality you chose is converted by Humpback on its way (Plex only hands over the file): to AAC at that bitrate, or, for CD quality, hi-res files (24-bit, above 48 kHz, DSD) to 16-bit FLAC. A lossy file already within it is sent as it is. Humpback converts each track once, in a second or two, and keeps it for a while, so the next one is ready before it starts and seeking works as usual.

Formats the browser can't play at all are converted whatever the quality: ALAC in Chrome and Firefox, WavPack and APE to FLAC (still lossless), DSD to 24-bit FLAC. The signal path (click the format in the play bar) says when a track was converted, to what, and why.

## Loudness levelling

Like Plexamp's, so tracks don't jump in volume from one to the next:

- **Loudness levelling**: every track at the same loudness, from Plex's analysis of it. When an album's tracks play together, they keep the album's levels, so its quiet songs stay quiet.
- **Preamp**: how much louder than the reference level (ReplayGain's −18 LUFS) to play, from −12 to +12 dB.
- **Limiter**: catches the peaks of a track that's turned up, so nothing clips. On by default.
- **Headroom**: without the limiter, turns everything down a little more, so the loudest tracks have room before they clip.
- **DSD gain**: added to DSD files, which are quiet once they're turned into PCM to play.
- **Downmix to stereo**: multichannel files (5.1 and the like) played as stereo.

In Safari, levelling only turns tracks down (so AirPlay keeps working); an iPhone or iPad doesn't let a web page change the volume at all. When you cast, the TV plays at its own level.

## Equaliser

Ten bands an octave apart, from 31 Hz to 16 kHz, and a preamp. Each goes from −12 to +12 dB in half decibels: drag a slider up for more, down for less, and double-click it to put that band back at 0.

- **Start from** has curves to begin with: Flat, More bass, Less bass, More treble, Voices forward, Quiet listening and Small speakers. Move a band afterwards and it reads **Your own**.
- The arrow beside it puts everything **back to flat**.
- **Preamp** turns the whole thing up or down. If you've turned bands up, turning the preamp down by about as much keeps the loudest tracks clear of the limiter.

The equaliser is kept **in the browser you set it in**, not with your account: it's for what the music comes out of, so the laptop's speakers and the headphones at work can each have their own.

In the [desktop app](/start/desktop/), each **output** keeps its own: the card names the one playing, and plugging headphones in switches to theirs. An output's first equaliser starts from the one you had before. A browser doesn't tell a page which output is playing, so there it's one equaliser per browser.

While anything is turned up, a limiter catches the peaks so nothing clips, whether loudness levelling's own limiter is on or not.

Safari plays without the equaliser (so AirPlay keeps working); use Chrome, Edge or Firefox for it. A TV you cast to plays without it too.

**Settings → About** has the version, the release notes, and a check for a newer version.
