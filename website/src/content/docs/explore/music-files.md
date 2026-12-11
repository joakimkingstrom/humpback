---
title: Music files
description: Tags, lyrics, renames and duplicates, previewed and undoable.
---

For server owners, with the music folder mounted on the worker (`MUSIC_MOUNT`). Turned on in **Settings → Common → Library → Folders**.

- **Tags**: scan your files' tags and see them on album pages next to Plex's metadata, differences highlighted. Edit them, write Plex's metadata (and your ratings) into the files for the whole library or an artist, or pick an album's release on MusicBrainz (as in Picard) and write its tags and IDs.
- **Identify by sound**: files with missing tags recognised by how they sound (AcoustID).
- **Rename**: files renamed and moved into folders from a template, with a dry run first.
- **Lyrics**: looked up on LRCLIB and written next to each track (`.lrc` synced, `.txt` plain, which Plexamp shows), as a Lyricsfile, or into its tags.
- **Covers**: which tracks are covers, and whose track they are (SecondHandSongs, MusicBrainz), written into the files if you like.
- **Duplicates**: the same recording kept more than once (compared by sound), the copies moved out of the library.
- **Artwork in the files**: embed the folder's cover in every track, or save a `cover.jpg`.

Every change is previewed first, recorded in **Tag history**, and can be undone for 90 days.

:::caution[Undo lasts 90 days]
Tag history keeps what each file held before and after an edit, so the edit can be undone. That record is removed 90 days after the edit was written. Your files aren't touched when it goes, but the edit can no longer be undone from Humpback. Keep your own backup of your music files.
:::
