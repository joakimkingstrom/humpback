---
title: Metadata, your way
description: Genres, dates, labels, release types, countries, band members and cover originals from MusicBrainz and friends' servers, field by field as you choose.
---

A library of Humpback's own starts from your files' tags and nothing else. What's known elsewhere can be added on top, and you decide how far that goes, field by field. **Your music files aren't changed by any of this**: it's what Humpback shows.

It's in **Settings → Common → humpback.network → Metadata** (admins).

## Where it comes from

- **This server's own lookups**: MusicBrainz, for albums whose files have a MusicBrainz release ID, a few hundred an hour. And [cover lookups](#whose-track-a-cover-is).
- **Friends' servers** you're [paired with](/friends/metadata/), if you choose to take theirs: each thing then only has to be looked up once between you.

## The fields

| Field | What it is |
| --- | --- |
| Genres | An album's genres |
| Release dates | When an album first came out |
| Labels | The label an album is on |
| Release types | Album, EP, single, live, compilation… |
| Original artist | Whose track a cover is |
| Countries | Where an artist is from |
| Band members | Who's in a band, and when |
| Titles | An album's title and its tracks' titles |

## The rules

For each field, and separately for this server's lookups and for friends' servers:

- **Never** leaves the field as your tags have it.
- **Fill blanks** adds only where the tags say nothing.
- **Suggest** offers a change for you to accept or refuse.
- **Replace** keeps the field in step with the source.

Three starting points set them all at once:

- **Add to my tags, don't change them** (the default): lookups fill blanks.
- **Leave my tags alone**: suggestions only.
- **Keep everything up to date**.

Two things hold whatever you pick:

- **Titles are only ever suggested**, a whole album at a time. Nothing renames your music by itself.
- **A friend's server starts one step more careful** than your own lookups: suggested where yours fill blanks, filling blanks where yours replace.

Countries and band members aren't in tags at all, so for them it's use or don't (and, from a friend's server, suggest).

## Suggestions

Suggestions wait on the same page, by field, each saying whether it adds something or changes something, and who it came from. Accept or refuse them one at a time or many at once. An accepted one stays, even if you change the rule later; a refused one isn't offered again unless what's offered changes.

## Whose track a cover is

"Original artist" comes from two places: the "original artist" tag in the file, and what **Cover songs** found (Settings → Common → Services), which asks SecondHandSongs and MusicBrainz whether a track is a cover and of whose. The rule decides which is shown: with Fill blanks a lookup is used where the tag is empty, with Replace it wins over the tag.

A cover you've marked by hand is your own word, whatever the rule.

The original artist is kept as a name and, where it's known, as their MusicBrainz ID too. Writing covers' original artists into your files (a choice of its own, under [Music files](/explore/music-files/)) writes both: the name in the "original artist" tag, and the ID beside it in a tag of its own, "MusicBrainz Original Artist Id". A file that has both is read the same way.

## Changing your mind

Changing a rule puts the library together again from the tags with the new rules on top: nothing was written anywhere, so nothing has to be undone.
