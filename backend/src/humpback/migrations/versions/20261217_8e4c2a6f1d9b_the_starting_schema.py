# ruff: noqa: E501  (Postgres's statements, as it writes them)
"""Humpback's database as it starts: every table, index and constraint, as the 188
migrations before it (12 November to 17 December 2026) left them, in one step.

It has the revision ID of the last of those migrations, so a database they made is already
up to date here and nothing runs on it. A new database gets all of it at once. A database
stopped partway through them is brought up to date by the version before this one first.
Migrations from here on go on top of this one as before (`alembic revision`).

The statements are Postgres's own description of that database (pg_dump --schema-only,
without its session settings): what the models describe (humpback.db.models), with the
names, defaults and generated columns as Postgres keeps them.

Revision ID: 8e4c2a6f1d9b
Revises:
"""

from __future__ import annotations

from alembic import op

revision = "8e4c2a6f1d9b"
down_revision = None
branch_labels = None
depends_on = None

SCHEMA = r"""
CREATE TABLE public.about_texts (
    key character varying(80) NOT NULL,
    source character varying(24) NOT NULL,
    text text,
    url text,
    revision character varying(40),
    language character varying(12) DEFAULT 'en'::character varying NOT NULL,
    licence character varying(40),
    checked_at timestamp with time zone NOT NULL,
    error text,
    network boolean DEFAULT false NOT NULL,
    sha256 character varying(64),
    given_by character varying(32)
);

CREATE TABLE public.agreed_claims (
    key character varying(60) NOT NULL,
    value jsonb NOT NULL,
    fetched_at timestamp with time zone NOT NULL,
    agreed_at timestamp with time zone DEFAULT now() NOT NULL,
    servers jsonb DEFAULT '[]'::jsonb NOT NULL,
    level character varying(12) DEFAULT 'agreed'::character varying NOT NULL
);

CREATE TABLE public.album_colours (
    library_id integer NOT NULL,
    item_key bigint NOT NULL,
    thumb text NOT NULL,
    hex character varying(7),
    hue double precision,
    saturation double precision,
    lightness double precision,
    checked_at timestamp with time zone NOT NULL,
    brightness double precision,
    method smallint DEFAULT '1'::smallint NOT NULL
);

CREATE TABLE public.album_covers (
    library_id integer NOT NULL,
    item_key bigint NOT NULL,
    thumb text,
    width integer,
    height integer,
    checked_at timestamp with time zone,
    mbid character varying(64),
    kept boolean NOT NULL,
    source character varying(32),
    source_url text,
    applied_at timestamp with time zone,
    applied_by integer
);

CREATE TABLE public.album_ratings (
    mbid character varying(36) NOT NULL,
    source character varying(24) NOT NULL,
    rating double precision,
    votes integer,
    url text,
    checked_at timestamp with time zone NOT NULL,
    error text,
    network boolean DEFAULT false NOT NULL,
    given_by character varying(32)
);

CREATE TABLE public.albums (
    artist_item_key bigint,
    year integer,
    released date,
    studio text,
    critic_rating double precision,
    track_count integer,
    library_id integer NOT NULL,
    item_key bigint NOT NULL,
    section_key character varying(16) NOT NULL,
    guid text,
    mbid character varying(64),
    title text NOT NULL,
    title_sort text,
    summary text,
    thumb text,
    art text,
    added_at timestamp with time zone,
    plex_updated_at timestamp with time zone,
    popularity bigint,
    last_seen_at timestamp with time zone NOT NULL,
    title_norm text,
    release_type text DEFAULT 'Album'::text NOT NULL,
    first_seen_at timestamp with time zone DEFAULT now()
);

CREATE TABLE public.app_passwords (
    id integer NOT NULL,
    user_id integer NOT NULL,
    name character varying(80) NOT NULL,
    secret_enc text NOT NULL,
    secret_hash character varying(64) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    last_used_at timestamp with time zone
);

CREATE SEQUENCE public.app_passwords_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.app_passwords_id_seq OWNED BY public.app_passwords.id;

CREATE TABLE public.app_play_queues (
    user_id integer NOT NULL,
    library_id integer NOT NULL,
    item_keys jsonb NOT NULL,
    current bigint,
    position_ms bigint NOT NULL,
    changed_by character varying(100),
    changed_at timestamp with time zone NOT NULL
);

CREATE TABLE public.app_sign_ins (
    code_hash character varying(64) NOT NULL,
    challenge character varying(64) NOT NULL,
    user_id integer NOT NULL,
    expires_at timestamp with time zone NOT NULL
);

CREATE TABLE public.app_time (
    user_id integer NOT NULL,
    day date NOT NULL,
    seconds integer NOT NULL
);

CREATE TABLE public.artist_areas (
    key text NOT NULL,
    country_code character varying(2),
    checked_at timestamp with time zone NOT NULL,
    peer_id integer
);

CREATE TABLE public.artist_artwork (
    library_id integer NOT NULL,
    item_key bigint NOT NULL,
    status character varying(8) NOT NULL,
    source character varying(16),
    source_url text,
    settings jsonb NOT NULL,
    mbid character varying(36),
    image_sha256 character varying(64),
    applied_at timestamp with time zone,
    updated_by integer,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    folder_path text,
    folder_error text,
    folder_saved_at timestamp with time zone
);

CREATE TABLE public.artist_day_checks (
    mbid character varying(36) NOT NULL,
    source character varying(16),
    checked_at timestamp with time zone NOT NULL
);

CREATE TABLE public.artist_days (
    mbid character varying(36) NOT NULL,
    kind character varying(8) NOT NULL,
    day date NOT NULL,
    month_day character varying(5) NOT NULL
);

CREATE TABLE public.artist_picture_counts (
    mbid character varying(36) NOT NULL,
    kind character varying(10) NOT NULL,
    picture_id character varying(12) NOT NULL,
    servers integer DEFAULT 0 NOT NULL,
    view jsonb,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE public.artist_picture_versions (
    id integer NOT NULL,
    mbid character varying(36) NOT NULL,
    kind character varying(10) NOT NULL,
    source character varying(8) NOT NULL,
    ref text,
    sha256 character varying(64),
    view jsonb,
    chosen_by integer,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE SEQUENCE public.artist_picture_versions_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.artist_picture_versions_id_seq OWNED BY public.artist_picture_versions.id;

CREATE TABLE public.artist_release_checks (
    artist_mbid character varying(36) NOT NULL,
    checked_at timestamp with time zone NOT NULL,
    found boolean NOT NULL
);

CREATE TABLE public.artists (
    country character varying(128),
    library_id integer NOT NULL,
    item_key bigint NOT NULL,
    section_key character varying(16) NOT NULL,
    guid text,
    mbid character varying(64),
    title text NOT NULL,
    title_sort text,
    summary text,
    thumb text,
    art text,
    added_at timestamp with time zone,
    plex_updated_at timestamp with time zone,
    popularity bigint,
    last_seen_at timestamp with time zone NOT NULL,
    name_key text,
    first_seen_at timestamp with time zone DEFAULT now()
);

CREATE TABLE public.artwork_jobs (
    id integer NOT NULL,
    library_id integer NOT NULL,
    connection_id integer NOT NULL,
    kind character varying(16) NOT NULL,
    status character varying(16) NOT NULL,
    params jsonb NOT NULL,
    progress jsonb NOT NULL,
    stats jsonb NOT NULL,
    error text,
    result_path text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    started_at timestamp with time zone,
    finished_at timestamp with time zone,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    stop_requested character varying(8),
    undo jsonb DEFAULT '{}'::jsonb NOT NULL
);

CREATE SEQUENCE public.artwork_jobs_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.artwork_jobs_id_seq OWNED BY public.artwork_jobs.id;

CREATE TABLE public.band_members (
    mbid character varying(36) NOT NULL,
    is_group boolean DEFAULT false NOT NULL,
    members jsonb DEFAULT '[]'::jsonb NOT NULL,
    checked_at timestamp with time zone NOT NULL,
    error text,
    peer_id integer
);

CREATE TABLE public.bookmarks (
    user_id integer NOT NULL,
    library_id integer NOT NULL,
    item_key bigint NOT NULL,
    position_ms bigint NOT NULL,
    comment text,
    created_at timestamp with time zone NOT NULL,
    changed_at timestamp with time zone NOT NULL
);

CREATE TABLE public.brought_facts (
    library_id integer NOT NULL,
    item_key bigint NOT NULL,
    added_at timestamp with time zone,
    label text,
    critic_rating double precision
);

CREATE TABLE public.brought_release_types (
    library_id integer NOT NULL,
    item_key bigint NOT NULL,
    release_type text NOT NULL
);

CREATE TABLE public.census_heard (
    key_id character varying(32) NOT NULL,
    body text NOT NULL,
    signature text NOT NULL,
    made_at timestamp with time zone NOT NULL,
    received_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE public.census_records (
    key_id character varying(32) NOT NULL,
    body text NOT NULL,
    signature text NOT NULL,
    made_at timestamp with time zone NOT NULL,
    received_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE public.census_vouches (
    key_id character varying(32) NOT NULL,
    by character varying(32) NOT NULL,
    seen_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE public.claim_packs (
    hash character varying(64) NOT NULL,
    peer_id integer,
    peer_name character varying(120) NOT NULL,
    key_id character varying(32) NOT NULL,
    signature text NOT NULL,
    body text NOT NULL,
    claims integer NOT NULL,
    flagged boolean DEFAULT false NOT NULL,
    received_at timestamp with time zone DEFAULT now() NOT NULL,
    public_key character varying(64)
);

CREATE TABLE public.claims (
    id bigint NOT NULL,
    key character varying(60) NOT NULL,
    value jsonb NOT NULL,
    source character varying(20) NOT NULL,
    asked text NOT NULL,
    fetched_at timestamp with time zone NOT NULL,
    raw_hash character varying(64),
    peer_id integer,
    pack character varying(64),
    spot character varying(10),
    spot_at timestamp with time zone,
    found jsonb,
    maker character varying(32),
    held_since timestamp with time zone
);

CREATE SEQUENCE public.claims_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.claims_id_seq OWNED BY public.claims.id;

CREATE TABLE public.collections (
    id bigint NOT NULL,
    library_id integer NOT NULL,
    title character varying(200) NOT NULL,
    summary text,
    kind character varying(8) NOT NULL,
    item_keys jsonb DEFAULT '[]'::jsonb NOT NULL,
    created_by integer,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE SEQUENCE public.collections_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.collections_id_seq OWNED BY public.collections.id;

CREATE TABLE public.discover_art (
    artist_key text NOT NULL,
    name character varying(255) NOT NULL,
    mbid character varying(36),
    background boolean NOT NULL,
    banner boolean NOT NULL,
    logo boolean NOT NULL,
    checked_at timestamp with time zone DEFAULT now() NOT NULL,
    error text
);

CREATE TABLE public.file_fingerprints (
    media_file_id bigint NOT NULL,
    file_key character varying(64) NOT NULL,
    "values" integer[] NOT NULL
);

CREATE TABLE public.file_scans (
    id integer NOT NULL,
    library_id integer NOT NULL,
    status character varying(16) NOT NULL,
    progress jsonb NOT NULL,
    stats jsonb NOT NULL,
    error text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    started_at timestamp with time zone,
    finished_at timestamp with time zone,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    kind character varying(8) DEFAULT 'scan'::character varying NOT NULL,
    params jsonb DEFAULT '{}'::jsonb NOT NULL,
    stop_requested character varying(8),
    folder_id integer
);

CREATE SEQUENCE public.file_scans_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.file_scans_id_seq OWNED BY public.file_scans.id;

CREATE TABLE public.folder_images (
    id bigint NOT NULL,
    library_id integer NOT NULL,
    path text NOT NULL,
    kind character varying(8) NOT NULL,
    size bigint NOT NULL,
    mtime double precision NOT NULL,
    sha1 character varying(40),
    width integer,
    height integer,
    error text,
    folder_id integer
);

CREATE SEQUENCE public.folder_images_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.folder_images_id_seq OWNED BY public.folder_images.id;

CREATE TABLE public.folder_videos (
    id bigint NOT NULL,
    library_id integer NOT NULL,
    path text NOT NULL,
    size bigint NOT NULL,
    mtime double precision NOT NULL,
    stored character varying(80),
    error text,
    folder_id integer
);

CREATE SEQUENCE public.folder_videos_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.folder_videos_id_seq OWNED BY public.folder_videos.id;

CREATE TABLE public.friend_covers (
    peer_id integer NOT NULL,
    mbid character varying(36) NOT NULL,
    picture character varying(40) NOT NULL,
    width integer NOT NULL,
    height integer NOT NULL,
    source character varying(32) NOT NULL,
    got_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE public.friend_pictures (
    peer_id integer NOT NULL,
    mbid character varying(36) NOT NULL,
    value jsonb,
    got_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE public.friend_words (
    peer_id integer NOT NULL,
    key character varying(120) NOT NULL,
    value jsonb NOT NULL,
    got_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE public.game_rounds (
    id bigint NOT NULL,
    user_id integer NOT NULL,
    mode character varying(8) NOT NULL,
    correct boolean NOT NULL,
    points integer NOT NULL,
    streak integer NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE SEQUENCE public.game_rounds_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.game_rounds_id_seq OWNED BY public.game_rounds.id;

CREATE TABLE public.game_stats (
    user_id integer NOT NULL,
    mode character varying(8) NOT NULL,
    rounds integer NOT NULL,
    correct integer NOT NULL,
    points integer NOT NULL,
    best_streak integer NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE public.gig_places (
    key text NOT NULL,
    latitude double precision,
    longitude double precision,
    "precision" character varying(8),
    looked_up_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE public.gig_playlists (
    user_id integer NOT NULL,
    kind character varying(8) NOT NULL,
    ref character varying(128) NOT NULL,
    playlist_id integer,
    gig_date date NOT NULL,
    songs integer NOT NULL,
    made_at timestamp with time zone NOT NULL,
    refreshed_at timestamp with time zone NOT NULL
);

CREATE TABLE public.gig_records (
    key_id character varying(32) NOT NULL,
    body text NOT NULL,
    signature text NOT NULL,
    made_at timestamp with time zone NOT NULL,
    received_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE public.gigs (
    id integer NOT NULL,
    user_id integer NOT NULL,
    date date NOT NULL,
    name text,
    venue text,
    city text,
    country character varying(2),
    latitude double precision,
    longitude double precision,
    place_precision character varying(8),
    notes text,
    artists jsonb NOT NULL,
    source character varying(16) NOT NULL,
    source_ref character varying(128),
    url text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    setlists jsonb DEFAULT '[]'::jsonb NOT NULL
);

CREATE SEQUENCE public.gigs_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.gigs_id_seq OWNED BY public.gigs.id;

CREATE TABLE public.hidden_releases (
    user_id integer NOT NULL,
    mbid character varying(36) NOT NULL,
    hidden_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE public.hidden_songs (
    user_id integer NOT NULL,
    library_id integer NOT NULL,
    item_key bigint NOT NULL,
    hidden_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE public.hidden_suggestions (
    user_id integer NOT NULL,
    artist_key text NOT NULL,
    name character varying(255) NOT NULL,
    hidden_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE public.history_cursors (
    connection_id integer NOT NULL,
    section_key character varying(16) NOT NULL,
    viewed_through timestamp with time zone,
    backfilled_at timestamp with time zone,
    last_run_at timestamp with time zone,
    last_error text
);

CREATE TABLE public.image_search_cache (
    query text NOT NULL,
    results jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE public.instance_settings (
    key character varying(64) NOT NULL,
    value jsonb NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE public.invites (
    id integer NOT NULL,
    token_hash character varying(64) NOT NULL,
    created_by integer,
    for_user_id integer,
    note character varying(120),
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    expires_at timestamp with time zone NOT NULL,
    used_at timestamp with time zone,
    used_by integer
);

CREATE SEQUENCE public.invites_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.invites_id_seq OWNED BY public.invites.id;

CREATE TABLE public.item_tags (
    library_id integer NOT NULL,
    item_key bigint NOT NULL,
    tag_id integer NOT NULL
);

CREATE TABLE public.libraries (
    id integer NOT NULL,
    machine_identifier character varying(64) NOT NULL,
    name character varying(255) NOT NULL,
    approved boolean NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    folder_save boolean DEFAULT false NOT NULL,
    library_path_prefix text,
    local_path_prefix text,
    public_address character varying(64),
    folder_check jsonb DEFAULT '{}'::jsonb NOT NULL,
    tag_editing boolean DEFAULT false NOT NULL,
    kind character varying(8) DEFAULT 'plex'::character varying NOT NULL,
    tuner_hidden jsonb DEFAULT '[]'::jsonb NOT NULL,
    dial_words jsonb DEFAULT '{}'::jsonb NOT NULL
);

CREATE SEQUENCE public.libraries_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.libraries_id_seq OWNED BY public.libraries.id;

CREATE TABLE public.library_connections (
    id integer NOT NULL,
    user_id integer NOT NULL,
    library_id integer NOT NULL,
    access_token_enc text NOT NULL,
    is_owner boolean NOT NULL,
    connection_uri text NOT NULL,
    connection_kind character varying(16) NOT NULL,
    music_section_keys jsonb NOT NULL,
    last_connected_at timestamp with time zone,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    stations_seeded_at timestamp with time zone,
    ready_made_given jsonb,
    without_shared boolean DEFAULT false NOT NULL,
    shared_peer_id integer
);

CREATE SEQUENCE public.library_connections_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.library_connections_id_seq OWNED BY public.library_connections.id;

CREATE TABLE public.library_sections (
    library_id integer NOT NULL,
    section_key character varying(16) NOT NULL,
    title character varying(255),
    last_owner_full_sync_at timestamp with time zone
);

CREATE TABLE public.listen_imports (
    id integer NOT NULL,
    user_id integer NOT NULL,
    source character varying(16) NOT NULL,
    username character varying(255) NOT NULL,
    status character varying(16) NOT NULL,
    window_from timestamp with time zone,
    window_to timestamp with time zone NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    started_at timestamp with time zone,
    finished_at timestamp with time zone,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    progress jsonb NOT NULL,
    stats jsonb NOT NULL,
    error text,
    stop_requested character varying(8),
    secret_enc text
);

CREATE SEQUENCE public.listen_imports_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.listen_imports_id_seq OWNED BY public.listen_imports.id;

CREATE TABLE public.listenbrainz_links (
    user_id integer NOT NULL,
    token_enc text NOT NULL,
    username character varying(255) NOT NULL,
    enabled_at timestamp with time zone NOT NULL,
    submitted_through_id bigint NOT NULL,
    sent_count integer NOT NULL,
    last_submitted_at timestamp with time zone,
    last_error text,
    paused boolean NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE public.listens (
    id bigint NOT NULL,
    user_id integer NOT NULL,
    listened_at timestamp with time zone NOT NULL,
    source character varying(16) NOT NULL,
    import_id integer,
    artist_name text NOT NULL,
    album_name text,
    track_name text NOT NULL,
    artist_key text NOT NULL,
    album_key text,
    track_key text NOT NULL,
    duration_ms integer,
    artist_mbid character varying(36),
    release_mbid character varying(36),
    recording_mbid character varying(36),
    duplicate_of bigint,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    library_id integer,
    item_key bigint,
    source_ref text,
    client text,
    address character varying(64),
    network character varying(8),
    location text,
    country_code character varying(2),
    continent_code character varying(2)
);

CREATE SEQUENCE public.listens_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.listens_id_seq OWNED BY public.listens.id;

CREATE TABLE public.live_feeds (
    id integer NOT NULL,
    user_id integer NOT NULL,
    url_enc text NOT NULL,
    host text NOT NULL,
    name text,
    added_at timestamp with time zone DEFAULT now() NOT NULL,
    fetched_at timestamp with time zone,
    error text,
    show_count integer
);

CREATE SEQUENCE public.live_feeds_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.live_feeds_id_seq OWNED BY public.live_feeds.id;

CREATE TABLE public.live_hidden (
    user_id integer NOT NULL,
    key character varying(64) NOT NULL,
    hidden_at timestamp with time zone NOT NULL
);

CREATE TABLE public.live_seen (
    user_id integer NOT NULL,
    key character varying(64) NOT NULL,
    source character varying(16) NOT NULL,
    first_seen_at timestamp with time zone NOT NULL
);

CREATE TABLE public.live_settings (
    user_id integer NOT NULL,
    place_name text,
    latitude double precision,
    longitude double precision,
    radius_km integer DEFAULT 100 NOT NULL,
    top_percent smallint DEFAULT '10'::smallint NOT NULL,
    refresh_status character varying(8),
    refresh_error text,
    refreshed_at timestamp with time zone,
    refresh_requested_at timestamp with time zone,
    artist_count integer,
    request_count integer,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    period_months smallint,
    calendar_token_hash character varying(64),
    datathistle_at timestamp with time zone,
    datathistle_error text,
    calendar_created_at timestamp with time zone
);

CREATE TABLE public.live_sharing (
    user_id integer NOT NULL,
    sources jsonb DEFAULT '[]'::jsonb NOT NULL,
    from_network boolean DEFAULT true NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE public.live_shows (
    id integer NOT NULL,
    user_id integer NOT NULL,
    source character varying(16) NOT NULL,
    source_id character varying(64) NOT NULL,
    name text NOT NULL,
    festival boolean NOT NULL,
    start_date date NOT NULL,
    start_time character varying(5),
    end_date date,
    status character varying(16) NOT NULL,
    venue text,
    city text,
    region text,
    country character varying(2),
    latitude double precision,
    longitude double precision,
    distance_km double precision,
    ticket_url text,
    seller text,
    page_url text,
    performers jsonb NOT NULL,
    artists jsonb NOT NULL,
    fetched_at timestamp with time zone NOT NULL,
    starred_at timestamp with time zone,
    ticket_at timestamp with time zone,
    price_min double precision,
    price_max double precision,
    currency character varying(3),
    shared boolean
);

CREATE SEQUENCE public.live_shows_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.live_shows_id_seq OWNED BY public.live_shows.id;

CREATE TABLE public.map_records (
    key_id character varying(32) NOT NULL,
    body text NOT NULL,
    signature text NOT NULL,
    made_at timestamp with time zone NOT NULL,
    received_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE public.media_files (
    id bigint NOT NULL,
    library_id integer NOT NULL,
    path text NOT NULL,
    size bigint NOT NULL,
    mtime double precision NOT NULL,
    format character varying(16),
    duration_ms integer,
    tags jsonb NOT NULL,
    has_cover boolean NOT NULL,
    item_key bigint,
    error text,
    reader smallint DEFAULT '1'::smallint NOT NULL,
    identity jsonb,
    cover jsonb,
    embedded_lyrics character varying(12),
    lyrics character varying(12),
    audio jsonb,
    folder_id integer,
    lyrics_seen jsonb,
    all_tags jsonb,
    error_ignored boolean DEFAULT false NOT NULL
);

CREATE SEQUENCE public.media_files_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.media_files_id_seq OWNED BY public.media_files.id;

CREATE TABLE public.metadata_suggestions (
    id bigint NOT NULL,
    library_id integer NOT NULL,
    item_key bigint NOT NULL,
    kind character varying(10) NOT NULL,
    field character varying(20) NOT NULL,
    value jsonb NOT NULL,
    was jsonb NOT NULL,
    peer_id integer,
    state character varying(10) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    decided_at timestamp with time zone,
    change character varying(10) DEFAULT 'changes'::character varying NOT NULL,
    network boolean DEFAULT false NOT NULL
);

CREATE SEQUENCE public.metadata_suggestions_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.metadata_suggestions_id_seq OWNED BY public.metadata_suggestions.id;

CREATE TABLE public.mixes (
    id integer NOT NULL,
    connection_id integer NOT NULL,
    kind character varying(8) NOT NULL,
    title text NOT NULL,
    look jsonb NOT NULL,
    songs jsonb NOT NULL,
    playlist_id integer,
    picture bytea,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL
);

CREATE SEQUENCE public.mixes_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.mixes_id_seq OWNED BY public.mixes.id;

CREATE TABLE public.moar_added (
    user_id integer NOT NULL,
    library_id integer NOT NULL,
    item_key bigint NOT NULL,
    added_at timestamp with time zone NOT NULL
);

CREATE TABLE public.music_dirs (
    folder_id integer NOT NULL,
    path text NOT NULL,
    mtime double precision NOT NULL
);

CREATE TABLE public.music_folders (
    id integer NOT NULL,
    library_id integer NOT NULL,
    path text NOT NULL,
    name character varying(255) NOT NULL,
    "position" integer DEFAULT 0 NOT NULL,
    scan_auto boolean DEFAULT false NOT NULL,
    new_music boolean DEFAULT true NOT NULL,
    tag_editing boolean DEFAULT false NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    quick_auto boolean DEFAULT false NOT NULL
);

CREATE SEQUENCE public.music_folders_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.music_folders_id_seq OWNED BY public.music_folders.id;

CREATE TABLE public.music_requests (
    id integer NOT NULL,
    user_id integer NOT NULL,
    kind character varying(8) NOT NULL,
    mbid character varying(36) NOT NULL,
    title character varying(500) NOT NULL,
    artist character varying(500),
    release_kind character varying(16),
    tracks integer,
    note text,
    status character varying(12) NOT NULL,
    reply text,
    direct boolean DEFAULT false NOT NULL,
    lidarr_id integer,
    size_bytes bigint,
    created_at timestamp with time zone NOT NULL,
    decided_at timestamp with time zone,
    decided_by integer
);

CREATE SEQUENCE public.music_requests_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.music_requests_id_seq OWNED BY public.music_requests.id;

CREATE TABLE public.network_album_ratings (
    mbid character varying(36) NOT NULL,
    source character varying(24) NOT NULL,
    server character varying(32) NOT NULL,
    rating double precision NOT NULL,
    votes integer NOT NULL,
    url text,
    got_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE public.network_analyses (
    library_id integer NOT NULL,
    item_key bigint NOT NULL,
    key_id character varying(32) NOT NULL,
    audio_id text NOT NULL,
    got_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE public.network_analysis_offers (
    library_id integer NOT NULL,
    item_key bigint NOT NULL,
    key_id character varying(32) NOT NULL,
    audio_id text NOT NULL,
    measures jsonb NOT NULL,
    styles jsonb NOT NULL,
    got_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE public.network_dials (
    dial character varying(16) NOT NULL,
    model character varying(200) NOT NULL,
    server character varying(32) NOT NULL,
    answers integer NOT NULL,
    agreement double precision NOT NULL,
    direction jsonb NOT NULL,
    got_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE public.network_filled (
    library_id integer NOT NULL,
    item_key bigint NOT NULL,
    kind character varying(16) NOT NULL,
    filled_at timestamp with time zone DEFAULT now() NOT NULL,
    given_by character varying(32)
);

CREATE TABLE public.network_popularity (
    mbid character varying(36) NOT NULL,
    server character varying(32) NOT NULL,
    value bigint NOT NULL,
    got_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE public.network_texts (
    key character varying(80) NOT NULL,
    source character varying(24) NOT NULL,
    server character varying(32) NOT NULL,
    language character varying(12) NOT NULL,
    revision character varying(40) NOT NULL,
    sha256 character varying(64) NOT NULL,
    length integer NOT NULL,
    got_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE public.news_feeds (
    id integer NOT NULL,
    user_id integer,
    suggested character varying(32),
    url text NOT NULL,
    title text,
    enabled boolean DEFAULT true NOT NULL,
    etag text,
    last_modified text,
    fetched_at timestamp with time zone,
    error text,
    added_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE SEQUENCE public.news_feeds_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.news_feeds_id_seq OWNED BY public.news_feeds.id;

CREATE TABLE public.news_items (
    id integer NOT NULL,
    feed_id integer NOT NULL,
    guid text NOT NULL,
    title text NOT NULL,
    link text NOT NULL,
    summary text,
    image_url text,
    published_at timestamp with time zone NOT NULL,
    fetched_at timestamp with time zone NOT NULL
);

CREATE SEQUENCE public.news_items_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.news_items_id_seq OWNED BY public.news_items.id;

CREATE TABLE public.nfo_files (
    id bigint NOT NULL,
    library_id integer NOT NULL,
    path text NOT NULL,
    kind character varying(8) NOT NULL,
    size bigint NOT NULL,
    mtime double precision NOT NULL,
    data jsonb NOT NULL,
    error text,
    folder_id integer
);

CREATE SEQUENCE public.nfo_files_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.nfo_files_id_seq OWNED BY public.nfo_files.id;

CREATE TABLE public.notification_states (
    notification_id bigint NOT NULL,
    user_id integer NOT NULL,
    read_at timestamp with time zone,
    dismissed_at timestamp with time zone
);

CREATE TABLE public.notifications (
    id bigint NOT NULL,
    key text NOT NULL,
    user_id integer,
    level character varying(8) NOT NULL,
    title text NOT NULL,
    detail text,
    link text,
    first_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    resolved_at timestamp with time zone,
    hidden_at timestamp with time zone
);

CREATE SEQUENCE public.notifications_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.notifications_id_seq OWNED BY public.notifications.id;

CREATE TABLE public.number_ones (
    chart character varying(16) NOT NULL,
    starts date NOT NULL,
    title text NOT NULL,
    artist text NOT NULL,
    link text,
    page text NOT NULL
);

CREATE TABLE public.open_claims (
    id bigint NOT NULL,
    key character varying(60) NOT NULL,
    server character varying(32) NOT NULL,
    value jsonb NOT NULL,
    fetched_at timestamp with time zone NOT NULL,
    pack character varying(64) NOT NULL,
    got_at timestamp with time zone DEFAULT now() NOT NULL,
    doubted_at timestamp with time zone
);

CREATE SEQUENCE public.open_claims_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.open_claims_id_seq OWNED BY public.open_claims.id;

CREATE TABLE public.open_pictures (
    mbid character varying(36) NOT NULL,
    server character varying(32) NOT NULL,
    value jsonb,
    got_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE public.open_proofs (
    id bigint NOT NULL,
    maker character varying(32) NOT NULL,
    key character varying(60) NOT NULL,
    pack_a character varying(64) NOT NULL,
    pack_b character varying(64) NOT NULL,
    found_at timestamp with time zone DEFAULT now() NOT NULL,
    heard_from character varying(32)
);

CREATE SEQUENCE public.open_proofs_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.open_proofs_id_seq OWNED BY public.open_proofs.id;

CREATE TABLE public.open_servers (
    key_id character varying(32) NOT NULL,
    public_key character varying(64) NOT NULL,
    address text NOT NULL,
    name character varying(120) NOT NULL,
    neighbour boolean DEFAULT false NOT NULL,
    told_by character varying(32),
    added_at timestamp with time zone DEFAULT now() NOT NULL,
    last_reached_at timestamp with time zone,
    silent integer DEFAULT 0 NOT NULL,
    busy_until timestamp with time zone,
    taken integer DEFAULT 0 NOT NULL,
    checked integer DEFAULT 0 NOT NULL,
    mismatches integer DEFAULT 0 NOT NULL,
    checks_that_day integer DEFAULT 0 NOT NULL,
    check_day date,
    ok_since timestamp with time zone,
    stopped_at timestamp with time zone,
    problem text,
    evidence jsonb DEFAULT '[]'::jsonb NOT NULL,
    asked jsonb DEFAULT '{}'::jsonb NOT NULL,
    near integer DEFAULT 0 NOT NULL,
    blocked_at timestamp with time zone,
    buoy_group character varying(64),
    sees_us character varying(20),
    sees_us_at timestamp with time zone
);

CREATE TABLE public.own_artist_pictures (
    library_id integer NOT NULL,
    item_key bigint NOT NULL,
    thumb text,
    art text
);

CREATE TABLE public.own_chosen_pictures (
    library_id integer NOT NULL,
    kind character varying(8) NOT NULL,
    item_key bigint NOT NULL,
    thumb text NOT NULL
);

CREATE TABLE public.own_items (
    id bigint NOT NULL,
    library_id integer NOT NULL,
    kind character varying(8) NOT NULL,
    identity text NOT NULL
);

CREATE SEQUENCE public.own_items_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.own_items_id_seq OWNED BY public.own_items.id;

CREATE TABLE public.own_merges (
    id integer NOT NULL,
    library_id integer NOT NULL,
    kind character varying(8) NOT NULL,
    identity text NOT NULL,
    "into" text NOT NULL,
    title text NOT NULL,
    into_title text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE SEQUENCE public.own_merges_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.own_merges_id_seq OWNED BY public.own_merges.id;

CREATE TABLE public.own_playlists (
    id bigint NOT NULL,
    library_id integer NOT NULL,
    user_id integer NOT NULL,
    title character varying(200) NOT NULL,
    summary text,
    track_keys jsonb DEFAULT '[]'::jsonb NOT NULL,
    pictured_at timestamp with time zone,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE public.own_queues (
    id bigint NOT NULL,
    library_id integer NOT NULL,
    user_id integer NOT NULL,
    version integer NOT NULL,
    selected_item_id bigint,
    shuffled boolean NOT NULL,
    next_item_id bigint NOT NULL,
    items jsonb NOT NULL,
    unshuffled jsonb,
    used_at timestamp with time zone NOT NULL,
    playing jsonb
);

CREATE SEQUENCE public.own_queues_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.own_queues_id_seq OWNED BY public.own_queues.id;

CREATE TABLE public.passkeys (
    id integer NOT NULL,
    user_id integer NOT NULL,
    credential_id bytea NOT NULL,
    public_key bytea NOT NULL,
    sign_count bigint NOT NULL,
    rp_id character varying(255) NOT NULL,
    name character varying(60) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    last_used_at timestamp with time zone
);

CREATE SEQUENCE public.passkeys_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.passkeys_id_seq OWNED BY public.passkeys.id;

CREATE TABLE public.peer_exchanges (
    peer_id integer NOT NULL,
    kind character varying(20) NOT NULL,
    take boolean DEFAULT false NOT NULL,
    give boolean DEFAULT true NOT NULL,
    summary_version character varying(64),
    summary bytea,
    summary_hashes integer DEFAULT 0 NOT NULL,
    said jsonb DEFAULT '{}'::jsonb NOT NULL,
    asked jsonb DEFAULT '{}'::jsonb NOT NULL,
    taken integer DEFAULT 0 NOT NULL,
    taken_at timestamp with time zone,
    checked integer DEFAULT 0 NOT NULL,
    mismatches integer DEFAULT 0 NOT NULL,
    evidence jsonb DEFAULT '[]'::jsonb NOT NULL,
    stopped_at timestamp with time zone,
    problem text,
    looked_at timestamp with time zone,
    to_ask integer
);

CREATE TABLE public.peer_grants (
    id integer NOT NULL,
    peer_id integer NOT NULL,
    person character varying(255) NOT NULL,
    what character varying(32) NOT NULL,
    created_by integer,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    bytes_sent bigint DEFAULT '0'::bigint NOT NULL,
    bytes_day date,
    bytes_today bigint DEFAULT '0'::bigint NOT NULL,
    tracks_sent integer DEFAULT 0 NOT NULL,
    last_used_at timestamp with time zone
);

CREATE SEQUENCE public.peer_grants_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.peer_grants_id_seq OWNED BY public.peer_grants.id;

CREATE TABLE public.peer_invites (
    id integer NOT NULL,
    token_hash character varying(64) NOT NULL,
    note character varying(120),
    created_by integer,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    expires_at timestamp with time zone NOT NULL
);

CREATE SEQUENCE public.peer_invites_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.peer_invites_id_seq OWNED BY public.peer_invites.id;

CREATE TABLE public.peer_libraries (
    peer_id integer NOT NULL,
    name character varying(255) NOT NULL,
    version character varying(64),
    synced_version character varying(64),
    synced_at timestamp with time zone,
    checked_at timestamp with time zone,
    artists integer DEFAULT 0 NOT NULL,
    albums integer DEFAULT 0 NOT NULL,
    tracks integer DEFAULT 0 NOT NULL,
    doubles integer DEFAULT 0 NOT NULL,
    problem text,
    analysed integer DEFAULT 0 NOT NULL,
    analysis_note text
);

CREATE TABLE public.peer_metadata (
    peer_id integer NOT NULL,
    take boolean DEFAULT false NOT NULL,
    summary_version character varying(64),
    summary bytea,
    summary_hashes integer DEFAULT 0 NOT NULL,
    taken integer DEFAULT 0 NOT NULL,
    taken_at timestamp with time zone,
    checked integer DEFAULT 0 NOT NULL,
    mismatches integer DEFAULT 0 NOT NULL,
    evidence jsonb DEFAULT '[]'::jsonb NOT NULL,
    stopped_at timestamp with time zone,
    problem text,
    kept_at timestamp with time zone
);

CREATE TABLE public.peer_nonces (
    peer_id integer NOT NULL,
    nonce character varying(64) NOT NULL,
    seen_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE public.peer_shares (
    id integer NOT NULL,
    peer_id integer NOT NULL,
    user_id integer NOT NULL,
    offered_at timestamp with time zone DEFAULT now() NOT NULL,
    accepted_at timestamp with time zone
);

CREATE SEQUENCE public.peer_shares_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.peer_shares_id_seq OWNED BY public.peer_shares.id;

CREATE TABLE public.peers (
    id integer NOT NULL,
    name character varying(120) NOT NULL,
    address text NOT NULL,
    key_id character varying(32) NOT NULL,
    public_key character varying(64) NOT NULL,
    invited boolean NOT NULL,
    requests_per_hour integer DEFAULT 600 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    key_changed_at timestamp with time zone,
    last_heard_at timestamp with time zone,
    last_reached_at timestamp with time zone,
    stream_mb_per_day integer DEFAULT 2000 NOT NULL,
    reply_ms integer,
    busy_until timestamp with time zone,
    shows_people boolean DEFAULT false NOT NULL,
    offer jsonb,
    offer_at timestamp with time zone
);

CREATE SEQUENCE public.peers_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.peers_id_seq OWNED BY public.peers.id;

CREATE TABLE public.play_sessions (
    id bigint NOT NULL,
    library_id integer NOT NULL,
    user_id integer NOT NULL,
    session_key character varying(64) NOT NULL,
    item_key bigint NOT NULL,
    started_at timestamp with time zone NOT NULL,
    last_seen_at timestamp with time zone NOT NULL,
    ended_at timestamp with time zone,
    max_offset_ms integer NOT NULL,
    duration_ms integer,
    client text,
    address character varying(64),
    network character varying(8),
    location text,
    country_code character varying(2),
    continent_code character varying(2)
);

CREATE SEQUENCE public.play_sessions_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.play_sessions_id_seq OWNED BY public.play_sessions.id;

CREATE TABLE public.playlist_art_presets (
    id integer NOT NULL,
    library_id integer NOT NULL,
    name character varying(80) NOT NULL,
    style jsonb NOT NULL,
    "position" integer DEFAULT 0 NOT NULL,
    is_default boolean DEFAULT false NOT NULL,
    for_gigs boolean DEFAULT false NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE SEQUENCE public.playlist_art_presets_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.playlist_art_presets_id_seq OWNED BY public.playlist_art_presets.id;

CREATE TABLE public.playlists (
    id integer NOT NULL,
    connection_id integer NOT NULL,
    name character varying(200) NOT NULL,
    description text,
    definition jsonb NOT NULL,
    display jsonb NOT NULL,
    schedule character varying(16) NOT NULL,
    playlist_key bigint,
    status character varying(16) NOT NULL,
    error text,
    last_result jsonb NOT NULL,
    last_built_at timestamp with time zone,
    next_run_at timestamp with time zone,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    song_keys jsonb DEFAULT '[]'::jsonb NOT NULL,
    art jsonb DEFAULT '{}'::jsonb NOT NULL
);

CREATE SEQUENCE public.playlists_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.playlists_id_seq OWNED BY public.playlists.id;

CREATE TABLE public.plex_sonic_tracks (
    id bigint NOT NULL,
    library_id integer NOT NULL,
    item_key bigint NOT NULL,
    mbid character varying(64),
    file_path text,
    artist text,
    album text,
    title text NOT NULL,
    duration_ms integer,
    asked_at timestamp with time zone
);

CREATE SEQUENCE public.plex_sonic_tracks_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.plex_sonic_tracks_id_seq OWNED BY public.plex_sonic_tracks.id;

CREATE TABLE public.plex_track_harvests (
    library_id integer NOT NULL,
    artist_item_key bigint NOT NULL,
    tracks integer NOT NULL,
    asked integer NOT NULL,
    neighbours integer NOT NULL,
    harvested_at timestamp with time zone NOT NULL
);

CREATE TABLE public.plex_track_neighbours (
    track_id bigint NOT NULL,
    neighbour_id bigint NOT NULL,
    "position" smallint NOT NULL,
    distance double precision
);

CREATE TABLE public.radio_stations (
    id integer NOT NULL,
    connection_id integer NOT NULL,
    name character varying(60) NOT NULL,
    picture integer DEFAULT 0 NOT NULL,
    spec jsonb NOT NULL,
    rules jsonb NOT NULL,
    ready_made character varying(16),
    "position" integer DEFAULT 0 NOT NULL,
    created_at timestamp with time zone NOT NULL,
    picture_preset integer,
    picture_colours jsonb
);

CREATE SEQUENCE public.radio_stations_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.radio_stations_id_seq OWNED BY public.radio_stations.id;

CREATE TABLE public.rate_gates (
    name character varying(32) NOT NULL,
    next_at timestamp with time zone NOT NULL
);

CREATE TABLE public.rating_events (
    id bigint NOT NULL,
    user_id integer NOT NULL,
    library_id integer NOT NULL,
    item_key bigint NOT NULL,
    item_type character varying(8) NOT NULL,
    old_rating double precision,
    new_rating double precision,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    undone_at timestamp with time zone,
    old_rated_at timestamp with time zone
);

CREATE SEQUENCE public.rating_events_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.rating_events_id_seq OWNED BY public.rating_events.id;

CREATE TABLE public.release_groups (
    artist_mbid character varying(36) NOT NULL,
    mbid character varying(36) NOT NULL,
    title text NOT NULL,
    title_norm text NOT NULL,
    kind character varying(16) NOT NULL,
    primary_type character varying(32),
    secondary_types jsonb NOT NULL,
    first_release_date character varying(10),
    released date
);

CREATE TABLE public.said (
    key character varying(64) NOT NULL,
    server character varying(32) NOT NULL,
    value jsonb NOT NULL,
    got_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE public.saved_sessions (
    id integer NOT NULL,
    user_id integer NOT NULL,
    connection_id integer NOT NULL,
    label character varying(500),
    source jsonb,
    queue_id bigint NOT NULL,
    item_id bigint NOT NULL,
    "position" double precision NOT NULL,
    songs jsonb NOT NULL,
    created_at timestamp with time zone NOT NULL,
    station jsonb
);

CREATE SEQUENCE public.saved_sessions_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.saved_sessions_id_seq OWNED BY public.saved_sessions.id;

CREATE TABLE public.scrobble_targets (
    id integer NOT NULL,
    user_id integer NOT NULL,
    kind character varying(16) NOT NULL,
    service character varying(24) NOT NULL,
    api_url text NOT NULL,
    token_enc text NOT NULL,
    username character varying(255),
    enabled_at timestamp with time zone NOT NULL,
    submitted_through_id bigint NOT NULL,
    sent_count integer NOT NULL,
    last_submitted_at timestamp with time zone,
    last_error text,
    paused boolean NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE SEQUENCE public.scrobble_targets_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.scrobble_targets_id_seq OWNED BY public.scrobble_targets.id;

CREATE TABLE public.scrobbled_artist_choices (
    user_id integer NOT NULL,
    artist_key text NOT NULL,
    name text NOT NULL,
    hidden boolean DEFAULT false NOT NULL,
    library_id integer,
    item_key bigint,
    to_key text,
    chosen_at timestamp with time zone NOT NULL
);

CREATE TABLE public.service_use (
    day date NOT NULL,
    service character varying(30) NOT NULL,
    requests bigint NOT NULL,
    bytes bigint NOT NULL,
    last_at timestamp with time zone NOT NULL
);

CREATE TABLE public.sessions (
    id character varying(64) NOT NULL,
    user_id integer NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    last_seen_at timestamp with time zone DEFAULT now() NOT NULL,
    expires_at timestamp with time zone NOT NULL,
    user_agent character varying(512)
);

CREATE TABLE public.share_links (
    id integer NOT NULL,
    user_id integer NOT NULL,
    connection_id integer NOT NULL,
    kind character varying(8) NOT NULL,
    item_key bigint NOT NULL,
    title text NOT NULL,
    subtitle text,
    created_at timestamp with time zone NOT NULL,
    expires_at timestamp with time zone,
    revoked_at timestamp with time zone,
    plays integer DEFAULT 0 NOT NULL,
    songs jsonb,
    look jsonb,
    picture bytea,
    token_hash character varying(64) NOT NULL,
    token_enc text NOT NULL,
    opens integer DEFAULT 0 NOT NULL,
    last_opened_at timestamp with time zone,
    listened_s bigint DEFAULT '0'::bigint NOT NULL,
    bytes_sent bigint DEFAULT '0'::bigint NOT NULL,
    bytes_day date,
    bytes_today bigint DEFAULT '0'::bigint NOT NULL
);

CREATE SEQUENCE public.share_links_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.share_links_id_seq OWNED BY public.share_links.id;

CREATE TABLE public.share_play_starts (
    link_id integer NOT NULL,
    track integer NOT NULL,
    visitor character varying(32) NOT NULL,
    started_at timestamp with time zone NOT NULL
);

CREATE TABLE public.share_visitors (
    link_id integer NOT NULL,
    visitor character varying(32) NOT NULL,
    country_code character varying(2),
    first_at timestamp with time zone NOT NULL,
    last_at timestamp with time zone NOT NULL,
    opened_at timestamp with time zone
);

CREATE TABLE public.shared_items (
    library_id integer NOT NULL,
    item_key bigint NOT NULL,
    peer_id integer NOT NULL,
    kind character varying(8) NOT NULL,
    remote_key bigint NOT NULL,
    suffix character varying(8),
    seen_at timestamp with time zone NOT NULL
);

CREATE TABLE public.similar_artists (
    library_id integer NOT NULL,
    artist_item_key bigint NOT NULL,
    "position" integer NOT NULL,
    name character varying(255) NOT NULL
);

CREATE TABLE public.skipped_albums (
    user_id integer NOT NULL,
    library_id integer NOT NULL,
    item_key bigint NOT NULL,
    skipped_at timestamp with time zone NOT NULL
);

CREATE TABLE public.song_covers (
    artist_key text NOT NULL,
    title_norm text NOT NULL,
    status character varying(12) NOT NULL,
    original_artist text,
    original_title text,
    performance_url text,
    original_url text,
    source character varying(24) NOT NULL,
    tried character varying(64) NOT NULL,
    requests smallint NOT NULL,
    error text,
    checked_at timestamp with time zone NOT NULL,
    original_artist_key text,
    original_title_norm text,
    mbid character varying(36),
    original_artist_mbid character varying(36)
);

CREATE TABLE public.sonic_follow_rounds (
    id bigint NOT NULL,
    user_id integer NOT NULL,
    library_id integer NOT NULL,
    kind character varying(32) NOT NULL,
    item_key bigint NOT NULL,
    plex_key bigint NOT NULL,
    ours_key bigint NOT NULL,
    plex_first boolean NOT NULL,
    genres jsonb NOT NULL,
    choice character varying(16),
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    plex_odd boolean DEFAULT false NOT NULL,
    ours_odd boolean DEFAULT false NOT NULL
);

CREATE SEQUENCE public.sonic_follow_rounds_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.sonic_follow_rounds_id_seq OWNED BY public.sonic_follow_rounds.id;

CREATE TABLE public.sonic_hear_rounds (
    id bigint NOT NULL,
    user_id integer NOT NULL,
    library_id integer NOT NULL,
    name text NOT NULL,
    item_key bigint NOT NULL,
    audio_id text NOT NULL,
    at integer NOT NULL,
    guess smallint NOT NULL,
    heard boolean,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE SEQUENCE public.sonic_hear_rounds_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.sonic_hear_rounds_id_seq OWNED BY public.sonic_hear_rounds.id;

CREATE TABLE public.sonic_heavier_rounds (
    id bigint NOT NULL,
    user_id integer NOT NULL,
    library_id integer NOT NULL,
    a_key bigint NOT NULL,
    b_key bigint NOT NULL,
    a_audio text NOT NULL,
    b_audio text NOT NULL,
    choice character varying(16),
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    dial character varying(16) DEFAULT 'heavy'::character varying NOT NULL
);

CREATE SEQUENCE public.sonic_heavier_rounds_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.sonic_heavier_rounds_id_seq OWNED BY public.sonic_heavier_rounds.id;

CREATE TABLE public.sonic_imports (
    library_id integer NOT NULL,
    imported_at timestamp with time zone NOT NULL,
    file_changed double precision,
    analysis_version integer NOT NULL,
    in_file integer NOT NULL,
    unreadable integer NOT NULL,
    tracks integer NOT NULL,
    matched integer NOT NULL,
    problem text,
    dials jsonb DEFAULT '{}'::jsonb NOT NULL,
    revision integer DEFAULT 0 NOT NULL
);

CREATE TABLE public.sonic_neighbours (
    library_id integer NOT NULL,
    artist_item_key bigint NOT NULL,
    neighbour_item_key bigint NOT NULL,
    rank smallint
);

CREATE TABLE public.sonic_own_dials (
    id bigint NOT NULL,
    library_id integer NOT NULL,
    slug character varying(16) NOT NULL,
    low text NOT NULL,
    high text NOT NULL,
    low_artists jsonb NOT NULL,
    high_artists jsonb NOT NULL,
    low_examples jsonb NOT NULL,
    high_examples jsonb NOT NULL,
    state jsonb DEFAULT '{}'::jsonb NOT NULL,
    created_by integer,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE SEQUENCE public.sonic_own_dials_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.sonic_own_dials_id_seq OWNED BY public.sonic_own_dials.id;

CREATE TABLE public.sonic_scans (
    library_id integer NOT NULL,
    scanned_at timestamp with time zone NOT NULL,
    artists integer DEFAULT 0 NOT NULL,
    links integer DEFAULT 0 NOT NULL
);

CREATE TABLE public.sync_runs (
    id integer NOT NULL,
    connection_id integer NOT NULL,
    kind character varying(16) NOT NULL,
    trigger character varying(16) NOT NULL,
    status character varying(16) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    started_at timestamp with time zone,
    finished_at timestamp with time zone,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    progress jsonb NOT NULL,
    stats jsonb NOT NULL,
    error text
);

CREATE SEQUENCE public.sync_runs_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.sync_runs_id_seq OWNED BY public.sync_runs.id;

CREATE TABLE public.tag_change_sets (
    id bigint NOT NULL,
    library_id integer NOT NULL,
    user_id integer,
    kind character varying(8) NOT NULL,
    description text NOT NULL,
    status character varying(16) NOT NULL,
    error text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    applied_at timestamp with time zone,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    stop_requested character varying(8)
);

CREATE SEQUENCE public.tag_change_sets_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.tag_change_sets_id_seq OWNED BY public.tag_change_sets.id;

CREATE TABLE public.tag_changes (
    id bigint NOT NULL,
    change_set_id bigint NOT NULL,
    media_file_id bigint,
    path text NOT NULL,
    item_key bigint,
    field character varying(260) NOT NULL,
    old_value jsonb,
    new_value jsonb,
    status character varying(16) NOT NULL,
    error text,
    undoes_id bigint,
    folder_id integer
);

CREATE SEQUENCE public.tag_changes_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.tag_changes_id_seq OWNED BY public.tag_changes.id;

CREATE TABLE public.tag_snapshots (
    media_file_id bigint NOT NULL,
    path text NOT NULL,
    tags jsonb NOT NULL,
    taken_at timestamp with time zone DEFAULT now() NOT NULL
);

CREATE TABLE public.tags (
    id integer NOT NULL,
    library_id integer NOT NULL,
    kind character varying(16) NOT NULL,
    name character varying(255) NOT NULL
);

CREATE SEQUENCE public.tags_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.tags_id_seq OWNED BY public.tags.id;

CREATE TABLE public.today_checks (
    key text NOT NULL,
    checked_at timestamp with time zone NOT NULL,
    error text
);

CREATE TABLE public.today_pages (
    source character varying(16) NOT NULL,
    day character varying(5) NOT NULL,
    items jsonb NOT NULL,
    fetched_at timestamp with time zone NOT NULL
);

CREATE TABLE public.top_seen (
    user_id integer NOT NULL,
    kind character varying(8) NOT NULL,
    items jsonb NOT NULL,
    last_listen_id bigint,
    updated_at timestamp with time zone NOT NULL
);

CREATE TABLE public.track_analyses (
    library_id integer NOT NULL,
    item_key bigint NOT NULL,
    audio_id text NOT NULL,
    measures jsonb NOT NULL,
    styles jsonb NOT NULL,
    heavy double precision,
    energy double precision,
    curves jsonb,
    own jsonb
);

CREATE TABLE public.track_instruments (
    library_id integer NOT NULL,
    audio_id text NOT NULL,
    name text NOT NULL,
    share double precision NOT NULL,
    peak double precision NOT NULL,
    along text NOT NULL
);

CREATE TABLE public.track_intros (
    library_id integer NOT NULL,
    item_key bigint NOT NULL,
    leading_silence_ms integer NOT NULL,
    analysed_at timestamp with time zone NOT NULL
);

CREATE TABLE public.track_lyrics (
    media_file_id bigint NOT NULL,
    library_id integer NOT NULL,
    status character varying(16) NOT NULL,
    synced text,
    plain text,
    lrclib_id bigint,
    existing_lrc text,
    existing_txt text,
    existing_embedded text,
    embeddable boolean NOT NULL,
    error text,
    looked_up_at timestamp with time zone NOT NULL,
    lyricsfile text,
    word_synced boolean DEFAULT false NOT NULL,
    existing_lyricsfile text
);

CREATE TABLE public.tracks (
    album_item_key bigint,
    artist_item_key bigint,
    disc integer,
    number integer,
    duration_ms integer,
    original_title text,
    title_norm text NOT NULL,
    part_key text,
    file_path text,
    library_id integer NOT NULL,
    item_key bigint NOT NULL,
    section_key character varying(16) NOT NULL,
    guid text,
    mbid character varying(64),
    title text NOT NULL,
    title_sort text,
    summary text,
    thumb text,
    art text,
    added_at timestamp with time zone,
    plex_updated_at timestamp with time zone,
    popularity bigint,
    last_seen_at timestamp with time zone NOT NULL,
    artist_key text,
    file_size bigint,
    title_core text,
    file_format text GENERATED ALWAYS AS (lower("substring"(file_path, '\.([A-Za-z0-9]+)$'::text))) STORED,
    live_title boolean GENERATED ALWAYS AS ((title ~* '[(\[-]\s*live\M'::text)) STORED,
    cover_of_tag text,
    cover_of text,
    cover_of_tag_mbid character varying(36),
    cover_of_mbid character varying(36)
);

CREATE TABLE public.user_achievements (
    user_id integer NOT NULL,
    achievement character varying(64) NOT NULL,
    unlocked_at timestamp with time zone NOT NULL,
    seen_at timestamp with time zone
);

CREATE TABLE public.user_identities (
    id integer NOT NULL,
    user_id integer NOT NULL,
    issuer character varying(255) NOT NULL,
    subject character varying(255) NOT NULL,
    email character varying(320),
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    last_used_at timestamp with time zone
);

CREATE SEQUENCE public.user_identities_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.user_identities_id_seq OWNED BY public.user_identities.id;

CREATE TABLE public.user_item_state (
    user_id integer NOT NULL,
    library_id integer NOT NULL,
    item_key bigint NOT NULL,
    item_type character varying(8) NOT NULL,
    section_key character varying(16) NOT NULL,
    user_rating double precision,
    view_count integer NOT NULL,
    skip_count integer NOT NULL,
    last_viewed_at timestamp with time zone,
    last_rated_at timestamp with time zone,
    seen_at timestamp with time zone NOT NULL,
    listens integer DEFAULT 0 NOT NULL,
    last_listened_at timestamp with time zone
);

CREATE TABLE public.user_section_syncs (
    connection_id integer NOT NULL,
    section_key character varying(16) NOT NULL,
    last_full_sync_at timestamp with time zone,
    last_sync_started_at timestamp with time zone
);

CREATE TABLE public.users (
    id integer NOT NULL,
    plex_account_id bigint,
    plex_uuid character varying(64),
    username character varying(255) NOT NULL,
    email character varying(320),
    thumb_url text,
    plex_token_enc text NOT NULL,
    is_admin boolean NOT NULL,
    last_login_at timestamp with time zone,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    preferences jsonb DEFAULT '{}'::jsonb NOT NULL,
    music_permission jsonb,
    password_hash text
);

CREATE SEQUENCE public.users_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

ALTER SEQUENCE public.users_id_seq OWNED BY public.users.id;

ALTER TABLE ONLY public.app_passwords ALTER COLUMN id SET DEFAULT nextval('public.app_passwords_id_seq'::regclass);

ALTER TABLE ONLY public.artist_picture_versions ALTER COLUMN id SET DEFAULT nextval('public.artist_picture_versions_id_seq'::regclass);

ALTER TABLE ONLY public.artwork_jobs ALTER COLUMN id SET DEFAULT nextval('public.artwork_jobs_id_seq'::regclass);

ALTER TABLE ONLY public.claims ALTER COLUMN id SET DEFAULT nextval('public.claims_id_seq'::regclass);

ALTER TABLE ONLY public.collections ALTER COLUMN id SET DEFAULT nextval('public.collections_id_seq'::regclass);

ALTER TABLE ONLY public.file_scans ALTER COLUMN id SET DEFAULT nextval('public.file_scans_id_seq'::regclass);

ALTER TABLE ONLY public.folder_images ALTER COLUMN id SET DEFAULT nextval('public.folder_images_id_seq'::regclass);

ALTER TABLE ONLY public.folder_videos ALTER COLUMN id SET DEFAULT nextval('public.folder_videos_id_seq'::regclass);

ALTER TABLE ONLY public.game_rounds ALTER COLUMN id SET DEFAULT nextval('public.game_rounds_id_seq'::regclass);

ALTER TABLE ONLY public.gigs ALTER COLUMN id SET DEFAULT nextval('public.gigs_id_seq'::regclass);

ALTER TABLE ONLY public.invites ALTER COLUMN id SET DEFAULT nextval('public.invites_id_seq'::regclass);

ALTER TABLE ONLY public.libraries ALTER COLUMN id SET DEFAULT nextval('public.libraries_id_seq'::regclass);

ALTER TABLE ONLY public.library_connections ALTER COLUMN id SET DEFAULT nextval('public.library_connections_id_seq'::regclass);

ALTER TABLE ONLY public.listen_imports ALTER COLUMN id SET DEFAULT nextval('public.listen_imports_id_seq'::regclass);

ALTER TABLE ONLY public.listens ALTER COLUMN id SET DEFAULT nextval('public.listens_id_seq'::regclass);

ALTER TABLE ONLY public.live_feeds ALTER COLUMN id SET DEFAULT nextval('public.live_feeds_id_seq'::regclass);

ALTER TABLE ONLY public.live_shows ALTER COLUMN id SET DEFAULT nextval('public.live_shows_id_seq'::regclass);

ALTER TABLE ONLY public.media_files ALTER COLUMN id SET DEFAULT nextval('public.media_files_id_seq'::regclass);

ALTER TABLE ONLY public.metadata_suggestions ALTER COLUMN id SET DEFAULT nextval('public.metadata_suggestions_id_seq'::regclass);

ALTER TABLE ONLY public.mixes ALTER COLUMN id SET DEFAULT nextval('public.mixes_id_seq'::regclass);

ALTER TABLE ONLY public.music_folders ALTER COLUMN id SET DEFAULT nextval('public.music_folders_id_seq'::regclass);

ALTER TABLE ONLY public.music_requests ALTER COLUMN id SET DEFAULT nextval('public.music_requests_id_seq'::regclass);

ALTER TABLE ONLY public.news_feeds ALTER COLUMN id SET DEFAULT nextval('public.news_feeds_id_seq'::regclass);

ALTER TABLE ONLY public.news_items ALTER COLUMN id SET DEFAULT nextval('public.news_items_id_seq'::regclass);

ALTER TABLE ONLY public.nfo_files ALTER COLUMN id SET DEFAULT nextval('public.nfo_files_id_seq'::regclass);

ALTER TABLE ONLY public.notifications ALTER COLUMN id SET DEFAULT nextval('public.notifications_id_seq'::regclass);

ALTER TABLE ONLY public.open_claims ALTER COLUMN id SET DEFAULT nextval('public.open_claims_id_seq'::regclass);

ALTER TABLE ONLY public.open_proofs ALTER COLUMN id SET DEFAULT nextval('public.open_proofs_id_seq'::regclass);

ALTER TABLE ONLY public.own_items ALTER COLUMN id SET DEFAULT nextval('public.own_items_id_seq'::regclass);

ALTER TABLE ONLY public.own_merges ALTER COLUMN id SET DEFAULT nextval('public.own_merges_id_seq'::regclass);

ALTER TABLE ONLY public.own_queues ALTER COLUMN id SET DEFAULT nextval('public.own_queues_id_seq'::regclass);

ALTER TABLE ONLY public.passkeys ALTER COLUMN id SET DEFAULT nextval('public.passkeys_id_seq'::regclass);

ALTER TABLE ONLY public.peer_grants ALTER COLUMN id SET DEFAULT nextval('public.peer_grants_id_seq'::regclass);

ALTER TABLE ONLY public.peer_invites ALTER COLUMN id SET DEFAULT nextval('public.peer_invites_id_seq'::regclass);

ALTER TABLE ONLY public.peer_shares ALTER COLUMN id SET DEFAULT nextval('public.peer_shares_id_seq'::regclass);

ALTER TABLE ONLY public.peers ALTER COLUMN id SET DEFAULT nextval('public.peers_id_seq'::regclass);

ALTER TABLE ONLY public.play_sessions ALTER COLUMN id SET DEFAULT nextval('public.play_sessions_id_seq'::regclass);

ALTER TABLE ONLY public.playlist_art_presets ALTER COLUMN id SET DEFAULT nextval('public.playlist_art_presets_id_seq'::regclass);

ALTER TABLE ONLY public.playlists ALTER COLUMN id SET DEFAULT nextval('public.playlists_id_seq'::regclass);

ALTER TABLE ONLY public.plex_sonic_tracks ALTER COLUMN id SET DEFAULT nextval('public.plex_sonic_tracks_id_seq'::regclass);

ALTER TABLE ONLY public.radio_stations ALTER COLUMN id SET DEFAULT nextval('public.radio_stations_id_seq'::regclass);

ALTER TABLE ONLY public.rating_events ALTER COLUMN id SET DEFAULT nextval('public.rating_events_id_seq'::regclass);

ALTER TABLE ONLY public.saved_sessions ALTER COLUMN id SET DEFAULT nextval('public.saved_sessions_id_seq'::regclass);

ALTER TABLE ONLY public.scrobble_targets ALTER COLUMN id SET DEFAULT nextval('public.scrobble_targets_id_seq'::regclass);

ALTER TABLE ONLY public.share_links ALTER COLUMN id SET DEFAULT nextval('public.share_links_id_seq'::regclass);

ALTER TABLE ONLY public.sonic_follow_rounds ALTER COLUMN id SET DEFAULT nextval('public.sonic_follow_rounds_id_seq'::regclass);

ALTER TABLE ONLY public.sonic_hear_rounds ALTER COLUMN id SET DEFAULT nextval('public.sonic_hear_rounds_id_seq'::regclass);

ALTER TABLE ONLY public.sonic_heavier_rounds ALTER COLUMN id SET DEFAULT nextval('public.sonic_heavier_rounds_id_seq'::regclass);

ALTER TABLE ONLY public.sonic_own_dials ALTER COLUMN id SET DEFAULT nextval('public.sonic_own_dials_id_seq'::regclass);

ALTER TABLE ONLY public.sync_runs ALTER COLUMN id SET DEFAULT nextval('public.sync_runs_id_seq'::regclass);

ALTER TABLE ONLY public.tag_change_sets ALTER COLUMN id SET DEFAULT nextval('public.tag_change_sets_id_seq'::regclass);

ALTER TABLE ONLY public.tag_changes ALTER COLUMN id SET DEFAULT nextval('public.tag_changes_id_seq'::regclass);

ALTER TABLE ONLY public.tags ALTER COLUMN id SET DEFAULT nextval('public.tags_id_seq'::regclass);

ALTER TABLE ONLY public.user_identities ALTER COLUMN id SET DEFAULT nextval('public.user_identities_id_seq'::regclass);

ALTER TABLE ONLY public.users ALTER COLUMN id SET DEFAULT nextval('public.users_id_seq'::regclass);

ALTER TABLE ONLY public.about_texts
    ADD CONSTRAINT pk_about_texts PRIMARY KEY (key, source);

ALTER TABLE ONLY public.agreed_claims
    ADD CONSTRAINT pk_agreed_claims PRIMARY KEY (key);

ALTER TABLE ONLY public.album_colours
    ADD CONSTRAINT pk_album_colours PRIMARY KEY (library_id, item_key);

ALTER TABLE ONLY public.album_covers
    ADD CONSTRAINT pk_album_covers PRIMARY KEY (library_id, item_key);

ALTER TABLE ONLY public.album_ratings
    ADD CONSTRAINT pk_album_ratings PRIMARY KEY (mbid, source);

ALTER TABLE ONLY public.albums
    ADD CONSTRAINT pk_albums PRIMARY KEY (library_id, item_key);

ALTER TABLE ONLY public.app_passwords
    ADD CONSTRAINT pk_app_passwords PRIMARY KEY (id);

ALTER TABLE ONLY public.app_play_queues
    ADD CONSTRAINT pk_app_play_queues PRIMARY KEY (user_id, library_id);

ALTER TABLE ONLY public.app_sign_ins
    ADD CONSTRAINT pk_app_sign_ins PRIMARY KEY (code_hash);

ALTER TABLE ONLY public.app_time
    ADD CONSTRAINT pk_app_time PRIMARY KEY (user_id, day);

ALTER TABLE ONLY public.artist_areas
    ADD CONSTRAINT pk_artist_areas PRIMARY KEY (key);

ALTER TABLE ONLY public.artist_artwork
    ADD CONSTRAINT pk_artist_artwork PRIMARY KEY (library_id, item_key);

ALTER TABLE ONLY public.artist_day_checks
    ADD CONSTRAINT pk_artist_day_checks PRIMARY KEY (mbid);

ALTER TABLE ONLY public.artist_days
    ADD CONSTRAINT pk_artist_days PRIMARY KEY (mbid, kind);

ALTER TABLE ONLY public.artist_picture_counts
    ADD CONSTRAINT pk_artist_picture_counts PRIMARY KEY (mbid, kind, picture_id);

ALTER TABLE ONLY public.artist_picture_versions
    ADD CONSTRAINT pk_artist_picture_versions PRIMARY KEY (id);

ALTER TABLE ONLY public.artist_release_checks
    ADD CONSTRAINT pk_artist_release_checks PRIMARY KEY (artist_mbid);

ALTER TABLE ONLY public.artists
    ADD CONSTRAINT pk_artists PRIMARY KEY (library_id, item_key);

ALTER TABLE ONLY public.artwork_jobs
    ADD CONSTRAINT pk_artwork_jobs PRIMARY KEY (id);

ALTER TABLE ONLY public.band_members
    ADD CONSTRAINT pk_band_members PRIMARY KEY (mbid);

ALTER TABLE ONLY public.bookmarks
    ADD CONSTRAINT pk_bookmarks PRIMARY KEY (user_id, library_id, item_key);

ALTER TABLE ONLY public.brought_facts
    ADD CONSTRAINT pk_brought_facts PRIMARY KEY (library_id, item_key);

ALTER TABLE ONLY public.brought_release_types
    ADD CONSTRAINT pk_brought_release_types PRIMARY KEY (library_id, item_key);

ALTER TABLE ONLY public.census_heard
    ADD CONSTRAINT pk_census_heard PRIMARY KEY (key_id);

ALTER TABLE ONLY public.census_records
    ADD CONSTRAINT pk_census_records PRIMARY KEY (key_id);

ALTER TABLE ONLY public.census_vouches
    ADD CONSTRAINT pk_census_vouches PRIMARY KEY (key_id, by);

ALTER TABLE ONLY public.claim_packs
    ADD CONSTRAINT pk_claim_packs PRIMARY KEY (hash);

ALTER TABLE ONLY public.claims
    ADD CONSTRAINT pk_claims PRIMARY KEY (id);

ALTER TABLE ONLY public.collections
    ADD CONSTRAINT pk_collections PRIMARY KEY (id);

ALTER TABLE ONLY public.discover_art
    ADD CONSTRAINT pk_discover_art PRIMARY KEY (artist_key);

ALTER TABLE ONLY public.file_fingerprints
    ADD CONSTRAINT pk_file_fingerprints PRIMARY KEY (media_file_id);

ALTER TABLE ONLY public.file_scans
    ADD CONSTRAINT pk_file_scans PRIMARY KEY (id);

ALTER TABLE ONLY public.folder_images
    ADD CONSTRAINT pk_folder_images PRIMARY KEY (id);

ALTER TABLE ONLY public.folder_videos
    ADD CONSTRAINT pk_folder_videos PRIMARY KEY (id);

ALTER TABLE ONLY public.friend_covers
    ADD CONSTRAINT pk_friend_covers PRIMARY KEY (peer_id, mbid);

ALTER TABLE ONLY public.friend_pictures
    ADD CONSTRAINT pk_friend_pictures PRIMARY KEY (peer_id, mbid);

ALTER TABLE ONLY public.friend_words
    ADD CONSTRAINT pk_friend_words PRIMARY KEY (peer_id, key);

ALTER TABLE ONLY public.game_rounds
    ADD CONSTRAINT pk_game_rounds PRIMARY KEY (id);

ALTER TABLE ONLY public.game_stats
    ADD CONSTRAINT pk_game_stats PRIMARY KEY (user_id, mode);

ALTER TABLE ONLY public.gig_places
    ADD CONSTRAINT pk_gig_places PRIMARY KEY (key);

ALTER TABLE ONLY public.gig_playlists
    ADD CONSTRAINT pk_gig_playlists PRIMARY KEY (user_id, kind, ref);

ALTER TABLE ONLY public.gig_records
    ADD CONSTRAINT pk_gig_records PRIMARY KEY (key_id);

ALTER TABLE ONLY public.gigs
    ADD CONSTRAINT pk_gigs PRIMARY KEY (id);

ALTER TABLE ONLY public.hidden_releases
    ADD CONSTRAINT pk_hidden_releases PRIMARY KEY (user_id, mbid);

ALTER TABLE ONLY public.hidden_songs
    ADD CONSTRAINT pk_hidden_songs PRIMARY KEY (user_id, library_id, item_key);

ALTER TABLE ONLY public.hidden_suggestions
    ADD CONSTRAINT pk_hidden_suggestions PRIMARY KEY (user_id, artist_key);

ALTER TABLE ONLY public.history_cursors
    ADD CONSTRAINT pk_history_cursors PRIMARY KEY (connection_id, section_key);

ALTER TABLE ONLY public.image_search_cache
    ADD CONSTRAINT pk_image_search_cache PRIMARY KEY (query);

ALTER TABLE ONLY public.instance_settings
    ADD CONSTRAINT pk_instance_settings PRIMARY KEY (key);

ALTER TABLE ONLY public.invites
    ADD CONSTRAINT pk_invites PRIMARY KEY (id);

ALTER TABLE ONLY public.item_tags
    ADD CONSTRAINT pk_item_tags PRIMARY KEY (library_id, item_key, tag_id);

ALTER TABLE ONLY public.libraries
    ADD CONSTRAINT pk_libraries PRIMARY KEY (id);

ALTER TABLE ONLY public.library_connections
    ADD CONSTRAINT pk_library_connections PRIMARY KEY (id);

ALTER TABLE ONLY public.library_sections
    ADD CONSTRAINT pk_library_sections PRIMARY KEY (library_id, section_key);

ALTER TABLE ONLY public.listen_imports
    ADD CONSTRAINT pk_listen_imports PRIMARY KEY (id);

ALTER TABLE ONLY public.listenbrainz_links
    ADD CONSTRAINT pk_listenbrainz_links PRIMARY KEY (user_id);

ALTER TABLE ONLY public.listens
    ADD CONSTRAINT pk_listens PRIMARY KEY (id);

ALTER TABLE ONLY public.live_feeds
    ADD CONSTRAINT pk_live_feeds PRIMARY KEY (id);

ALTER TABLE ONLY public.live_hidden
    ADD CONSTRAINT pk_live_hidden PRIMARY KEY (user_id, key);

ALTER TABLE ONLY public.live_seen
    ADD CONSTRAINT pk_live_seen PRIMARY KEY (user_id, key);

ALTER TABLE ONLY public.live_settings
    ADD CONSTRAINT pk_live_settings PRIMARY KEY (user_id);

ALTER TABLE ONLY public.live_sharing
    ADD CONSTRAINT pk_live_sharing PRIMARY KEY (user_id);

ALTER TABLE ONLY public.live_shows
    ADD CONSTRAINT pk_live_shows PRIMARY KEY (id);

ALTER TABLE ONLY public.map_records
    ADD CONSTRAINT pk_map_records PRIMARY KEY (key_id);

ALTER TABLE ONLY public.media_files
    ADD CONSTRAINT pk_media_files PRIMARY KEY (id);

ALTER TABLE ONLY public.metadata_suggestions
    ADD CONSTRAINT pk_metadata_suggestions PRIMARY KEY (id);

ALTER TABLE ONLY public.mixes
    ADD CONSTRAINT pk_mixes PRIMARY KEY (id);

ALTER TABLE ONLY public.moar_added
    ADD CONSTRAINT pk_moar_added PRIMARY KEY (user_id, library_id, item_key);

ALTER TABLE ONLY public.music_dirs
    ADD CONSTRAINT pk_music_dirs PRIMARY KEY (folder_id, path);

ALTER TABLE ONLY public.music_folders
    ADD CONSTRAINT pk_music_folders PRIMARY KEY (id);

ALTER TABLE ONLY public.music_requests
    ADD CONSTRAINT pk_music_requests PRIMARY KEY (id);

ALTER TABLE ONLY public.network_album_ratings
    ADD CONSTRAINT pk_network_album_ratings PRIMARY KEY (mbid, source, server);

ALTER TABLE ONLY public.network_analyses
    ADD CONSTRAINT pk_network_analyses PRIMARY KEY (library_id, item_key);

ALTER TABLE ONLY public.network_analysis_offers
    ADD CONSTRAINT pk_network_analysis_offers PRIMARY KEY (library_id, item_key, key_id);

ALTER TABLE ONLY public.network_dials
    ADD CONSTRAINT pk_network_dials PRIMARY KEY (dial, model, server);

ALTER TABLE ONLY public.network_filled
    ADD CONSTRAINT pk_network_filled PRIMARY KEY (library_id, item_key, kind);

ALTER TABLE ONLY public.network_popularity
    ADD CONSTRAINT pk_network_popularity PRIMARY KEY (mbid, server);

ALTER TABLE ONLY public.network_texts
    ADD CONSTRAINT pk_network_texts PRIMARY KEY (key, source, server);

ALTER TABLE ONLY public.news_feeds
    ADD CONSTRAINT pk_news_feeds PRIMARY KEY (id);

ALTER TABLE ONLY public.news_items
    ADD CONSTRAINT pk_news_items PRIMARY KEY (id);

ALTER TABLE ONLY public.nfo_files
    ADD CONSTRAINT pk_nfo_files PRIMARY KEY (id);

ALTER TABLE ONLY public.notification_states
    ADD CONSTRAINT pk_notification_states PRIMARY KEY (notification_id, user_id);

ALTER TABLE ONLY public.notifications
    ADD CONSTRAINT pk_notifications PRIMARY KEY (id);

ALTER TABLE ONLY public.number_ones
    ADD CONSTRAINT pk_number_ones PRIMARY KEY (chart, starts);

ALTER TABLE ONLY public.open_claims
    ADD CONSTRAINT pk_open_claims PRIMARY KEY (id);

ALTER TABLE ONLY public.open_pictures
    ADD CONSTRAINT pk_open_pictures PRIMARY KEY (mbid, server);

ALTER TABLE ONLY public.open_proofs
    ADD CONSTRAINT pk_open_proofs PRIMARY KEY (id);

ALTER TABLE ONLY public.open_servers
    ADD CONSTRAINT pk_open_servers PRIMARY KEY (key_id);

ALTER TABLE ONLY public.own_artist_pictures
    ADD CONSTRAINT pk_own_artist_pictures PRIMARY KEY (library_id, item_key);

ALTER TABLE ONLY public.own_chosen_pictures
    ADD CONSTRAINT pk_own_chosen_pictures PRIMARY KEY (library_id, kind, item_key);

ALTER TABLE ONLY public.own_items
    ADD CONSTRAINT pk_own_items PRIMARY KEY (id);

ALTER TABLE ONLY public.own_merges
    ADD CONSTRAINT pk_own_merges PRIMARY KEY (id);

ALTER TABLE ONLY public.own_playlists
    ADD CONSTRAINT pk_own_playlists PRIMARY KEY (id);

ALTER TABLE ONLY public.own_queues
    ADD CONSTRAINT pk_own_queues PRIMARY KEY (id);

ALTER TABLE ONLY public.passkeys
    ADD CONSTRAINT pk_passkeys PRIMARY KEY (id);

ALTER TABLE ONLY public.peer_exchanges
    ADD CONSTRAINT pk_peer_exchanges PRIMARY KEY (peer_id, kind);

ALTER TABLE ONLY public.peer_grants
    ADD CONSTRAINT pk_peer_grants PRIMARY KEY (id);

ALTER TABLE ONLY public.peer_invites
    ADD CONSTRAINT pk_peer_invites PRIMARY KEY (id);

ALTER TABLE ONLY public.peer_libraries
    ADD CONSTRAINT pk_peer_libraries PRIMARY KEY (peer_id);

ALTER TABLE ONLY public.peer_metadata
    ADD CONSTRAINT pk_peer_metadata PRIMARY KEY (peer_id);

ALTER TABLE ONLY public.peer_nonces
    ADD CONSTRAINT pk_peer_nonces PRIMARY KEY (peer_id, nonce);

ALTER TABLE ONLY public.peer_shares
    ADD CONSTRAINT pk_peer_shares PRIMARY KEY (id);

ALTER TABLE ONLY public.peers
    ADD CONSTRAINT pk_peers PRIMARY KEY (id);

ALTER TABLE ONLY public.play_sessions
    ADD CONSTRAINT pk_play_sessions PRIMARY KEY (id);

ALTER TABLE ONLY public.playlist_art_presets
    ADD CONSTRAINT pk_playlist_art_presets PRIMARY KEY (id);

ALTER TABLE ONLY public.playlists
    ADD CONSTRAINT pk_playlists PRIMARY KEY (id);

ALTER TABLE ONLY public.plex_sonic_tracks
    ADD CONSTRAINT pk_plex_sonic_tracks PRIMARY KEY (id);

ALTER TABLE ONLY public.plex_track_harvests
    ADD CONSTRAINT pk_plex_track_harvests PRIMARY KEY (library_id, artist_item_key);

ALTER TABLE ONLY public.plex_track_neighbours
    ADD CONSTRAINT pk_plex_track_neighbours PRIMARY KEY (track_id, neighbour_id);

ALTER TABLE ONLY public.radio_stations
    ADD CONSTRAINT pk_radio_stations PRIMARY KEY (id);

ALTER TABLE ONLY public.rate_gates
    ADD CONSTRAINT pk_rate_gates PRIMARY KEY (name);

ALTER TABLE ONLY public.rating_events
    ADD CONSTRAINT pk_rating_events PRIMARY KEY (id);

ALTER TABLE ONLY public.release_groups
    ADD CONSTRAINT pk_release_groups PRIMARY KEY (artist_mbid, mbid);

ALTER TABLE ONLY public.said
    ADD CONSTRAINT pk_said PRIMARY KEY (key, server);

ALTER TABLE ONLY public.saved_sessions
    ADD CONSTRAINT pk_saved_sessions PRIMARY KEY (id);

ALTER TABLE ONLY public.scrobble_targets
    ADD CONSTRAINT pk_scrobble_targets PRIMARY KEY (id);

ALTER TABLE ONLY public.scrobbled_artist_choices
    ADD CONSTRAINT pk_scrobbled_artist_choices PRIMARY KEY (user_id, artist_key);

ALTER TABLE ONLY public.service_use
    ADD CONSTRAINT pk_service_use PRIMARY KEY (day, service);

ALTER TABLE ONLY public.sessions
    ADD CONSTRAINT pk_sessions PRIMARY KEY (id);

ALTER TABLE ONLY public.share_links
    ADD CONSTRAINT pk_share_links PRIMARY KEY (id);

ALTER TABLE ONLY public.share_play_starts
    ADD CONSTRAINT pk_share_play_starts PRIMARY KEY (link_id, track, visitor);

ALTER TABLE ONLY public.share_visitors
    ADD CONSTRAINT pk_share_visitors PRIMARY KEY (link_id, visitor);

ALTER TABLE ONLY public.shared_items
    ADD CONSTRAINT pk_shared_items PRIMARY KEY (library_id, item_key, peer_id);

ALTER TABLE ONLY public.similar_artists
    ADD CONSTRAINT pk_similar_artists PRIMARY KEY (library_id, artist_item_key, "position");

ALTER TABLE ONLY public.skipped_albums
    ADD CONSTRAINT pk_skipped_albums PRIMARY KEY (user_id, library_id, item_key);

ALTER TABLE ONLY public.song_covers
    ADD CONSTRAINT pk_song_covers PRIMARY KEY (artist_key, title_norm);

ALTER TABLE ONLY public.sonic_follow_rounds
    ADD CONSTRAINT pk_sonic_follow_rounds PRIMARY KEY (id);

ALTER TABLE ONLY public.sonic_hear_rounds
    ADD CONSTRAINT pk_sonic_hear_rounds PRIMARY KEY (id);

ALTER TABLE ONLY public.sonic_heavier_rounds
    ADD CONSTRAINT pk_sonic_heavier_rounds PRIMARY KEY (id);

ALTER TABLE ONLY public.sonic_imports
    ADD CONSTRAINT pk_sonic_imports PRIMARY KEY (library_id);

ALTER TABLE ONLY public.sonic_neighbours
    ADD CONSTRAINT pk_sonic_neighbours PRIMARY KEY (library_id, artist_item_key, neighbour_item_key);

ALTER TABLE ONLY public.sonic_own_dials
    ADD CONSTRAINT pk_sonic_own_dials PRIMARY KEY (id);

ALTER TABLE ONLY public.sonic_scans
    ADD CONSTRAINT pk_sonic_scans PRIMARY KEY (library_id);

ALTER TABLE ONLY public.sync_runs
    ADD CONSTRAINT pk_sync_runs PRIMARY KEY (id);

ALTER TABLE ONLY public.tag_change_sets
    ADD CONSTRAINT pk_tag_change_sets PRIMARY KEY (id);

ALTER TABLE ONLY public.tag_changes
    ADD CONSTRAINT pk_tag_changes PRIMARY KEY (id);

ALTER TABLE ONLY public.tag_snapshots
    ADD CONSTRAINT pk_tag_snapshots PRIMARY KEY (media_file_id);

ALTER TABLE ONLY public.tags
    ADD CONSTRAINT pk_tags PRIMARY KEY (id);

ALTER TABLE ONLY public.today_checks
    ADD CONSTRAINT pk_today_checks PRIMARY KEY (key);

ALTER TABLE ONLY public.today_pages
    ADD CONSTRAINT pk_today_pages PRIMARY KEY (source, day);

ALTER TABLE ONLY public.top_seen
    ADD CONSTRAINT pk_top_seen PRIMARY KEY (user_id, kind);

ALTER TABLE ONLY public.track_analyses
    ADD CONSTRAINT pk_track_analyses PRIMARY KEY (library_id, item_key);

ALTER TABLE ONLY public.track_instruments
    ADD CONSTRAINT pk_track_instruments PRIMARY KEY (library_id, audio_id, name);

ALTER TABLE ONLY public.track_intros
    ADD CONSTRAINT pk_track_intros PRIMARY KEY (library_id, item_key);

ALTER TABLE ONLY public.track_lyrics
    ADD CONSTRAINT pk_track_lyrics PRIMARY KEY (media_file_id);

ALTER TABLE ONLY public.tracks
    ADD CONSTRAINT pk_tracks PRIMARY KEY (library_id, item_key);

ALTER TABLE ONLY public.user_achievements
    ADD CONSTRAINT pk_user_achievements PRIMARY KEY (user_id, achievement);

ALTER TABLE ONLY public.user_identities
    ADD CONSTRAINT pk_user_identities PRIMARY KEY (id);

ALTER TABLE ONLY public.user_item_state
    ADD CONSTRAINT pk_user_item_state PRIMARY KEY (user_id, library_id, item_key);

ALTER TABLE ONLY public.user_section_syncs
    ADD CONSTRAINT pk_user_section_syncs PRIMARY KEY (connection_id, section_key);

ALTER TABLE ONLY public.users
    ADD CONSTRAINT pk_users PRIMARY KEY (id);

ALTER TABLE ONLY public.app_passwords
    ADD CONSTRAINT uq_app_passwords_secret_hash UNIQUE (secret_hash);

ALTER TABLE ONLY public.folder_images
    ADD CONSTRAINT uq_folder_images_library_id UNIQUE NULLS NOT DISTINCT (library_id, folder_id, path);

ALTER TABLE ONLY public.folder_videos
    ADD CONSTRAINT uq_folder_videos_library_id UNIQUE NULLS NOT DISTINCT (library_id, folder_id, path);

ALTER TABLE ONLY public.invites
    ADD CONSTRAINT uq_invites_token_hash UNIQUE (token_hash);

ALTER TABLE ONLY public.libraries
    ADD CONSTRAINT uq_libraries_machine_identifier UNIQUE (machine_identifier);

ALTER TABLE ONLY public.library_connections
    ADD CONSTRAINT uq_library_connections_user_id UNIQUE (user_id, library_id);

ALTER TABLE ONLY public.listens
    ADD CONSTRAINT uq_listens_play UNIQUE (user_id, source, listened_at, artist_key, track_key);

ALTER TABLE ONLY public.live_settings
    ADD CONSTRAINT uq_live_settings_calendar_token_hash UNIQUE (calendar_token_hash);

ALTER TABLE ONLY public.live_shows
    ADD CONSTRAINT uq_live_shows_user_id UNIQUE (user_id, source, source_id);

ALTER TABLE ONLY public.media_files
    ADD CONSTRAINT uq_media_files_library_id UNIQUE NULLS NOT DISTINCT (library_id, folder_id, path);

ALTER TABLE ONLY public.music_folders
    ADD CONSTRAINT uq_music_folders_library_id UNIQUE (library_id, path);

ALTER TABLE ONLY public.news_items
    ADD CONSTRAINT uq_news_items_feed_id UNIQUE (feed_id, guid);

ALTER TABLE ONLY public.nfo_files
    ADD CONSTRAINT uq_nfo_files_library_id UNIQUE NULLS NOT DISTINCT (library_id, folder_id, path);

ALTER TABLE ONLY public.notifications
    ADD CONSTRAINT uq_notifications_key UNIQUE (key);

ALTER TABLE ONLY public.open_claims
    ADD CONSTRAINT uq_open_claims UNIQUE (key, server);

ALTER TABLE ONLY public.open_proofs
    ADD CONSTRAINT uq_open_proofs UNIQUE (maker, key);

ALTER TABLE ONLY public.own_items
    ADD CONSTRAINT uq_own_items_library_id UNIQUE (library_id, kind, identity);

ALTER TABLE ONLY public.own_merges
    ADD CONSTRAINT uq_own_merges_library_id UNIQUE (library_id, kind, identity);

ALTER TABLE ONLY public.passkeys
    ADD CONSTRAINT uq_passkeys_credential_id UNIQUE (credential_id);

ALTER TABLE ONLY public.peer_grants
    ADD CONSTRAINT uq_peer_grants_peer_id UNIQUE (peer_id, person, what);

ALTER TABLE ONLY public.peer_invites
    ADD CONSTRAINT uq_peer_invites_token_hash UNIQUE (token_hash);

ALTER TABLE ONLY public.peer_shares
    ADD CONSTRAINT uq_peer_shares_peer_id UNIQUE (peer_id, user_id);

ALTER TABLE ONLY public.peers
    ADD CONSTRAINT uq_peers_key_id UNIQUE (key_id);

ALTER TABLE ONLY public.play_sessions
    ADD CONSTRAINT uq_play_sessions_library_id UNIQUE (library_id, session_key, item_key, started_at);

ALTER TABLE ONLY public.plex_sonic_tracks
    ADD CONSTRAINT uq_plex_sonic_tracks_library_id UNIQUE (library_id, item_key);

ALTER TABLE ONLY public.scrobble_targets
    ADD CONSTRAINT uq_scrobble_targets_user_id UNIQUE (user_id, kind, api_url);

ALTER TABLE ONLY public.share_links
    ADD CONSTRAINT uq_share_links_token_hash UNIQUE (token_hash);

ALTER TABLE ONLY public.sonic_own_dials
    ADD CONSTRAINT uq_sonic_own_dials_library_id UNIQUE (library_id, slug);

ALTER TABLE ONLY public.tags
    ADD CONSTRAINT uq_tags_library_id UNIQUE (library_id, kind, name);

ALTER TABLE ONLY public.user_identities
    ADD CONSTRAINT uq_user_identities_issuer UNIQUE (issuer, subject);

ALTER TABLE ONLY public.users
    ADD CONSTRAINT uq_users_plex_account_id UNIQUE (plex_account_id);

CREATE INDEX ix_about_texts_given_by ON public.about_texts USING btree (given_by);

CREATE INDEX ix_album_ratings_given_by ON public.album_ratings USING btree (given_by);

CREATE INDEX ix_albums_server_artist ON public.albums USING btree (library_id, artist_item_key);

CREATE INDEX ix_albums_server_section ON public.albums USING btree (library_id, section_key);

CREATE INDEX ix_app_passwords_user_id ON public.app_passwords USING btree (user_id);

CREATE INDEX ix_app_sign_ins_expires_at ON public.app_sign_ins USING btree (expires_at);

CREATE INDEX ix_artist_days_month_day ON public.artist_days USING btree (month_day);

CREATE INDEX ix_artist_picture_versions_mbid ON public.artist_picture_versions USING btree (mbid, kind, id);

CREATE INDEX ix_artists_server_section ON public.artists USING btree (library_id, section_key);

CREATE INDEX ix_artwork_jobs_server ON public.artwork_jobs USING btree (library_id, id);

CREATE INDEX ix_census_vouches_by ON public.census_vouches USING btree (by);

CREATE INDEX ix_claims_check ON public.claims USING btree (peer_id) WHERE ((spot)::text = 'due'::text);

CREATE INDEX ix_collections_library ON public.collections USING btree (library_id);

CREATE INDEX ix_file_scans_server ON public.file_scans USING btree (library_id, id);

CREATE INDEX ix_friend_covers_mbid ON public.friend_covers USING btree (mbid);

CREATE INDEX ix_friend_pictures_mbid ON public.friend_pictures USING btree (mbid);

CREATE INDEX ix_friend_words_key ON public.friend_words USING btree (key);

CREATE INDEX ix_game_rounds_user_time ON public.game_rounds USING btree (user_id, created_at);

CREATE INDEX ix_gigs_user_date ON public.gigs USING btree (user_id, date);

CREATE INDEX ix_item_tags_tag ON public.item_tags USING btree (tag_id);

CREATE INDEX ix_library_connections_library_id ON public.library_connections USING btree (library_id);

CREATE INDEX ix_library_connections_user_id ON public.library_connections USING btree (user_id);

CREATE INDEX ix_listen_imports_user ON public.listen_imports USING btree (user_id, created_at);

CREATE INDEX ix_listens_duplicate_of ON public.listens USING btree (duplicate_of) WHERE (duplicate_of IS NOT NULL);

CREATE INDEX ix_listens_user_time ON public.listens USING btree (user_id, listened_at);

CREATE INDEX ix_listens_user_track ON public.listens USING btree (user_id, artist_key, track_key);

CREATE INDEX ix_live_feeds_user_id ON public.live_feeds USING btree (user_id);

CREATE INDEX ix_live_shows_user_date ON public.live_shows USING btree (user_id, start_date);

CREATE INDEX ix_map_records_made_at ON public.map_records USING btree (made_at);

CREATE INDEX ix_media_files_track ON public.media_files USING btree (library_id, item_key);

CREATE INDEX ix_metadata_suggestions_group ON public.metadata_suggestions USING btree (state, field, change, peer_id);

CREATE INDEX ix_metadata_suggestions_state ON public.metadata_suggestions USING btree (state, field);

CREATE INDEX ix_mixes_connection ON public.mixes USING btree (connection_id);

CREATE INDEX ix_music_requests_status ON public.music_requests USING btree (status);

CREATE INDEX ix_music_requests_user ON public.music_requests USING btree (user_id, created_at);

CREATE INDEX ix_network_album_ratings_server ON public.network_album_ratings USING btree (server);

CREATE INDEX ix_network_analyses_key_id ON public.network_analyses USING btree (key_id);

CREATE INDEX ix_network_analysis_offers_key_id ON public.network_analysis_offers USING btree (key_id);

CREATE INDEX ix_network_dials_server ON public.network_dials USING btree (server);

CREATE INDEX ix_network_filled_given_by ON public.network_filled USING btree (given_by);

CREATE INDEX ix_network_popularity_server ON public.network_popularity USING btree (server);

CREATE INDEX ix_network_texts_server ON public.network_texts USING btree (server);

CREATE INDEX ix_news_feeds_user_id ON public.news_feeds USING btree (user_id);

CREATE INDEX ix_news_items_published ON public.news_items USING btree (published_at);

CREATE INDEX ix_notifications_user ON public.notifications USING btree (user_id);

CREATE INDEX ix_open_claims_server ON public.open_claims USING btree (server);

CREATE INDEX ix_open_pictures_server ON public.open_pictures USING btree (server);

CREATE INDEX ix_open_proofs_maker ON public.open_proofs USING btree (maker);

CREATE INDEX ix_own_playlists_user ON public.own_playlists USING btree (user_id, library_id);

CREATE INDEX ix_own_queues_user ON public.own_queues USING btree (user_id, used_at);

CREATE INDEX ix_passkeys_user_id ON public.passkeys USING btree (user_id);

CREATE INDEX ix_peer_grants_peer_id ON public.peer_grants USING btree (peer_id);

CREATE INDEX ix_peer_nonces_seen ON public.peer_nonces USING btree (seen_at);

CREATE INDEX ix_peer_shares_peer_id ON public.peer_shares USING btree (peer_id);

CREATE INDEX ix_peer_shares_user_id ON public.peer_shares USING btree (user_id);

CREATE INDEX ix_play_sessions_open ON public.play_sessions USING btree (library_id, ended_at);

CREATE INDEX ix_play_sessions_user_track ON public.play_sessions USING btree (user_id, item_key, last_seen_at);

CREATE INDEX ix_playlist_art_presets_server ON public.playlist_art_presets USING btree (library_id);

CREATE INDEX ix_playlists_connection ON public.playlists USING btree (connection_id);

CREATE INDEX ix_playlists_next_run ON public.playlists USING btree (next_run_at);

CREATE INDEX ix_plex_track_neighbours_neighbour_id ON public.plex_track_neighbours USING btree (neighbour_id);

CREATE INDEX ix_radio_stations_connection ON public.radio_stations USING btree (connection_id);

CREATE INDEX ix_rating_events_item ON public.rating_events USING btree (user_id, library_id, item_key, id);

CREATE INDEX ix_rating_events_user ON public.rating_events USING btree (user_id, id);

CREATE INDEX ix_release_groups_released ON public.release_groups USING btree (released);

CREATE INDEX ix_said_server ON public.said USING btree (server);

CREATE INDEX ix_saved_sessions_user ON public.saved_sessions USING btree (user_id, created_at);

CREATE INDEX ix_scrobble_targets_user_id ON public.scrobble_targets USING btree (user_id);

CREATE INDEX ix_sessions_expires_at ON public.sessions USING btree (expires_at);

CREATE INDEX ix_sessions_user_id ON public.sessions USING btree (user_id);

CREATE INDEX ix_share_links_user ON public.share_links USING btree (user_id);

CREATE INDEX ix_shared_items_peer ON public.shared_items USING btree (peer_id, kind);

CREATE INDEX ix_song_covers_checked ON public.song_covers USING btree (checked_at);

CREATE INDEX ix_song_covers_original ON public.song_covers USING btree (original_artist_key, original_title_norm);

CREATE INDEX ix_sonic_follow_rounds_user ON public.sonic_follow_rounds USING btree (user_id, library_id);

CREATE INDEX ix_sonic_hear_rounds_user ON public.sonic_hear_rounds USING btree (user_id, library_id, name);

CREATE INDEX ix_sonic_heavier_rounds_user ON public.sonic_heavier_rounds USING btree (user_id, library_id);

CREATE INDEX ix_sync_runs_connection ON public.sync_runs USING btree (connection_id, created_at);

CREATE INDEX ix_tag_change_sets_server ON public.tag_change_sets USING btree (library_id, id);

CREATE INDEX ix_tag_changes_file ON public.tag_changes USING btree (media_file_id);

CREATE INDEX ix_tag_changes_set ON public.tag_changes USING btree (change_set_id);

CREATE INDEX ix_tag_changes_undoes ON public.tag_changes USING btree (undoes_id);

CREATE INDEX ix_track_analyses_audio_id ON public.track_analyses USING btree (audio_id);

CREATE INDEX ix_track_instruments_name ON public.track_instruments USING btree (library_id, name, share);

CREATE INDEX ix_track_lyrics_server ON public.track_lyrics USING btree (library_id);

CREATE INDEX ix_tracks_server_album ON public.tracks USING btree (library_id, album_item_key);

CREATE INDEX ix_tracks_server_artist ON public.tracks USING btree (library_id, artist_item_key);

CREATE INDEX ix_tracks_server_format ON public.tracks USING btree (library_id, file_format);

CREATE INDEX ix_tracks_server_section ON public.tracks USING btree (library_id, section_key);

CREATE INDEX ix_tracks_versions ON public.tracks USING btree (library_id, artist_key, title_core);

CREATE INDEX ix_user_identities_user_id ON public.user_identities USING btree (user_id);

CREATE INDEX ix_user_item_state_type ON public.user_item_state USING btree (user_id, library_id, item_type);

CREATE UNIQUE INDEX uq_claims_own ON public.claims USING btree (key) WHERE (peer_id IS NULL);

CREATE UNIQUE INDEX uq_claims_peer ON public.claims USING btree (key, peer_id) WHERE (peer_id IS NOT NULL);

CREATE UNIQUE INDEX uq_gigs_source_ref ON public.gigs USING btree (user_id, source, source_ref) WHERE (source_ref IS NOT NULL);

CREATE UNIQUE INDEX uq_listens_source_ref ON public.listens USING btree (user_id, library_id, source_ref) WHERE (source_ref IS NOT NULL);

CREATE UNIQUE INDEX uq_metadata_suggestions ON public.metadata_suggestions USING btree (library_id, item_key, field);

ALTER TABLE ONLY public.album_colours
    ADD CONSTRAINT fk_album_colours_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.album_covers
    ADD CONSTRAINT fk_album_covers_applied_by_users FOREIGN KEY (applied_by) REFERENCES public.users(id) ON DELETE SET NULL;

ALTER TABLE ONLY public.album_covers
    ADD CONSTRAINT fk_album_covers_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.albums
    ADD CONSTRAINT fk_albums_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.app_passwords
    ADD CONSTRAINT fk_app_passwords_user_id_users FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.app_play_queues
    ADD CONSTRAINT fk_app_play_queues_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.app_play_queues
    ADD CONSTRAINT fk_app_play_queues_user_id_users FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.app_sign_ins
    ADD CONSTRAINT fk_app_sign_ins_user_id_users FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.app_time
    ADD CONSTRAINT fk_app_time_user_id_users FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.artist_areas
    ADD CONSTRAINT fk_artist_areas_peer_id_peers FOREIGN KEY (peer_id) REFERENCES public.peers(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.artist_artwork
    ADD CONSTRAINT fk_artist_artwork_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.artist_artwork
    ADD CONSTRAINT fk_artist_artwork_updated_by_users FOREIGN KEY (updated_by) REFERENCES public.users(id) ON DELETE SET NULL;

ALTER TABLE ONLY public.artist_picture_versions
    ADD CONSTRAINT fk_artist_picture_versions_chosen_by_users FOREIGN KEY (chosen_by) REFERENCES public.users(id) ON DELETE SET NULL;

ALTER TABLE ONLY public.artists
    ADD CONSTRAINT fk_artists_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.artwork_jobs
    ADD CONSTRAINT fk_artwork_jobs_connection_id_library_connections FOREIGN KEY (connection_id) REFERENCES public.library_connections(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.artwork_jobs
    ADD CONSTRAINT fk_artwork_jobs_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.band_members
    ADD CONSTRAINT fk_band_members_peer_id_peers FOREIGN KEY (peer_id) REFERENCES public.peers(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.bookmarks
    ADD CONSTRAINT fk_bookmarks_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.bookmarks
    ADD CONSTRAINT fk_bookmarks_user_id_users FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.brought_facts
    ADD CONSTRAINT fk_brought_facts_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.brought_release_types
    ADD CONSTRAINT fk_brought_release_types_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.census_records
    ADD CONSTRAINT fk_census_records_key_id_open_servers FOREIGN KEY (key_id) REFERENCES public.open_servers(key_id) ON DELETE CASCADE;

ALTER TABLE ONLY public.census_vouches
    ADD CONSTRAINT fk_census_vouches_by_open_servers FOREIGN KEY (by) REFERENCES public.open_servers(key_id) ON DELETE CASCADE;

ALTER TABLE ONLY public.claim_packs
    ADD CONSTRAINT fk_claim_packs_peer_id_peers FOREIGN KEY (peer_id) REFERENCES public.peers(id) ON DELETE SET NULL;

ALTER TABLE ONLY public.claims
    ADD CONSTRAINT fk_claims_peer_id_peers FOREIGN KEY (peer_id) REFERENCES public.peers(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.collections
    ADD CONSTRAINT fk_collections_created_by_users FOREIGN KEY (created_by) REFERENCES public.users(id) ON DELETE SET NULL;

ALTER TABLE ONLY public.collections
    ADD CONSTRAINT fk_collections_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.file_fingerprints
    ADD CONSTRAINT fk_file_fingerprints_media_file_id_media_files FOREIGN KEY (media_file_id) REFERENCES public.media_files(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.file_scans
    ADD CONSTRAINT fk_file_scans_folder_id_music_folders FOREIGN KEY (folder_id) REFERENCES public.music_folders(id) ON DELETE SET NULL;

ALTER TABLE ONLY public.file_scans
    ADD CONSTRAINT fk_file_scans_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.folder_images
    ADD CONSTRAINT fk_folder_images_folder_id_music_folders FOREIGN KEY (folder_id) REFERENCES public.music_folders(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.folder_images
    ADD CONSTRAINT fk_folder_images_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.folder_videos
    ADD CONSTRAINT fk_folder_videos_folder_id_music_folders FOREIGN KEY (folder_id) REFERENCES public.music_folders(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.folder_videos
    ADD CONSTRAINT fk_folder_videos_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.friend_covers
    ADD CONSTRAINT fk_friend_covers_peer_id_peers FOREIGN KEY (peer_id) REFERENCES public.peers(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.friend_pictures
    ADD CONSTRAINT fk_friend_pictures_peer_id_peers FOREIGN KEY (peer_id) REFERENCES public.peers(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.friend_words
    ADD CONSTRAINT fk_friend_words_peer_id_peers FOREIGN KEY (peer_id) REFERENCES public.peers(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.game_rounds
    ADD CONSTRAINT fk_game_rounds_user_id_users FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.game_stats
    ADD CONSTRAINT fk_game_stats_user_id_users FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.gig_playlists
    ADD CONSTRAINT fk_gig_playlists_playlist_id_playlists FOREIGN KEY (playlist_id) REFERENCES public.playlists(id) ON DELETE SET NULL;

ALTER TABLE ONLY public.gig_playlists
    ADD CONSTRAINT fk_gig_playlists_user_id_users FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.gig_records
    ADD CONSTRAINT fk_gig_records_key_id_open_servers FOREIGN KEY (key_id) REFERENCES public.open_servers(key_id) ON DELETE CASCADE;

ALTER TABLE ONLY public.gigs
    ADD CONSTRAINT fk_gigs_user_id_users FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.hidden_releases
    ADD CONSTRAINT fk_hidden_releases_user_id_users FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.hidden_songs
    ADD CONSTRAINT fk_hidden_songs_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.hidden_songs
    ADD CONSTRAINT fk_hidden_songs_user_id_users FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.hidden_suggestions
    ADD CONSTRAINT fk_hidden_suggestions_user_id_users FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.history_cursors
    ADD CONSTRAINT fk_history_cursors_connection_id_library_connections FOREIGN KEY (connection_id) REFERENCES public.library_connections(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.invites
    ADD CONSTRAINT fk_invites_created_by_users FOREIGN KEY (created_by) REFERENCES public.users(id) ON DELETE SET NULL;

ALTER TABLE ONLY public.invites
    ADD CONSTRAINT fk_invites_for_user_id_users FOREIGN KEY (for_user_id) REFERENCES public.users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.invites
    ADD CONSTRAINT fk_invites_used_by_users FOREIGN KEY (used_by) REFERENCES public.users(id) ON DELETE SET NULL;

ALTER TABLE ONLY public.item_tags
    ADD CONSTRAINT fk_item_tags_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.item_tags
    ADD CONSTRAINT fk_item_tags_tag_id_tags FOREIGN KEY (tag_id) REFERENCES public.tags(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.library_connections
    ADD CONSTRAINT fk_library_connections_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.library_connections
    ADD CONSTRAINT fk_library_connections_shared_peer_id_peers FOREIGN KEY (shared_peer_id) REFERENCES public.peers(id) ON DELETE SET NULL;

ALTER TABLE ONLY public.library_connections
    ADD CONSTRAINT fk_library_connections_user_id_users FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.library_sections
    ADD CONSTRAINT fk_library_sections_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.listen_imports
    ADD CONSTRAINT fk_listen_imports_user_id_users FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.listenbrainz_links
    ADD CONSTRAINT fk_listenbrainz_links_user_id_users FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.listens
    ADD CONSTRAINT fk_listens_duplicate_of_listens FOREIGN KEY (duplicate_of) REFERENCES public.listens(id) ON DELETE SET NULL;

ALTER TABLE ONLY public.listens
    ADD CONSTRAINT fk_listens_import_id_listen_imports FOREIGN KEY (import_id) REFERENCES public.listen_imports(id) ON DELETE SET NULL;

ALTER TABLE ONLY public.listens
    ADD CONSTRAINT fk_listens_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE SET NULL;

ALTER TABLE ONLY public.listens
    ADD CONSTRAINT fk_listens_user_id_users FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.live_feeds
    ADD CONSTRAINT fk_live_feeds_user_id_users FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.live_hidden
    ADD CONSTRAINT fk_live_hidden_user_id_users FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.live_seen
    ADD CONSTRAINT fk_live_seen_user_id_users FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.live_settings
    ADD CONSTRAINT fk_live_settings_user_id_users FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.live_sharing
    ADD CONSTRAINT fk_live_sharing_user_id_users FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.live_shows
    ADD CONSTRAINT fk_live_shows_user_id_users FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.map_records
    ADD CONSTRAINT fk_map_records_key_id_open_servers FOREIGN KEY (key_id) REFERENCES public.open_servers(key_id) ON DELETE CASCADE;

ALTER TABLE ONLY public.media_files
    ADD CONSTRAINT fk_media_files_folder_id_music_folders FOREIGN KEY (folder_id) REFERENCES public.music_folders(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.media_files
    ADD CONSTRAINT fk_media_files_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.metadata_suggestions
    ADD CONSTRAINT fk_metadata_suggestions_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.metadata_suggestions
    ADD CONSTRAINT fk_metadata_suggestions_peer_id_peers FOREIGN KEY (peer_id) REFERENCES public.peers(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.mixes
    ADD CONSTRAINT fk_mixes_connection_id_library_connections FOREIGN KEY (connection_id) REFERENCES public.library_connections(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.mixes
    ADD CONSTRAINT fk_mixes_playlist_id_playlists FOREIGN KEY (playlist_id) REFERENCES public.playlists(id) ON DELETE SET NULL;

ALTER TABLE ONLY public.moar_added
    ADD CONSTRAINT fk_moar_added_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.moar_added
    ADD CONSTRAINT fk_moar_added_user_id_users FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.music_dirs
    ADD CONSTRAINT fk_music_dirs_folder_id_music_folders FOREIGN KEY (folder_id) REFERENCES public.music_folders(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.music_folders
    ADD CONSTRAINT fk_music_folders_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.music_requests
    ADD CONSTRAINT fk_music_requests_decided_by_users FOREIGN KEY (decided_by) REFERENCES public.users(id) ON DELETE SET NULL;

ALTER TABLE ONLY public.music_requests
    ADD CONSTRAINT fk_music_requests_user_id_users FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.network_album_ratings
    ADD CONSTRAINT fk_network_album_ratings_server_open_servers FOREIGN KEY (server) REFERENCES public.open_servers(key_id) ON DELETE CASCADE;

ALTER TABLE ONLY public.network_analyses
    ADD CONSTRAINT fk_network_analyses_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.network_analysis_offers
    ADD CONSTRAINT fk_network_analysis_offers_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.network_dials
    ADD CONSTRAINT fk_network_dials_server_open_servers FOREIGN KEY (server) REFERENCES public.open_servers(key_id) ON DELETE CASCADE;

ALTER TABLE ONLY public.network_filled
    ADD CONSTRAINT fk_network_filled_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.network_popularity
    ADD CONSTRAINT fk_network_popularity_server_open_servers FOREIGN KEY (server) REFERENCES public.open_servers(key_id) ON DELETE CASCADE;

ALTER TABLE ONLY public.network_texts
    ADD CONSTRAINT fk_network_texts_server_open_servers FOREIGN KEY (server) REFERENCES public.open_servers(key_id) ON DELETE CASCADE;

ALTER TABLE ONLY public.news_feeds
    ADD CONSTRAINT fk_news_feeds_user_id_users FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.news_items
    ADD CONSTRAINT fk_news_items_feed_id_news_feeds FOREIGN KEY (feed_id) REFERENCES public.news_feeds(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.nfo_files
    ADD CONSTRAINT fk_nfo_files_folder_id_music_folders FOREIGN KEY (folder_id) REFERENCES public.music_folders(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.nfo_files
    ADD CONSTRAINT fk_nfo_files_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.notification_states
    ADD CONSTRAINT fk_notification_states_notification_id_notifications FOREIGN KEY (notification_id) REFERENCES public.notifications(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.notification_states
    ADD CONSTRAINT fk_notification_states_user_id_users FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.notifications
    ADD CONSTRAINT fk_notifications_user_id_users FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.open_claims
    ADD CONSTRAINT fk_open_claims_server_open_servers FOREIGN KEY (server) REFERENCES public.open_servers(key_id) ON DELETE CASCADE;

ALTER TABLE ONLY public.open_pictures
    ADD CONSTRAINT fk_open_pictures_server_open_servers FOREIGN KEY (server) REFERENCES public.open_servers(key_id) ON DELETE CASCADE;

ALTER TABLE ONLY public.open_proofs
    ADD CONSTRAINT fk_open_proofs_maker_open_servers FOREIGN KEY (maker) REFERENCES public.open_servers(key_id) ON DELETE CASCADE;

ALTER TABLE ONLY public.own_artist_pictures
    ADD CONSTRAINT fk_own_artist_pictures_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.own_chosen_pictures
    ADD CONSTRAINT fk_own_chosen_pictures_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.own_items
    ADD CONSTRAINT fk_own_items_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.own_merges
    ADD CONSTRAINT fk_own_merges_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.own_playlists
    ADD CONSTRAINT fk_own_playlists_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.own_playlists
    ADD CONSTRAINT fk_own_playlists_user_id_users FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.own_queues
    ADD CONSTRAINT fk_own_queues_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.own_queues
    ADD CONSTRAINT fk_own_queues_user_id_users FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.passkeys
    ADD CONSTRAINT fk_passkeys_user_id_users FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.peer_exchanges
    ADD CONSTRAINT fk_peer_exchanges_peer_id_peers FOREIGN KEY (peer_id) REFERENCES public.peers(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.peer_grants
    ADD CONSTRAINT fk_peer_grants_created_by_users FOREIGN KEY (created_by) REFERENCES public.users(id) ON DELETE SET NULL;

ALTER TABLE ONLY public.peer_grants
    ADD CONSTRAINT fk_peer_grants_peer_id_peers FOREIGN KEY (peer_id) REFERENCES public.peers(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.peer_invites
    ADD CONSTRAINT fk_peer_invites_created_by_users FOREIGN KEY (created_by) REFERENCES public.users(id) ON DELETE SET NULL;

ALTER TABLE ONLY public.peer_libraries
    ADD CONSTRAINT fk_peer_libraries_peer_id_peers FOREIGN KEY (peer_id) REFERENCES public.peers(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.peer_metadata
    ADD CONSTRAINT fk_peer_metadata_peer_id_peers FOREIGN KEY (peer_id) REFERENCES public.peers(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.peer_nonces
    ADD CONSTRAINT fk_peer_nonces_peer_id_peers FOREIGN KEY (peer_id) REFERENCES public.peers(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.peer_shares
    ADD CONSTRAINT fk_peer_shares_peer_id_peers FOREIGN KEY (peer_id) REFERENCES public.peers(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.peer_shares
    ADD CONSTRAINT fk_peer_shares_user_id_users FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.play_sessions
    ADD CONSTRAINT fk_play_sessions_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.play_sessions
    ADD CONSTRAINT fk_play_sessions_user_id_users FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.playlist_art_presets
    ADD CONSTRAINT fk_playlist_art_presets_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.playlists
    ADD CONSTRAINT fk_playlists_connection_id_library_connections FOREIGN KEY (connection_id) REFERENCES public.library_connections(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.plex_sonic_tracks
    ADD CONSTRAINT fk_plex_sonic_tracks_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.plex_track_harvests
    ADD CONSTRAINT fk_plex_track_harvests_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.plex_track_neighbours
    ADD CONSTRAINT fk_plex_track_neighbours_neighbour_id_plex_sonic_tracks FOREIGN KEY (neighbour_id) REFERENCES public.plex_sonic_tracks(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.plex_track_neighbours
    ADD CONSTRAINT fk_plex_track_neighbours_track_id_plex_sonic_tracks FOREIGN KEY (track_id) REFERENCES public.plex_sonic_tracks(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.radio_stations
    ADD CONSTRAINT fk_radio_stations_connection_id_library_connections FOREIGN KEY (connection_id) REFERENCES public.library_connections(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.rating_events
    ADD CONSTRAINT fk_rating_events_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.rating_events
    ADD CONSTRAINT fk_rating_events_user_id_users FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.said
    ADD CONSTRAINT fk_said_server_open_servers FOREIGN KEY (server) REFERENCES public.open_servers(key_id) ON DELETE CASCADE;

ALTER TABLE ONLY public.saved_sessions
    ADD CONSTRAINT fk_saved_sessions_connection_id_library_connections FOREIGN KEY (connection_id) REFERENCES public.library_connections(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.saved_sessions
    ADD CONSTRAINT fk_saved_sessions_user_id_users FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.scrobble_targets
    ADD CONSTRAINT fk_scrobble_targets_user_id_users FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.scrobbled_artist_choices
    ADD CONSTRAINT fk_scrobbled_artist_choices_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.scrobbled_artist_choices
    ADD CONSTRAINT fk_scrobbled_artist_choices_user_id_users FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.sessions
    ADD CONSTRAINT fk_sessions_user_id_users FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.share_links
    ADD CONSTRAINT fk_share_links_connection_id_library_connections FOREIGN KEY (connection_id) REFERENCES public.library_connections(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.share_links
    ADD CONSTRAINT fk_share_links_user_id_users FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.share_play_starts
    ADD CONSTRAINT fk_share_play_starts_link_id_share_links FOREIGN KEY (link_id) REFERENCES public.share_links(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.share_visitors
    ADD CONSTRAINT fk_share_visitors_link_id_share_links FOREIGN KEY (link_id) REFERENCES public.share_links(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.shared_items
    ADD CONSTRAINT fk_shared_items_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.shared_items
    ADD CONSTRAINT fk_shared_items_peer_id_peers FOREIGN KEY (peer_id) REFERENCES public.peers(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.similar_artists
    ADD CONSTRAINT fk_similar_artists_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.skipped_albums
    ADD CONSTRAINT fk_skipped_albums_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.skipped_albums
    ADD CONSTRAINT fk_skipped_albums_user_id_users FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.sonic_follow_rounds
    ADD CONSTRAINT fk_sonic_follow_rounds_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.sonic_follow_rounds
    ADD CONSTRAINT fk_sonic_follow_rounds_user_id_users FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.sonic_hear_rounds
    ADD CONSTRAINT fk_sonic_hear_rounds_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.sonic_hear_rounds
    ADD CONSTRAINT fk_sonic_hear_rounds_user_id_users FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.sonic_heavier_rounds
    ADD CONSTRAINT fk_sonic_heavier_rounds_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.sonic_heavier_rounds
    ADD CONSTRAINT fk_sonic_heavier_rounds_user_id_users FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.sonic_imports
    ADD CONSTRAINT fk_sonic_imports_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.sonic_neighbours
    ADD CONSTRAINT fk_sonic_neighbours_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.sonic_own_dials
    ADD CONSTRAINT fk_sonic_own_dials_created_by_users FOREIGN KEY (created_by) REFERENCES public.users(id) ON DELETE SET NULL;

ALTER TABLE ONLY public.sonic_own_dials
    ADD CONSTRAINT fk_sonic_own_dials_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.sonic_scans
    ADD CONSTRAINT fk_sonic_scans_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.sync_runs
    ADD CONSTRAINT fk_sync_runs_connection_id_library_connections FOREIGN KEY (connection_id) REFERENCES public.library_connections(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.tag_change_sets
    ADD CONSTRAINT fk_tag_change_sets_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.tag_change_sets
    ADD CONSTRAINT fk_tag_change_sets_user_id_users FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE SET NULL;

ALTER TABLE ONLY public.tag_changes
    ADD CONSTRAINT fk_tag_changes_change_set_id_tag_change_sets FOREIGN KEY (change_set_id) REFERENCES public.tag_change_sets(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.tag_changes
    ADD CONSTRAINT fk_tag_changes_folder_id_music_folders FOREIGN KEY (folder_id) REFERENCES public.music_folders(id) ON DELETE SET NULL;

ALTER TABLE ONLY public.tag_changes
    ADD CONSTRAINT fk_tag_changes_media_file_id_media_files FOREIGN KEY (media_file_id) REFERENCES public.media_files(id) ON DELETE SET NULL;

ALTER TABLE ONLY public.tag_changes
    ADD CONSTRAINT fk_tag_changes_undoes_id_tag_changes FOREIGN KEY (undoes_id) REFERENCES public.tag_changes(id) ON DELETE SET NULL;

ALTER TABLE ONLY public.tag_snapshots
    ADD CONSTRAINT fk_tag_snapshots_media_file_id_media_files FOREIGN KEY (media_file_id) REFERENCES public.media_files(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.tags
    ADD CONSTRAINT fk_tags_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.top_seen
    ADD CONSTRAINT fk_top_seen_user_id_users FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.track_analyses
    ADD CONSTRAINT fk_track_analyses_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.track_instruments
    ADD CONSTRAINT fk_track_instruments_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.track_intros
    ADD CONSTRAINT fk_track_intros_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.track_lyrics
    ADD CONSTRAINT fk_track_lyrics_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.track_lyrics
    ADD CONSTRAINT fk_track_lyrics_media_file_id_media_files FOREIGN KEY (media_file_id) REFERENCES public.media_files(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.tracks
    ADD CONSTRAINT fk_tracks_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.user_achievements
    ADD CONSTRAINT fk_user_achievements_user_id_users FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.user_identities
    ADD CONSTRAINT fk_user_identities_user_id_users FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.user_item_state
    ADD CONSTRAINT fk_user_item_state_library_id_libraries FOREIGN KEY (library_id) REFERENCES public.libraries(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.user_item_state
    ADD CONSTRAINT fk_user_item_state_user_id_users FOREIGN KEY (user_id) REFERENCES public.users(id) ON DELETE CASCADE;

ALTER TABLE ONLY public.user_section_syncs
    ADD CONSTRAINT fk_user_section_syncs_connection_id_library_connections FOREIGN KEY (connection_id) REFERENCES public.library_connections(id) ON DELETE CASCADE;
"""


def statements(schema: str = SCHEMA) -> list[str]:
    """Each statement on its own (they end a line with a semicolon), for the driver."""
    found, part = [], []
    for line in schema.splitlines():
        part.append(line)
        if line.rstrip().endswith(";"):
            found.append("\n".join(part).strip())
            part = []
    assert not "".join(part).strip(), "a statement without its semicolon"
    return found


def upgrade() -> None:
    bind = op.get_bind()
    for statement in statements():
        bind.exec_driver_sql(statement)


def downgrade() -> None:
    raise NotImplementedError("The starting schema can't be undone: start from an empty database.")
