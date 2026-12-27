"""Play: track intros, the games (Guess the intro, the quiz, Six degrees), saved sessions,
radio stations, MOAR!"""

from __future__ import annotations

import datetime as dt
from typing import Any

from sqlalchemy import (
    BigInteger,
    Float,
    ForeignKey,
    Index,
    PrimaryKeyConstraint,
    SmallInteger,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from humpback.db.models.base import Base, utcnow


class TrackIntro(Base):
    """How a track starts, measured when its preview clip is first made."""

    __tablename__ = "track_intros"
    __table_args__ = (PrimaryKeyConstraint("library_id", "item_key"),)

    library_id: Mapped[int] = mapped_column(ForeignKey("libraries.id", ondelete="CASCADE"))
    item_key: Mapped[int] = mapped_column(BigInteger)
    # Silence before the music starts (ms, below -40 dB).
    leading_silence_ms: Mapped[int]
    analysed_at: Mapped[dt.datetime]


class GameStats(Base):
    """A user's "Guess the intro" record per mode (track | album | artist)."""

    __tablename__ = "game_stats"
    __table_args__ = (PrimaryKeyConstraint("user_id", "mode"),)

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    mode: Mapped[str] = mapped_column(String(8))
    rounds: Mapped[int] = mapped_column(default=0)
    correct: Mapped[int] = mapped_column(default=0)
    points: Mapped[int] = mapped_column(default=0)
    best_streak: Mapped[int] = mapped_column(default=0)
    updated_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())


class GameRound(Base):
    """One finished round of Guess the intro (for the scores page: latest games)."""

    __tablename__ = "game_rounds"
    __table_args__ = (Index("ix_game_rounds_user_time", "user_id", "created_at"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    mode: Mapped[str] = mapped_column(String(8))
    correct: Mapped[bool]
    points: Mapped[int]
    streak: Mapped[int]
    created_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())


class QuizGame(Base):
    """A game of the quiz (Play → Games): its questions with their answers (kept here, so the
    player's browser never has them), the answers given, and the score. A finished game
    counts on the leaderboard."""

    __tablename__ = "quiz_games"
    __table_args__ = (Index("ix_quiz_games_user_time", "user_id", "started_at"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    library_id: Mapped[int | None] = mapped_column(ForeignKey("libraries.id", ondelete="SET NULL"))
    level: Mapped[str] = mapped_column(String(8))  # easy | medium | hard | adaptive
    # [{kind, prompt, quote, picture, choices: [...], answer, subject, hardness}]: an adaptive
    # game's are added one at a time, as they're asked.
    questions: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    # An adaptive game's questions still to choose from (the same shape); None once it's over.
    bank: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB)
    # An adaptive game: the player's level (0 to 1) after the latest answer.
    skill: Mapped[float | None] = mapped_column(Float)
    # [{choice (None: time ran out), ms, correct, points}], one per question answered, in order.
    answers: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    score: Mapped[int] = mapped_column(default=0)
    correct: Mapped[int] = mapped_column(default=0)
    # Taking turns: the players' names (question i is player i % len's), and how many
    # questions each has. None: one player, the signed-in one. Such a game counts only among
    # the parties, not on the leaderboard. (An adaptive one keeps each player's level in their
    # answers, as "skill".)
    players: Mapped[list[str] | None] = mapped_column(JSONB(none_as_null=True))
    each: Mapped[int | None] = mapped_column(SmallInteger)
    # A game made for playing offline (a pack, for the iPhone app): its questions went to the
    # phone with their answers, and it's kept unplayed until then. None: played here.
    kept_until: Mapped[dt.datetime | None]
    started_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())
    finished_at: Mapped[dt.datetime | None]


class SixDegreesGame(Base):
    """A game of Six degrees (Play → Games): its rounds, each with its start and goal, the
    shortest way, how far each artist is from the goal (for the colours), the clicks so far,
    and what it scored. Kept here, so the player's browser never has the ways. A finished
    game counts on the leaderboard."""

    __tablename__ = "six_degrees_games"
    __table_args__ = (Index("ix_six_degrees_games_user_time", "user_id", "started_at"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    library_id: Mapped[int | None] = mapped_column(ForeignKey("libraries.id", ondelete="SET NULL"))
    # [{start, goal, shortest, way: [keys], path: [keys from start], shown: [the choices at
    # each of the path's artists], wasted (clicks out of time), undos (backsies), ms: [each
    # click's time], to_goal: {key: clicks}, outcome (None: playing; reached | gave_up |
    # out_of_clicks), points: {clicks, shortest, speed, undos, total} or None}]
    rounds: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    level: Mapped[str] = mapped_column(String(8), server_default="medium")  # easy | medium | hard
    current: Mapped[int] = mapped_column(default=0)  # the round being played
    score: Mapped[int] = mapped_column(default=0)
    reached: Mapped[int] = mapped_column(default=0)  # rounds whose goal was reached
    # Taking turns: the players' names (round i is player i % len's), and how many rounds each
    # has. None: one player. Such a game counts only among the parties, not on the leaderboard.
    players: Mapped[list[str] | None] = mapped_column(JSONB(none_as_null=True))
    each: Mapped[int | None] = mapped_column(SmallInteger)
    # A game made for playing offline (a pack, for the iPhone app): its rounds went to the phone
    # with their ways, and it's kept unplayed until then. None: played here.
    kept_until: Mapped[dt.datetime | None]
    started_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())
    finished_at: Mapped[dt.datetime | None]


class SavedSession(Base):
    """A session saved for later (Play: "Save this session"): what was playing, where in it,
    and the songs after it. Kept a week. The queue's id carries a radio on if the queue is
    still there; the songs are what plays if it doesn't. A station of Humpback's is kept as
    it was (what it plays, what it has played, how long it had been on)."""

    __tablename__ = "saved_sessions"
    __table_args__ = (Index("ix_saved_sessions_user", "user_id", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    connection_id: Mapped[int] = mapped_column(
        ForeignKey("library_connections.id", ondelete="CASCADE")
    )
    label: Mapped[str | None] = mapped_column(String(500))
    # What was started (QueueCreate), to say what it was ("Library radio").
    source: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    queue_id: Mapped[int] = mapped_column(BigInteger)
    item_id: Mapped[int] = mapped_column(BigInteger)
    position: Mapped[float] = mapped_column(Float)
    # The playing song, then the ones after it: item_key, title, artist, thumb.
    songs: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    # One of Humpback's stations playing (a SavedStation): it goes on from where it was.
    station: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    created_at: Mapped[dt.datetime] = mapped_column(default=utcnow)


class RadioStation(Base):
    """A radio station of someone's (Play → Radios): what it plays (a StationSpec: source,
    DJ, what it leaves out, dials), its name and picture, and its "real radio" rules. A few
    come ready-made (ready_made says which); humpback.player.radio plays them."""

    __tablename__ = "radio_stations"
    __table_args__ = (Index("ix_radio_stations_connection", "connection_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    connection_id: Mapped[int] = mapped_column(
        ForeignKey("library_connections.id", ondelete="CASCADE")
    )
    name: Mapped[str] = mapped_column(String(60))
    # Its picture: a playlist image look (a preset; None: the server's default), and a seed;
    # in colours of its own (the look's three, changed), or None: the look's.
    picture: Mapped[int] = mapped_column(default=0)
    picture_preset: Mapped[int | None]
    picture_colours: Mapped[list[str] | None] = mapped_column(JSONB(none_as_null=True))
    spec: Mapped[dict[str, Any]] = mapped_column(JSONB)
    rules: Mapped[dict[str, Any]] = mapped_column(JSONB)
    ready_made: Mapped[str | None] = mapped_column(String(16))
    position: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[dt.datetime] = mapped_column(default=utcnow)


class MoarAdded(Base):
    """A song MOAR! added for someone: left out of its picks for 30 days
    (humpback.player.moar)."""

    __tablename__ = "moar_added"
    __table_args__ = (PrimaryKeyConstraint("user_id", "library_id", "item_key"),)

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    library_id: Mapped[int] = mapped_column(ForeignKey("libraries.id", ondelete="CASCADE"))
    item_key: Mapped[int] = mapped_column(BigInteger)
    added_at: Mapped[dt.datetime] = mapped_column(default=utcnow)


class OwnQueue(Base):
    """A play queue of a library of Humpback's own (humpback.own_queues). One
    person's, on any of their players."""

    __tablename__ = "own_queues"
    __table_args__ = (Index("ix_own_queues_user", "user_id", "used_at"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    library_id: Mapped[int] = mapped_column(ForeignKey("libraries.id", ondelete="CASCADE"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    # Goes up with every change.
    version: Mapped[int] = mapped_column(default=1)
    selected_item_id: Mapped[int | None] = mapped_column(BigInteger)
    shuffled: Mapped[bool] = mapped_column(default=False)
    # The next item's id: ids only grow, so a track put in twice is two items.
    next_item_id: Mapped[int] = mapped_column(BigInteger, default=1)
    # [[item id, track], ...] in the order they play.
    items: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    # While shuffled: the item ids in the order they were in before, to put it back.
    unshuffled: Mapped[list[Any] | None] = mapped_column(JSONB)
    # What the player last said it was playing (humpback.own_plays): {"item", "track",
    # "started", "at_ms", "counted"}.
    playing: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    used_at: Mapped[dt.datetime] = mapped_column(default=utcnow)
    # What plays it (humpback.player.queue_djs): a station of Humpback's ({"id", "name",
    # "spec", "rules", "started_at", "played"}: "played" the tracks it has picked, oldest
    # first), or a DJ on anything (`dj`, when there's no station).
    station: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    dj: Mapped[str | None] = mapped_column(String(20))
    # Who put an item in, by its id (none: you): "station", "station-dj" (the station's
    # bridge), "dj", "moar" or "request" (a broadcast's listener asked).
    marks: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")
    # [[item, next item], ...]: where the bridge had nothing to add, the two already close
    # enough.
    close: Mapped[list[Any]] = mapped_column(JSONB, default=list, server_default="[]")
    # The items the DJ has seen to as they started (its tracks went in after them, or it had
    # none).
    dj_done: Mapped[list[Any]] = mapped_column(JSONB, default=list, server_default="[]")


class AppPlayQueue(Base):
    """The play queue an app saved over the Subsonic API (savePlayQueue): one a person, to
    carry on with on another device. Humpback's own player keeps its queues as OwnQueues."""

    __tablename__ = "app_play_queues"
    __table_args__ = (PrimaryKeyConstraint("user_id", "library_id"),)

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    library_id: Mapped[int] = mapped_column(ForeignKey("libraries.id", ondelete="CASCADE"))
    # The tracks in the order they play (one may be in it twice), which is playing (its place
    # in them), and how far into it.
    item_keys: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    current: Mapped[int | None] = mapped_column(BigInteger)
    position_ms: Mapped[int] = mapped_column(BigInteger, default=0)
    changed_by: Mapped[str | None] = mapped_column(String(100))  # the app that saved it
    changed_at: Mapped[dt.datetime] = mapped_column(default=utcnow)


class Bookmark(Base):
    """A place in a track to come back to (the Subsonic API's bookmarks: for audiobooks and
    long mixes), with a note."""

    __tablename__ = "bookmarks"
    __table_args__ = (PrimaryKeyConstraint("user_id", "library_id", "item_key"),)

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    library_id: Mapped[int] = mapped_column(ForeignKey("libraries.id", ondelete="CASCADE"))
    item_key: Mapped[int] = mapped_column(BigInteger)
    position_ms: Mapped[int] = mapped_column(BigInteger)
    comment: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[dt.datetime] = mapped_column(default=utcnow)
    changed_at: Mapped[dt.datetime] = mapped_column(default=utcnow)


class Collection(Base):
    """A collection: albums, artists or tracks of a library picked by hand, in an order,
    made in the app (humpback.own_collections). Everyone using the library sees it; its
    maker and the library's owner can change it."""

    __tablename__ = "collections"
    __table_args__ = (Index("ix_collections_library", "library_id"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    library_id: Mapped[int] = mapped_column(ForeignKey("libraries.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(200))
    summary: Mapped[str | None] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(8))  # album | artist | track
    # What's in it, in order: the library's keys of that kind.
    item_keys: Mapped[list[Any]] = mapped_column(JSONB, default=list, server_default="[]")
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())


class OwnPlaylist(Base):
    """A playlist of a library of Humpback's own (humpback.own_playlists). One
    person's. Its id is a key from `own_items`."""

    __tablename__ = "own_playlists"
    __table_args__ = (Index("ix_own_playlists_user", "user_id", "library_id"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    library_id: Mapped[int] = mapped_column(ForeignKey("libraries.id", ondelete="CASCADE"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(200))
    summary: Mapped[str | None] = mapped_column(Text)
    # Its tracks, in order.
    track_keys: Mapped[list[Any]] = mapped_column(JSONB, default=list, server_default="[]")
    # When its image (DATA_DIR/own-playlists/<id>.jpg) was last set; None: it has none.
    pictured_at: Mapped[dt.datetime | None]
    created_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())
