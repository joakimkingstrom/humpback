---
title: Metadata between servers
description: What one server looked up, the other needn't. With checks, and a way to take it all out again.
---

Paired servers can pass on what they've looked up at sources like MusicBrainz, so each thing is asked once between you: a release's kind, date, label, genres and titles, an artist's country, a band's members, and whose track a cover is.

Today what's passed on comes from MusicBrainz. It works the same for any source a server looks things up at, so others (LRCLIB for lyrics, SecondHandSongs for covers) can follow.

## Giving

A paired server can always ask yours for what yours looked up itself. Yours only ever passes on what it fetched from the source, never what another server gave it: whoever vouches for an answer is always the server that asked.

## Taking

Taking is a switch for each pairing, **off until an admin turns it on**: **Settings → Common → humpback.network → Metadata**.

With it on, your server asks that friend first for what it would otherwise ask the source. What comes is used by [your rules](/music/metadata/) for friends' servers, which start one step more careful than for your own lookups: mostly as suggestions.

## Checks

Your server doesn't take a friend's word blindly.

- **Everything is read strictly**: only the kinds of answer it knows, in the shape and size they should have. One thing wrong and the whole batch is refused.
- **About one answer in a hundred is asked of the source as well**, and a server's first answer always is. One that doesn't match may be an honest edit at the source since, so it's noted, and ten more of that server's answers are checked.
- **Slightly off isn't a mismatch, and isn't right either.** A title, artist or label that differs only by case, accents, punctuation or spaces (a missing apostrophe or umlaut), by a letter in a text of some length (a typo), or a date that's less exact (1997 for 1997-05-21) is counted as *slightly off*. The source's own answer is used instead, and it's shown on the page, but it never counts towards stopping a server.
- **When mismatches keep coming, the server is stopped**: nothing more is taken from it until an admin turns it on again. The page shows what it said beside what the source says, and you decide whether what it gave stays.
- **Check everything** asks the source about all of a server's answers in the background, so nobody has to go through them by eye.

Every batch is signed by the server that looked it up, and the ones with mismatches are kept as evidence.

## From a friend's friends

A paired server also gives what it took from servers you aren't paired with, once it has had it for a while: thirty days, unless you change it under **Sharing**. Those days are the time its own checks had to catch a wrong answer.

- The batch is still signed by the server that asked the source, so who vouches for an answer is never in doubt, however many servers it passed through.
- Your friend's server signs for how long it has had it.
- From then on it counts as your friend's own: the same rules, the same checks, and a wrong answer counts against the server that passed it on.
- Set the days to 0 to take only what a paired server looked up itself. What was passed on is then taken out.

## Whose track a cover is

Between servers this goes by MusicBrainz ID, never by name alone: the answer is about one recording, and names the original artist by ID. A check asks the source whether that recording is a cover of that song, and whether the artist named has recorded the song as their own. Your server asks friends about the recordings in your library it has no answer for, which needs the recording's MusicBrainz ID in the file's tags (Picard writes it).

A friend's answer is only used where your server has none of its own.

## Taking it all out

Every answer is kept with the server it came from. Turning taking off for a pairing, or ending the pairing, takes out everything that server gave; your server then asks the source itself.
