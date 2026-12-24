"""Plugins: sources other people describe, for Humpback to ask.

A plugin is one JSON file, a manifest (`manifest.Manifest`): which address to ask, with what
from the library put into it, and where the fields are in the JSON answer. Nothing of the
plugin's runs: Humpback fetches, only from the hosts the manifest names, then maps and checks
every field (`kinds`) before using it. A kind plugs into the place its built-in sources use:

- `gigs`: beside JamBase and Ticketmaster (humpback.live.refresh), asked for each followed
  artist, or once for everything near the person's place.
- `album_rating`: beside Discogs and CritiqueBrainz (humpback.album_ratings).
- `lyrics`: after LRCLIB (humpback.tags.lyrics.look_up), asked for a track it has none for;
  the row keeps the plugin as its source, and the player shows the plugin's attribution.
- `text`: after the built-in places (humpback.about), for an artist or an album; shown in
  About while the plugin is on. Lines are kept, HTML is refused.
- `news`: one more of the server's news feeds (humpback.news), asked every hour with them, for
  the last two weeks' stories. Not one of the feeds admins choose: it's on while the plugin is.
- `picture`: album covers, or artists' header pictures or logos (`answer.pictures`), a tab of
  their own where those are chosen (humpback.plugins.pictures), asked when it's opened. Only
  pictures on the plugin's own hosts, over https, are offered.

Removing a plugin forgets what it found (its lyrics, texts, and stories), so those are asked
for again. A picture chosen from one stays: it's the library's then.

What a plugin finds stays on this server: it isn't passed on to other servers (their sharing
only takes the built-in sources by name). See private/plan-2026-12-17-plugins.md.
"""
