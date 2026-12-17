"""Plugins: sources other people describe, for Humpback to ask.

A plugin is one JSON file, a manifest (`manifest.Manifest`): which address to ask, with what
from the library put into it, and where the fields are in the JSON answer. Nothing of the
plugin's runs: Humpback fetches, only from the hosts the manifest names, then maps and checks
every field (`kinds`) before using it. A kind plugs into the place its built-in sources use:

- `gigs`: beside JamBase and Ticketmaster (humpback.live.refresh), asked for each followed
  artist, or once for everything near the person's place.
- `album_rating`: beside Discogs and CritiqueBrainz (humpback.album_ratings).

What a plugin finds stays on this server: it isn't passed on to other servers (their sharing
only takes the built-in sources by name). See private/plan-2026-12-17-plugins.md.
"""
