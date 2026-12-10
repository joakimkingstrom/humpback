"""The Subsonic API (with the OpenSubsonic additions), so that other people's apps can play
a library of Humpback's own: Symfonium, Feishin, Substreamer and the many like them.

It's at /rest, where those apps look for it. The answers are put together here:
`respond` writes them as JSON or XML in the envelope the protocol asks for, `shapes` reads
the library as the artists, albums and songs it describes, and the methods themselves are in
humpback.api.routes.subsonic. Signing in is with a password made for the app
(humpback.app_passwords).

An item's id says what it is: "ar-12" an artist, "al-12" an album, "tr-12" a track, "pl-12"
a playlist (the number is its key in the library). Subsonic has stars (a heart) and ratings
of one to five; Humpback has ratings out of ten and no heart. So a rating here is half
Humpback's, and a star is five stars: starring something rates it five, and taking the star
away clears that rating.
"""

from __future__ import annotations

API_VERSION = "1.16.1"
SERVER = "humpback"
