"""Other servers this one is paired with (Settings → humpback.network, admins)."""

from __future__ import annotations

import datetime as dt
from typing import Literal

from pydantic import BaseModel, Field


class PeerExchangeOut(BaseModel):
    """One kind a paired server and this one give each other (humpback.federation.friends)."""

    kind: Literal[
        "analysis", "said", "texts", "dials", "gigs", "figures", "pictures", "artwork"
    ] = Field(
        description="analysis: the sound analysis; said: similar artists, styles, moods and "
        "popularity; texts: biographies, reviews and albums' ratings; dials: what listeners "
        "taught the dials; gigs: the gigs people share; figures: the network's figures and "
        "its map; pictures: artists' header pictures and logos chosen from fanart.tv; "
        "artwork: album covers chosen from a source."
    )
    take: bool = Field(description="This server takes it from that one (off until turned on).")
    give: bool = Field(description="This server gives it to that one (on until turned off).")
    offered: int = Field(description="How much that server's summary says it has to give.")
    held: int = Field(description="How much of what it gave is in use here now.")
    taken_at: dt.datetime | None
    checked: int = Field(description="What it gave, held up against what this server found.")
    mismatches: int
    stopped_at: dt.datetime | None = Field(
        description="Too much of what it gave was wrong: it was taken out, and nothing more "
        "is taken until an admin turns it on again."
    )
    problem: str | None
    looked_at: dt.datetime | None = Field(
        default=None, description="The last time taking it went through (None: not yet)."
    )
    to_ask: int | None = Field(
        default=None,
        description="What was still to be asked for then: what this library has a use for "
        "that its summary may hold, not asked for lately (0: all of it was).",
    )


class PeerExchangeIn(BaseModel):
    take: bool | None = None
    give: bool | None = None


class PeerOut(BaseModel):
    id: int
    name: str
    address: str
    key_id: str
    invited: bool = Field(description="It used a link made here (else: this one used its link).")
    requests_per_hour: int
    stream_mb_per_day: int = Field(
        description="What each of its people may be sent of this server's music in a day, in MB."
    )
    shows_people: bool = Field(
        default=False,
        description="It may see the names this server's people sign in with (to share its "
        "library with them by picking).",
    )
    offer: dict[str, int | None] | None = Field(
        default=None,
        description="What it has on offer for this server, by kind (as `exchange` names "
        "them): recordings analysed, artists with similar artists, texts and ratings, dials, "
        "upcoming gigs, figures and shape (0 to 2), artists' pictures. None for a kind it "
        "doesn't give; null as a whole: not known yet.",
    )
    created_at: dt.datetime
    key_changed_at: dt.datetime | None
    last_heard_at: dt.datetime | None = Field(description="Its last signed request here.")
    last_reached_at: dt.datetime | None = Field(description="Our last request it answered.")
    reply_ms: int | None = Field(
        default=None,
        description="How quickly it answers this server's requests lately, in milliseconds.",
    )
    busy_until: dt.datetime | None = Field(
        default=None,
        description="It said it was busy: this server leaves it alone until then, but for "
        "what someone is waiting for (playing a track, saying hello).",
    )
    exchange: list[PeerExchangeOut] = Field(
        default_factory=list, description="What the two servers give each other, kind by kind."
    )


class PeerInviteOut(BaseModel):
    id: int
    note: str | None
    created_at: dt.datetime
    expires_at: dt.datetime
    link: str | None = Field(default=None, description="Only when it's just been made.")


class PeerInviteIn(BaseModel):
    note: str | None = Field(default=None, max_length=120, description="Who it's for.")


class PairIn(BaseModel):
    link: str = Field(min_length=10, max_length=1000, description="The other server's link.")


class PeerChange(BaseModel):
    requests_per_hour: int | None = Field(
        default=None, ge=0, le=100_000, description="0: nothing is answered."
    )
    stream_mb_per_day: int | None = Field(
        default=None, ge=0, le=1_000_000, description="0: no music is sent."
    )
    shows_people: bool | None = Field(
        default=None, description="Let it see the names this server's people sign in with."
    )


class FederationOut(BaseModel):
    """This server among others: what it's called, where, its key, and who it knows."""

    name: str
    address: str
    key_id: str
    reachable: bool = Field(
        description="The address is https: other servers can use a link made here."
    )
    peers: list[PeerOut]
    invites: list[PeerInviteOut]
    shared_with: int = Field(
        description="People, at all paired servers, the library is shared with."
    )
    most_people: int = Field(description="The most it can be shared with.")
    has_library: bool = Field(description="There's a library of this server's own to share.")


class PeerPeopleOut(BaseModel):
    """The names a paired server's people sign in with there, when it shows them."""

    listed: bool = Field(description="It shows them (else: the names have to be typed).")
    people: list[str]


class ServerNameIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class HelloOut(BaseModel):
    ok: bool
    detail: str = Field(description="What the other server said, or why it couldn't be asked.")


class KeyChangeOut(BaseModel):
    key_id: str
    told: list[str] = Field(description="Paired servers that took the new key.")
    missed: list[str] = Field(
        description="Those that couldn't be told: they catch up when they next check."
    )


class PeerGrantIn(BaseModel):
    person: str = Field(
        min_length=1,
        max_length=255,
        pattern=r"^[^\s@\"\\]+$",
        description="Their name at their own server (what they sign in with there).",
    )


class PeerGrantOut(PeerGrantIn):
    """One person at a paired server the library is shared with, and what they've used."""

    id: int
    what: str
    created_at: dt.datetime
    bytes_today: int
    bytes_sent: int
    tracks_sent: int
    last_used_at: dt.datetime | None


class SharedWithOut(PeerGrantOut):
    """Someone at a paired server the library is shared with, with that server: for the list
    of people on Users & access ("joakim@Their server")."""

    peer_id: int
    server: str


class SharedLibraryOut(BaseModel):
    """A paired server's library, shared with the person asking."""

    id: int
    peer_id: int = Field(description="Its pairing, for choosing this library on its own.")
    server: str = Field(description="What the paired server is called.")
    name: str = Field(description="What it calls its library.")
    accepted: bool
    offered_at: dt.datetime
    artists: int
    albums: int
    tracks: int = Field(description="As the other server counts them (0: not fetched yet).")
    doubles: int = Field(description="Tracks of theirs this server has itself (ours are played).")
    synced_at: dt.datetime | None
    problem: str | None = Field(description="Why the last look at it failed, if it did.")
    analysed: int = Field(description="Its tracks whose sound analysis is here too.")
    analysis_note: str | None = Field(description="Why none of its analysis is here, if so.")
    slow: bool = Field(
        default=False,
        description="Its server has been slow to answer lately: its tracks may take a while "
        "to start.",
    )


class SharedLibrariesOut(BaseModel):
    libraries: list[SharedLibraryOut]
    most: int = Field(description="The most libraries a person can accept.")


class OpenServerOut(BaseModel):
    """A server of the open network this one knows of."""

    key_id: str
    name: str
    address: str
    neighbour: bool = Field(description="One of the few this server compares notes with.")
    last_reached_at: dt.datetime | None
    silent: int = Field(description="Times in a row it hasn't answered.")
    checked: int = Field(description="Its answers judged by what the source said.")
    mismatches: int = Field(description="Those that didn't match.")
    near: int = Field(description="Those off by a spelling, an accent or a date's exactness.")
    standing: bool = Field(description="Enough matched, over long enough, to have standing.")
    status: Literal[
        "new", "checking", "standing", "long_standing", "doubted", "stopped", "blocked"
    ] = Field(description="How far this server trusts it, in a word, from what it has seen of it.")
    stopped_at: dt.datetime | None = Field(description="Too many didn't match: left out.")
    blocked_at: dt.datetime | None = Field(
        default=None, description="This server's admin blocked it (stopped by choice)."
    )
    problem: str | None
    sees_us: (
        Literal["new", "checking", "standing", "long_standing", "doubted", "stopped"] | None
    ) = Field(
        default=None,
        description="How it sees this server, as it said when last met (stopped: it answers "
        "this server nothing). None: not said yet.",
    )
    sees_us_at: dt.datetime | None = None


class OpenWaitingOut(BaseModel):
    """Addresses given here, waiting for the echo container's next round."""

    addresses: list[str] = Field(default_factory=list, description="To be added.")
    blocks: list[str] = Field(
        default_factory=list, description="To be blocked (https addresses: their key looked up)."
    )
    problem: str | None = Field(default=None, description="Why the last that failed did.")


class OpenNetworkOut(BaseModel):
    """Taking part in the open network: servers finding each other without being paired."""

    on: bool
    can: bool = Field(
        description="It can take part as chosen: through the buoy, with BUOY_URL set; at its "
        "address, when that's https."
    )
    through_buoy: bool = Field(
        default=True,
        description="Other servers reach it through the buoy, by its network key alone, never "
        "learning its address or name; else at its address.",
    )
    buoy: str | None = Field(default=None, description="The buoy's host (BUOY_URL), if any.")
    buoy_address: str | None = Field(
        default=None,
        description="Where other servers reach this one through the buoy, for giving to them.",
    )
    waiting: OpenWaitingOut = Field(default_factory=OpenWaitingOut)
    known: int = Field(description="Servers known of, the neighbours among them.")
    servers: list[OpenServerOut] = Field(description="The neighbours, and servers stopped.")
    agreed: int = Field(description="Answers three servers with standing agree on.")
    established: int = Field(description="Of those, held widely and long enough to fill blanks.")
    trial: bool = Field(description="OPEN_NETWORK_TRIAL is set: private addresses take part.")
    container: bool = Field(
        default=False,
        description="The echo container, which runs the rounds, has said lately it's running.",
    )
    mb_a_day: int = Field(description="Megabytes a day, given and taken together.")
    used_mb: float = Field(description="Of those, used so far today (UTC).")
    requests_a_day: int = Field(
        default=50_000, description="Requests a day, asked and answered together."
    )
    used_requests: int = Field(default=0, description="Of those, used so far today (UTC).")


class CensusOut(BaseModel):
    """The network as this server sees it: itself and the servers it has met."""

    counted: bool = Field(description="This server gives its own record to servers it meets.")
    servers: int = Field(
        description="Servers counted: this one, those with standing here, those vouched for, "
        "and the paired servers figures are taken from."
    )
    paired: int = Field(default=0, description="Of those, paired servers.")
    vouched: int = Field(
        default=0,
        description="Of those, servers without standing here whose records three servers with "
        "standing here, on unrelated networks, passed on.",
    )
    waiting: int = Field(
        description="Records held of servers without standing yet, and not vouched for: not "
        "counted."
    )
    known: int = Field(description="Servers known of, this one among them.")
    versions: dict[str, int] = Field(description="How many run each version.")
    different: dict[str, int] = Field(
        description="About how many different tracks, albums and artists they hold between them."
    )
    added_up: dict[str, int] = Field(description="Their own counts added up.")
    answers: int = Field(description="Answers they have looked up at a source, added up.")
    mine: dict[str, float] = Field(description="This server's own part.")


class CensusIn(BaseModel):
    on: bool


class AnalysisOfferOut(BaseModel):
    """One way of analysing (a version of the analysis and its models) that servers with
    standing here say they have."""

    version: int
    models: dict[str, str]
    servers: int
    tracks: int = Field(description="Recordings analysed this way, the servers' counts added up.")
    ours: bool = Field(description="Whether it's the way this server goes by.")


class OpenAnalysisOut(BaseModel):
    """The sound analysis over the open network, as this server's admin sees it."""

    give: bool
    take: bool
    offered: bool = Field(
        default=True,
        description="Whether taking is offered here at all: only when this server's own "
        "analyser is slow (or there's none).",
    )
    seconds_a_track: float | None = Field(
        default=None,
        description="Seconds a track this server's analyser needs at its quick level, the "
        "tracks it does at once counted (None: not known).",
    )
    version: int = Field(description="The analysis version this server goes by (0: none yet).")
    models: dict[str, str]
    taken: int = Field(description="Tracks here that go by an analysis another server gave.")
    wanted: int = Field(description="Recordings here that nothing has analysed yet.")
    offers: list[AnalysisOfferOut]
    dials_given: list[str] = Field(
        default_factory=list,
        description="The dials this server's listeners taught well enough to give.",
    )
    dials_said: dict[str, int] = Field(
        default_factory=dict,
        description="Dial → servers that said what their listeners taught it.",
    )
    dials_agreed: dict[str, int] = Field(
        default_factory=dict,
        description="Dial → unrelated networks that agree on its direction.",
    )


class OpenSaidOut(BaseModel):
    """Similar artists, styles and moods over the open network, as the admin sees it."""

    give: bool
    take: bool
    said: int = Field(description="Artists and albums other servers have said something of.")
    given: int = Field(
        description="What this server says itself: the artists and albums it would give "
        "something for (each once)."
    )
    wanted: int = Field(description="What this library has a use for.")
    filled: dict[str, int] = Field(description="Items filled from what's agreed, by kind.")
    needed: int = Field(description="Servers on unrelated networks that must say a name.")


class OpenPicturesOut(BaseModel):
    """Artists' pictures over the open network, as the admin sees it."""

    give: bool
    take: bool
    given: int = Field(description="Artists this server's people chose a picture for.")
    artists: int = Field(description="Artists other servers' choices are counted for.")
    servers: int = Field(description="Servers of the open network whose choices are held.")


class OpenTextsOut(BaseModel):
    """What's written about artists and albums over the open network, as the admin sees it."""

    give: bool
    take: bool
    listed: int = Field(description="Texts other servers list that this library has a use for.")
    given: int = Field(description="Texts this server fetched itself and would give.")
    wanted: int = Field(description="Artists and albums here with nothing written about them.")
    taken: int = Field(description="Texts here that came from the network, not yet checked.")
    needed: int = Field(description="Servers on unrelated networks that must give the same.")
    ratings: int = Field(
        default=0, description="Albums' ratings from sources here that came from the network."
    )


class OpenAnalysisIn(BaseModel):
    give: bool | None = None
    take: bool | None = None


class SharedGigsOut(BaseModel):
    """Gig sharing as this server's admin sees it."""

    on: bool = Field(description="This server gives out the gigs its people share.")
    given: int = Field(description="Gigs in this server's record now.")
    people: int = Field(description="People here who share a source's gigs.")
    servers: int = Field(description="Servers with standing here whose gigs are shown.")
    held: int = Field(description="Gigs those servers shared.")
    waiting: int = Field(description="Servers' records held without standing yet: not shown.")


class MapGapOut(BaseModel):
    """A kind of music the network has well more of than this library."""

    cell: int
    name: str = Field(description="The narrow genres found in the cell.")
    region: str = Field(description="The wider part of the map the cell is in.")
    x: float = Field(description="Where the cell sits on the map, 0 to 1 across.")
    y: float = Field(description="...and 0 to 1 down.")
    world: float = Field(description="The share of the network's albums there, in per cent.")
    mine: float = Field(description="The share of this library's albums there, in per cent.")
    near: bool = Field(description="Next to music this library has.")


class MapOut(BaseModel):
    """The network's map as this server sees it: its library's shape against the network's."""

    shared: bool = Field(description="This server gives its library's shape to servers it meets.")
    world: str = Field(description="Which world file the shapes are measured in.")
    cells: int
    tracks: int = Field(description="This library's tracks placed on the map.")
    albums: int = Field(description="...and how many albums they are.")
    enough_here: bool = Field(description="This library is large enough to have a shape.")
    servers: int = Field(
        description="Servers whose shape is compared with: those with standing here, and the "
        "paired servers shapes are taken from."
    )
    paired: int = Field(default=0, description="Of those, paired servers.")
    waiting: int = Field(description="Shapes held of servers without standing yet: not used.")
    needed: int = Field(description="How many servers it takes before gaps are shown.")
    gaps: list[MapGapOut]


class OpenBudgetIn(BaseModel):
    mb_a_day: int | None = Field(default=None, ge=0, le=100_000)
    requests_a_day: int | None = Field(default=None, ge=0, le=1_000_000)


class OpenNetworkIn(BaseModel):
    on: bool | None = None
    through_buoy: bool | None = Field(
        default=None, description="Be reached through the buoy, by the network key alone."
    )


class OpenServerIn(BaseModel):
    address: str = Field(max_length=500)
