"""Other Humpback servers this one is paired with (humpback.federation)."""

from __future__ import annotations

import datetime as dt
from typing import Any

from sqlalchemy import (
    BigInteger,
    Date,
    Float,
    ForeignKey,
    Index,
    LargeBinary,
    PrimaryKeyConstraint,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from humpback.db.models.base import Base

__all__ = [
    "CensusHeard",
    "CensusRecord",
    "CensusVouch",
    "FriendCover",
    "FriendPicture",
    "FriendWord",
    "GigRecord",
    "MapRecord",
    "NetworkAlbumRating",
    "NetworkAnalysis",
    "NetworkAnalysisOffer",
    "NetworkDial",
    "NetworkFilled",
    "NetworkPopularity",
    "NetworkSeen",
    "NetworkText",
    "OpenClaim",
    "OpenPicture",
    "OpenProof",
    "OpenServer",
    "Peer",
    "PeerExchange",
    "PeerGrant",
    "PeerInvite",
    "PeerLibrary",
    "PeerNonce",
    "PeerShare",
    "Said",
    "SharedItem",
]


class Peer(Base):
    """A server this one is paired with: its key is what its requests are checked against,
    and deleting the row is revoking it."""

    __tablename__ = "peers"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    address: Mapped[str] = mapped_column(Text)  # where it's reached, as it gave it
    key_id: Mapped[str] = mapped_column(String(32), unique=True)
    public_key: Mapped[str] = mapped_column(String(64))  # base64, 32 bytes
    invited: Mapped[bool] = mapped_column(default=False)  # we made the link (else: we used theirs)
    requests_per_hour: Mapped[int] = mapped_column(default=600, server_default="600")
    # What each of its people may stream from here in a day, in megabytes (0: nothing).
    stream_mb_per_day: Mapped[int] = mapped_column(default=2000, server_default="2000")
    # It may see the names this server's people sign in with, to share its library with
    # them by picking (off until an admin turns it on). Asking whether a name is here it
    # always may.
    shows_people: Mapped[bool] = mapped_column(default=False, server_default="false")
    # What it has on offer for this server, kind by kind (humpback.federation.friends_offer):
    # a number, or None for a kind it doesn't give; asked every hour.
    offer: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    offer_at: Mapped[dt.datetime | None]
    created_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())
    key_changed_at: Mapped[dt.datetime | None]
    last_heard_at: Mapped[dt.datetime | None]  # a signed request of theirs
    last_reached_at: Mapped[dt.datetime | None]  # a request of ours they answered
    # How quickly it answers our (small) requests: a running average, in milliseconds.
    reply_ms: Mapped[int | None]
    # It said it was busy (or its limit for us was reached): not asked again before this,
    # but for what someone here is waiting for.
    busy_until: Mapped[dt.datetime | None]


class PeerExchange(Base):
    """What a paired server and this one give each other beyond metadata, kind by kind
    (humpback.federation.friends): whether this server takes it from that one (off until
    an admin turns it on) and gives it to that one (on until an admin turns it off), what
    that server's summary of it says, and how what it gave has checked out here."""

    __tablename__ = "peer_exchanges"

    peer_id: Mapped[int] = mapped_column(
        ForeignKey("peers.id", ondelete="CASCADE"), primary_key=True
    )
    kind: Mapped[str] = mapped_column(String(20), primary_key=True)  # humpback.federation.friends
    take: Mapped[bool] = mapped_column(default=False, server_default="false")
    give: Mapped[bool] = mapped_column(default=True, server_default="true")
    # Its summary (a Bloom filter over what it has to give), as last fetched, and what else
    # the summary said (for the analysis: its version and models, and how many recordings).
    summary_version: Mapped[str | None] = mapped_column(String(64))
    summary: Mapped[bytes | None] = mapped_column(LargeBinary)
    summary_hashes: Mapped[int] = mapped_column(default=0, server_default="0")
    said: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")
    # {bucket: when all it had of it was last asked for}.
    asked: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")
    taken: Mapped[int] = mapped_column(default=0, server_default="0")
    taken_at: Mapped[dt.datetime | None]
    # What it gave, held up against what this server found itself (for the analysis: once
    # its own analyser heard the track): `checked` judged, `mismatches` found wrong.
    checked: Mapped[int] = mapped_column(default=0, server_default="0")
    mismatches: Mapped[int] = mapped_column(default=0, server_default="0")
    evidence: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, server_default="[]")
    # Set when too much it gave was wrong: nothing more is taken until an admin turns it on
    # again, and what it gave is taken out.
    stopped_at: Mapped[dt.datetime | None]
    problem: Mapped[str | None] = mapped_column(Text)
    # The last time taking it went through, and what was still to be asked for then (what
    # this library has a use for that its summary may hold, not asked for lately): 0 when
    # all of it was.
    looked_at: Mapped[dt.datetime | None]
    to_ask: Mapped[int | None]


class PeerInvite(Base):
    """A link another server pairs with: good once, for a week. Only its token's hash."""

    __tablename__ = "peer_invites"

    id: Mapped[int] = mapped_column(primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    note: Mapped[str | None] = mapped_column(String(120))
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())
    expires_at: Mapped[dt.datetime]


class PeerNonce(Base):
    """A signature's nonce, seen: the same signed request isn't believed twice. Kept for as
    long as a signature's time is accepted."""

    __tablename__ = "peer_nonces"
    __table_args__ = (
        PrimaryKeyConstraint("peer_id", "nonce"),
        Index("ix_peer_nonces_seen", "seen_at"),
    )

    peer_id: Mapped[int] = mapped_column(ForeignKey("peers.id", ondelete="CASCADE"))
    nonce: Mapped[str] = mapped_column(String(64))
    seen_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())


class NetworkSeen(Base):
    """A signed request of the open network, answered: the SHA-256 of its signature, so the
    same request isn't answered twice. Nothing of the asker is kept (the signature is new
    with each request). Kept for as long as a signature's time is accepted."""

    __tablename__ = "network_seen"
    __table_args__ = (Index("ix_network_seen_at", "seen_at"),)

    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    seen_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())


class PeerGrant(Base):
    """Something a person at a paired server may do here ("joakim" there may "stream"),
    until it's taken away. Not an account: they're believed because their server signs."""

    __tablename__ = "peer_grants"
    __table_args__ = (UniqueConstraint("peer_id", "person", "what"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    peer_id: Mapped[int] = mapped_column(ForeignKey("peers.id", ondelete="CASCADE"), index=True)
    person: Mapped[str] = mapped_column(String(255))  # their name at their server
    what: Mapped[str] = mapped_column(String(32))
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())
    # What they've been sent of the music: in all, and on `bytes_day` (UTC) for the day's
    # allowance (as share links count theirs: in the database, so web processes count together).
    bytes_sent: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    bytes_day: Mapped[dt.date | None] = mapped_column(Date)
    bytes_today: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    tracks_sent: Mapped[int] = mapped_column(default=0, server_default="0")
    last_used_at: Mapped[dt.datetime | None]


class PeerLibrary(Base):
    """A paired server's library, as far as this server has a copy of its catalogue
    (humpback.federation.shared): kept while one of our people has it shared with them."""

    __tablename__ = "peer_libraries"

    peer_id: Mapped[int] = mapped_column(
        ForeignKey("peers.id", ondelete="CASCADE"), primary_key=True
    )
    name: Mapped[str] = mapped_column(String(255))
    # What the other server calls the state of its library; the same again: nothing to fetch.
    version: Mapped[str | None] = mapped_column(String(64))
    synced_version: Mapped[str | None] = mapped_column(String(64))
    synced_at: Mapped[dt.datetime | None]
    checked_at: Mapped[dt.datetime | None]
    artists: Mapped[int] = mapped_column(default=0, server_default="0")
    albums: Mapped[int] = mapped_column(default=0, server_default="0")
    tracks: Mapped[int] = mapped_column(default=0, server_default="0")
    # Tracks of theirs left out because this server has them itself.
    doubles: Mapped[int] = mapped_column(default=0, server_default="0")
    problem: Mapped[str | None] = mapped_column(Text)
    # Tracks of theirs whose sound analysis is here too (humpback.federation.analysis), and
    # why none is, when that's for a reason worth telling.
    analysed: Mapped[int] = mapped_column(default=0, server_default="0")
    analysis_note: Mapped[str | None] = mapped_column(Text)


class PeerShare(Base):
    """A paired server's library, shared with one of our people: offered (its admin named
    them), then accepted by them. Gone when either side ends it."""

    __tablename__ = "peer_shares"
    __table_args__ = (UniqueConstraint("peer_id", "user_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    peer_id: Mapped[int] = mapped_column(ForeignKey("peers.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    offered_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())
    accepted_at: Mapped[dt.datetime | None]


class SharedItem(Base):
    """An artist, album or track of our library that a paired server has (by the key it has
    there). A track with no file of our own is played from one of these."""

    __tablename__ = "shared_items"
    __table_args__ = (
        PrimaryKeyConstraint("library_id", "item_key", "peer_id"),
        Index("ix_shared_items_peer", "peer_id", "kind"),
    )

    library_id: Mapped[int] = mapped_column(ForeignKey("libraries.id", ondelete="CASCADE"))
    item_key: Mapped[int] = mapped_column(BigInteger)
    peer_id: Mapped[int] = mapped_column(ForeignKey("peers.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(8))  # artist | album | track
    remote_key: Mapped[int] = mapped_column(BigInteger)
    suffix: Mapped[str | None] = mapped_column(String(8))  # a track's kind of file: flac, mp3…
    seen_at: Mapped[dt.datetime]


class OpenServer(Base):
    """A server of the open network this one knows of: not paired with, never given a
    library, and believed about nothing. Its key is what's known of it for certain; its
    address is where it was last found with that key. `neighbour`: one of the few this
    server compares notes with in its rounds (humpback.federation.open_network)."""

    __tablename__ = "open_servers"

    key_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    public_key: Mapped[str] = mapped_column(String(64))
    address: Mapped[str] = mapped_column(Text)  # https://…, or a buoy address: buoy://…
    name: Mapped[str] = mapped_column(String(120))
    neighbour: Mapped[bool] = mapped_column(default=False, server_default="false")
    # Reached through a buoy: the network it connects from, as the buoy tells it apart (a
    # group, never its address): for telling whether servers are unrelated.
    buoy_group: Mapped[str | None] = mapped_column(String(64))
    # The neighbour that told of it (its key id); None: an admin gave its address, or it's a
    # paired server that takes part.
    told_by: Mapped[str | None] = mapped_column(String(32))
    added_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())
    last_reached_at: Mapped[dt.datetime | None]
    silent: Mapped[int] = mapped_column(default=0, server_default="0")  # asks unanswered in a row
    busy_until: Mapped[dt.datetime | None]
    # Earned trust (humpback.federation.standing). `taken`: its answers kept, ever.
    # `checked` and `mismatches`: those judged by what the source said, and those that
    # didn't match. `ok_since`: when the first matched. `asked`: {bucket: when it was last
    # asked for}. `check_day`, `checks_that_day`: the source is asked about only a few a day.
    taken: Mapped[int] = mapped_column(default=0, server_default="0")
    checked: Mapped[int] = mapped_column(default=0, server_default="0")
    mismatches: Mapped[int] = mapped_column(default=0, server_default="0")
    near: Mapped[int] = mapped_column(default=0, server_default="0")  # off by a spelling
    ok_since: Mapped[dt.datetime | None]
    check_day: Mapped[dt.date | None]
    checks_that_day: Mapped[int] = mapped_column(default=0, server_default="0")
    asked: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")
    # [{key, said, found, pack, at}]: its answers that didn't match the source (the latest).
    evidence: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, server_default="[]")
    # Set when too many didn't match: no neighbour, asked nothing, answered nothing.
    stopped_at: Mapped[dt.datetime | None]
    problem: Mapped[str | None] = mapped_column(Text)
    # How it sees this server, as it last said when met (`you`; "stopped" when it answered
    # 403): humpback.federation.open_network.
    sees_us: Mapped[str | None] = mapped_column(String(20))
    sees_us_at: Mapped[dt.datetime | None]
    # Set when this server's admin blocked it: stopped as above, but by choice, so it can
    # be unblocked (humpback.federation.open_network.block).
    blocked_at: Mapped[dt.datetime | None]


class NetworkAnalysis(Base):
    """A track whose sound analysis a server of the open network gave (matched by the
    MusicBrainz recording), until this server's own analyser has heard the track: who gave
    it and which audio of theirs it was of (humpback.federation.open_analysis). The numbers
    are in DATA_DIR/sonic/network.db, the rest in the track's `track_analyses` row."""

    __tablename__ = "network_analyses"

    library_id: Mapped[int] = mapped_column(
        ForeignKey("libraries.id", ondelete="CASCADE"), primary_key=True
    )
    item_key: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    key_id: Mapped[str] = mapped_column(String(32), index=True)  # the server that gave it
    audio_id: Mapped[str] = mapped_column(Text)
    got_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())


class NetworkAnalysisOffer(Base):
    """What one server of the open network gave as a track's sound analysis, before it's
    believed: with an analysis of our own to check against later, the first is; with
    none, only once servers on several unrelated networks gave numbers alike
    (humpback.federation.open_analysis.agree). The numbers are in DATA_DIR/sonic/network.db
    under the giver's key and the audio id."""

    __tablename__ = "network_analysis_offers"

    library_id: Mapped[int] = mapped_column(
        ForeignKey("libraries.id", ondelete="CASCADE"), primary_key=True
    )
    item_key: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    key_id: Mapped[str] = mapped_column(String(32), primary_key=True, index=True)
    audio_id: Mapped[str] = mapped_column(Text)
    measures: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    styles: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    got_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())


class Said(Base):
    """What a server of the open network with standing here says about an artist or an
    album that no source can be asked about: its similar artists, its styles, its moods
    (humpback.federation.said). Used only where several such servers say the same."""

    __tablename__ = "said"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)  # similar/<mbid>, …
    server: Mapped[str] = mapped_column(
        ForeignKey("open_servers.key_id", ondelete="CASCADE"), primary_key=True, index=True
    )
    value: Mapped[list[Any]] = mapped_column(JSONB)  # names, in the server's order
    got_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())


class NetworkText(Base):
    """What a server of the open network with standing here lists of a text about an
    artist or album (humpback.federation.texts): the page's revision and a hash of the
    text, not the text. Texts are taken only where several such servers list the same."""

    __tablename__ = "network_texts"

    key: Mapped[str] = mapped_column(String(80), primary_key=True)  # artist/<mbid>, album/…
    source: Mapped[str] = mapped_column(String(24), primary_key=True)
    server: Mapped[str] = mapped_column(
        ForeignKey("open_servers.key_id", ondelete="CASCADE"), primary_key=True, index=True
    )
    language: Mapped[str] = mapped_column(String(12))
    revision: Mapped[str] = mapped_column(String(40))
    sha256: Mapped[str] = mapped_column(String(64))
    length: Mapped[int]
    got_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())


class NetworkPopularity(Base):
    """How popular a server of the open network with standing here says a recording is, by a
    source (humpback.federation.popularity.SOURCES). Used only where several such servers say
    about the same."""

    __tablename__ = "network_popularity"

    mbid: Mapped[str] = mapped_column(String(36), primary_key=True)
    server: Mapped[str] = mapped_column(
        ForeignKey("open_servers.key_id", ondelete="CASCADE"), primary_key=True, index=True
    )
    source: Mapped[str] = mapped_column(
        String(16), primary_key=True, server_default="popularity"
    )  # popularity | listenbrainz
    value: Mapped[int] = mapped_column(BigInteger)
    got_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())


class NetworkAlbumRating(Base):
    """How a server of the open network with standing here says a source rates an album
    (humpback.federation.album_ratings). Used only where several such servers say about
    the same."""

    __tablename__ = "network_album_ratings"

    mbid: Mapped[str] = mapped_column(String(36), primary_key=True)
    source: Mapped[str] = mapped_column(String(24), primary_key=True)
    server: Mapped[str] = mapped_column(
        ForeignKey("open_servers.key_id", ondelete="CASCADE"), primary_key=True, index=True
    )
    rating: Mapped[float] = mapped_column(Float)
    votes: Mapped[int]
    url: Mapped[str | None] = mapped_column(Text)
    got_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())


class NetworkDial(Base):
    """The direction a server of the open network with standing here says its listeners
    taught one of the dials everyone has, in one model's numbers (CLAP's): a unit vector
    (humpback.federation.open_dials). Used only where several such servers point about the
    same way."""

    __tablename__ = "network_dials"

    dial: Mapped[str] = mapped_column(String(16), primary_key=True)
    model: Mapped[str] = mapped_column(String(200), primary_key=True)
    server: Mapped[str] = mapped_column(
        ForeignKey("open_servers.key_id", ondelete="CASCADE"), primary_key=True, index=True
    )
    answers: Mapped[int]
    agreement: Mapped[float] = mapped_column(Float)
    direction: Mapped[list[float]] = mapped_column(JSONB)
    got_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())


class NetworkFilled(Base):
    """An artist or album here whose similar artists, styles or moods are what servers of
    the open network agreed on (humpback.federation.said), or a track whose popularity is
    (humpback.federation.popularity): kept up as that changes, and never given out as this
    server's own word."""

    __tablename__ = "network_filled"

    library_id: Mapped[int] = mapped_column(
        ForeignKey("libraries.id", ondelete="CASCADE"), primary_key=True
    )
    item_key: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    kind: Mapped[str] = mapped_column(
        String(16), primary_key=True
    )  # similar | styles | moods | popularity | listenbrainz
    filled_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())
    # Who it's filled by: None, the open network's agreement; a paired server's
    # (humpback.federation.friends.giver), taken out with what that server gave.
    given_by: Mapped[str | None] = mapped_column(String(32), index=True)


class FriendWord(Base):
    """What a paired server says about something no source can be asked about
    (humpback.federation.friends_words): for a key (`similar/<mbid>`, `styles/…`,
    `moods/…`, `popularity/<mbid>`), its value as it last said it. Goes with the pairing."""

    __tablename__ = "friend_words"

    peer_id: Mapped[int] = mapped_column(
        ForeignKey("peers.id", ondelete="CASCADE"), primary_key=True
    )
    key: Mapped[str] = mapped_column(String(120), primary_key=True, index=True)
    value: Mapped[Any] = mapped_column(JSONB)
    got_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())


class FriendPicture(Base):
    """Which of fanart.tv's pictures a paired server's people chose for an artist
    (humpback.federation.friends_pictures): its header picture (with the part that showed)
    and its logo, by id, as it last said it. Counted with the others for what's popular
    (`artist_picture_counts`). Goes with the pairing."""

    __tablename__ = "friend_pictures"

    peer_id: Mapped[int] = mapped_column(
        ForeignKey("peers.id", ondelete="CASCADE"), primary_key=True
    )
    mbid: Mapped[str] = mapped_column(String(36), primary_key=True, index=True)
    value: Mapped[Any] = mapped_column(JSONB, nullable=True)
    got_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())


class FriendCover(Base):
    """An album cover a paired server chose from a source (humpback.federation.friends_artwork),
    by the album's MusicBrainz ID: the picture's id there (the SHA-1 it's kept under), its size,
    and where it came from. The picture itself is fetched when it's used: for an album with no
    cover here, or when someone picks it on Album covers. Goes with the pairing."""

    __tablename__ = "friend_covers"

    peer_id: Mapped[int] = mapped_column(
        ForeignKey("peers.id", ondelete="CASCADE"), primary_key=True
    )
    mbid: Mapped[str] = mapped_column(String(36), primary_key=True, index=True)
    picture: Mapped[str] = mapped_column(String(40))
    width: Mapped[int]
    height: Mapped[int]
    source: Mapped[str] = mapped_column(String(32))
    got_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())


class OpenPicture(Base):
    """Which of fanart.tv's pictures the people of a server of the open network, with
    standing here, chose for an artist (humpback.federation.open_pictures): counted with
    the others for what's popular (`artist_picture_counts`)."""

    __tablename__ = "open_pictures"

    mbid: Mapped[str] = mapped_column(String(36), primary_key=True)
    server: Mapped[str] = mapped_column(
        ForeignKey("open_servers.key_id", ondelete="CASCADE"), primary_key=True, index=True
    )
    value: Mapped[Any] = mapped_column(JSONB, nullable=True)
    got_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())


class CensusRecord(Base):
    """What a server of the open network this one has met says of itself, as it signed it:
    counts, and sketches of what its library holds (humpback.federation.census)."""

    __tablename__ = "census_records"

    key_id: Mapped[str] = mapped_column(
        ForeignKey("open_servers.key_id", ondelete="CASCADE"), primary_key=True
    )
    body: Mapped[str] = mapped_column(Text)
    signature: Mapped[str] = mapped_column(Text)
    made_at: Mapped[dt.datetime]
    received_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())


class OpenProof(Base):
    """Proof that a server of the open network lies: two packs it signed that give different
    answers to one lookup of the source (the same key, the same `fetched`). Both packs are
    kept (`ClaimPack`, flagged), so the proof can be passed on and checked by anyone
    (humpback.federation.proofs)."""

    __tablename__ = "open_proofs"
    __table_args__ = (UniqueConstraint("maker", "key", name="uq_open_proofs"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    maker: Mapped[str] = mapped_column(
        ForeignKey("open_servers.key_id", ondelete="CASCADE"), index=True
    )
    key: Mapped[str] = mapped_column(String(60))
    pack_a: Mapped[str] = mapped_column(String(64))
    pack_b: Mapped[str] = mapped_column(String(64))
    found_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())
    # The server that told of it (None: found here).
    heard_from: Mapped[str | None] = mapped_column(String(32))


class CensusHeard(Base):
    """The record of a server this one has never met, passed on by a neighbour with standing
    here: signed with the key it carries (humpback.federation.census). It's counted once
    enough servers with standing here vouch for it (`CensusVouch`)."""

    __tablename__ = "census_heard"

    key_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    body: Mapped[str] = mapped_column(Text)
    signature: Mapped[str] = mapped_column(Text)
    made_at: Mapped[dt.datetime]
    received_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())


class CensusVouch(Base):
    """A server with standing here passed on a server's census record: it says that server
    has standing with it. Kept for when it was last seen doing so."""

    __tablename__ = "census_vouches"

    key_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    by: Mapped[str] = mapped_column(
        ForeignKey("open_servers.key_id", ondelete="CASCADE"), primary_key=True, index=True
    )
    seen_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())


class GigRecord(Base):
    """The gigs the people of a server of the open network chose to share, as that server
    signed them (humpback.federation.gigs)."""

    __tablename__ = "gig_records"

    key_id: Mapped[str] = mapped_column(
        ForeignKey("open_servers.key_id", ondelete="CASCADE"), primary_key=True
    )
    body: Mapped[str] = mapped_column(Text)
    signature: Mapped[str] = mapped_column(Text)
    made_at: Mapped[dt.datetime]
    received_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())


class MapRecord(Base):
    """The shape of a library, as a server of the open network signed it: what share of its
    albums falls in each cell of the network's map (humpback.federation.world_map)."""

    __tablename__ = "map_records"

    key_id: Mapped[str] = mapped_column(
        ForeignKey("open_servers.key_id", ondelete="CASCADE"), primary_key=True
    )
    body: Mapped[str] = mapped_column(Text)
    signature: Mapped[str] = mapped_column(Text)
    made_at: Mapped[dt.datetime] = mapped_column(index=True)
    received_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())


class OpenClaim(Base):
    """An answer of the source's as a server of the open network gave it, to something this
    server would otherwise ask the source. Kept apart, used by nothing, until the source's
    own answer judges it (humpback.federation.standing)."""

    __tablename__ = "open_claims"
    __table_args__ = (
        UniqueConstraint("key", "server", name="uq_open_claims"),
        Index("ix_open_claims_server", "server"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    key: Mapped[str] = mapped_column(String(60))
    server: Mapped[str] = mapped_column(ForeignKey("open_servers.key_id", ondelete="CASCADE"))
    value: Mapped[dict[str, Any]] = mapped_column(JSONB)
    fetched_at: Mapped[dt.datetime]
    pack: Mapped[str] = mapped_column(String(64))
    got_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())  # this value, first
    # A server with standing said its own check of this answer didn't match: it counts for
    # nothing until this server has asked the source itself, which it does first.
    doubted_at: Mapped[dt.datetime | None]
