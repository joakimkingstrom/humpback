---
title: Music folders
description: A library of Humpback's own, read from the tags in your music files, in one folder or several.
---

Point Humpback at a folder of music and it becomes a library: artists, albums and tracks read from the tags in the files. No other server is needed. An admin sets it up in **Settings → Common → Library → Folders**.

## Adding a folder

The folder first has to be there for Humpback to read: set `MUSIC_MOUNT` in `.env` (see [Install](/start/install/#your-music-folder)), then add `/music` on the Folders page. It's read straight away, and the library is built when the scan finishes.

The tags are taken as they are: nothing is looked up to build the library, and nothing is written to your files. Covers are the pictures in the files, or `cover.jpg` and `artist.jpg` beside them.

## More than one folder

Music kept in several places (a NAS and a folder of vinyl rips, say) is still one library: an artist with albums in two folders is one artist.

- `MUSIC_MOUNT_2` and `MUSIC_MOUNT_3` in `.env` are mounted at `/music2` and `/music3`; add them under **More folders**. More than three go in `compose.override.yaml`.
- A new folder can't be inside another, or hold one.
- **The same track in two folders** is played from the first folder's file. **Put first** in a folder's settings moves it before the others.
- **Taking a folder out** removes its tracks from the library. Their ratings and play counts are kept, and come back if the folder does.

## Scans

New music shows up by itself, usually within a minute or two.

- **Every minute, Humpback looks at the folders** inside your music folders: not at the files, only at which folders have changed since it last read them. Those are read at once, and nothing else. It works for music on a network share too, where a folder can't be watched for changes.
- **A full scan** looks at every file, and reads those that are new or have changed. It's what finds a file changed where it is, such as tags written into it by another program, which doesn't show on its folder. The library has how often: every hour, every six hours or once a day.
- **Scan automatically** is each folder's own setting, for both.
- **Scan now** reads one folder, or all of them.
- A folder that isn't there (a disk that didn't mount, say) stops the scan before it reads anything, so its tracks aren't taken out of the library by mistake.
- A file that goes missing keeps what people have on it (rating, plays, skips), so it's all there if the file comes back.

## When new music arrives

Under **Actions on import**, on the Folders page, you choose what's done for artists and albums that are new since the last scan: finding logos, covers and lyrics. Each folder can be left out of it in its settings.

## Changing files

Humpback only reads your music until you say otherwise. **Allow changing files** is each folder's own switch, off for a new folder. With it on, the [music files](/explore/music-files/) features can write tags, lyrics, covers and renames into that folder, each previewed first and undoable from Tag history for 90 days. An album with a file in a read-only folder says so, and offers no editing.

## Artists' pictures

An `artist.jpg` in an artist's folder is their picture. **Write now**, under Pictures, saves the picture each artist is shown with as `artist.jpg` in their folder, for other players to find. Artists in read-only folders are skipped.

## Unknown files

**Settings → Common → Library → Unknown files** lists the files Humpback couldn't place: missing tags, or no MusicBrainz ID. They're listed by the folder they're in (with several music folders, each row says which), and can be identified by sound. See [Music files](/explore/music-files/).

## Plays and ratings

For this library they're Humpback's own.

- **A play** counts once a track is half heard, or four minutes in. A track left before that, after a couple of seconds, is a skip.
- **Each play says where it was heard**: the player ("Firefox · macOS", "Safari · iPhone", or the name of a Subsonic app), and the place, worked out on the server from the address. [History](/explore/history/)'s player, place and map filters cover them. Behind a reverse proxy this needs `FORWARDED_ALLOW_IPS` set.
- **A rating** is kept in Humpback, yours alone. Writing ratings into the files is a choice of its own.
