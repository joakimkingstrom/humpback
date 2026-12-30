import { ArtistNames } from '../../components/ArtistNames'
import { useArtistPastGigs } from '../../api/gigs'
import { MoreButton } from '../../components/QuickMenu'
import { menuProps, openQuickMenu, type MenuTarget } from '../../player/quickMenu'
import { start as startPlaying, usePlayingKey } from '../../player/playingOn'
import { usePlayMode } from '../../player/mode'
import { CoverOf } from '../../components/Covers'
import { SongVersions } from '../../components/SongVersions'
import { VideoCover } from '../../components/VideoCover'
import { AlbumLyricsIcon, SongLyricsIcon } from '../../components/LyricsIcon'
import { useLyricsIcons, usePlayerSettings, useTrackPreviews } from '../../api/hooks'
import { PlayButton } from '../../components/PlayButton'
import { PopularityBar } from '../../components/PopularityBar'
import { useMemo, useState } from 'react'
import { AlbumFlow, AlbumViewSwitch } from '../../components/AlbumFlow'
import { ARTIST_VIEWS, type AlbumView as AlbumsShownAs } from '../../albumViews'
import { ListensDialog } from '../../components/listens'
import { Tooltip } from '../../components/Tooltip'
import { Link } from 'react-router'
import { type Schemas } from '../../api/client'
import { useArtistAppearsOn } from '../../api/library'
import { ColumnChart } from '../../components/charts'
import { Artwork } from '../../components/library'
import { RateStars } from '../../components/RateStars'
import { Card } from '../../components/ui'
import { formatCount, formatDate, formatDuration, formatList, formatRelative } from '../../format'
import { COVER_PIXELS, type CoverSize } from '../../coverSize'
import { CoverSizeSwitch } from '../../components/CoverSizeSwitch'
import { ALBUM_GRIDS, RELEASE_HEADINGS, releaseGroups } from './shared'

export function TrackList({
  libraryId,
  tracks,
  showAlbum = false,
  showListens = false,
}: {
  libraryId: number
  tracks: Schemas['TrackOut'][]
  showAlbum?: boolean
  /** A column with the user's own listens of each song. */
  showListens?: boolean
}) {
  const lyricsIcons = useLyricsIcons()
  const previews = useTrackPreviews()
  const play = usePlayMode()
  const [versionsOf, setVersionsOf] = useState<Schemas['TrackOut'] | null>(null)
  const nowKey = usePlayingKey(libraryId)
  const twoTap = usePlayerSettings().tap === 'two'
  const songTarget = (t: Schemas['TrackOut']): MenuTarget => ({
    kind: 'song',
    libraryId,
    key: t.item_key,
    title: t.title,
    artist: t.original_title ?? (t.artist_parts?.map((p) => p.text).join('') || null),
    album: t.album_title,
    albumKey: t.album_item_key,
    artistKey: t.artist_item_key,
    thumb: t.album_thumb,
    songs: tracks.map((x) => x.item_key),
  })
  return (
    <>
      {versionsOf && (
        <SongVersions libraryId={libraryId} itemKey={versionsOf.item_key} title={versionsOf.title} onClose={() => setVersionsOf(null)} />
      )}
      <ol className="divide-y divide-border">
        {tracks.map((t, i) => (
          <li key={t.item_key} className="group/row flex items-center gap-3 py-2 text-sm" {...menuProps(songTarget(t))}>
            <span className="relative w-6 shrink-0 text-right text-xs text-muted tabular-nums">
              <span className={nowKey === t.item_key ? 'text-accent' : 'md:group-hover/row:invisible'}>
                {nowKey === t.item_key ? '♪' : showAlbum ? i + 1 : (t.number ?? '')}
              </span>
              <Tooltip
                content={twoTap ? 'Actions' : 'Play from here'}
                className="absolute inset-y-0 right-0 hidden items-center md:group-hover/row:inline-flex"
              >
                <button
                  type="button"
                  aria-label={twoTap ? `Choose what to do with ${t.title}` : `Play from ${t.title}`}
                  onClick={(e) =>
                    twoTap
                      ? openQuickMenu(songTarget(t), e.currentTarget)
                      : void startPlaying(
                          libraryId,
                          { kind: 'songs', item_keys: tracks.map((x) => x.item_key), start_item_key: t.item_key },
                          t.album_title ?? null,
                        )
                  }
                  // (Round, in the accent colour: as the preview button was.)
                  className="flex size-6 items-center justify-center rounded-full bg-accent text-on-accent shadow-sm transition-transform hover:scale-110"
                >
                  <svg viewBox="0 0 12 12" className="ml-px size-2.5" aria-hidden>
                    <path d="M3 1.5v9l7.5-4.5z" fill="currentColor" />
                  </svg>
                </button>
              </Tooltip>
            </span>
            {/* (Play: the preview is in the song's menu instead.) */}
            {previews && !play && <PlayButton libraryId={libraryId} itemKey={t.item_key} title={t.title} size="size-7" />}
            <span className="min-w-0 flex-1">
              <span className="flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => setVersionsOf(t)}
                  className="truncate text-left hover:underline"
                  title="Every version of this track"
                >
                  {t.title}
                </button>
                {t.seen_live > 0 && <SeenLive times={t.seen_live} />}
                {lyricsIcons && <SongLyricsIcon kind={t.lyrics} />}
              </span>
              {(showAlbum || t.original_title) && (
                <span className="block truncate text-xs text-muted">
                  <ArtistNames libraryId={libraryId} name={t.original_title} parts={t.artist_parts} />
                  {(t.original_title || !!t.artist_parts?.length) && showAlbum && t.album_title && ' · '}
                  {showAlbum && t.album_title}
                </span>
              )}
              {t.cover_of && <CoverOf libraryId={libraryId} trackKey={t.item_key} cover={t.cover_of} />}
            </span>
            <span className="hidden sm:inline-flex">
              <PopularityBar value={t.popularity_place} among="artist" lastfm={t.popularity} listenbrainz={t.listenbrainz_listeners} />
            </span>
            {showListens && (
              <Tooltip content="Your scrobbles of this track" className="w-10 justify-end">
                <span className="text-xs text-muted tabular-nums">{t.listens ? `${formatCount(t.listens)}×` : ''}</span>
              </Tooltip>
            )}
            <RateStars libraryId={libraryId} itemKey={t.item_key} value={t.user_rating} label={`Rate ${t.title}`} size="size-4" />
            <span className="w-10 text-right text-xs text-muted tabular-nums">{formatDuration(t.duration_ms)}</span>
            <MoreButton
              target={songTarget(t)}
              className="hidden size-7 opacity-0 focus-visible:opacity-100 group-hover/row:opacity-100 md:flex"
            />
          </li>
        ))}
      </ol>
    </>
  )
}

/** A song you've heard played at a gig you went to. */
function SeenLive({ times }: { times: number }) {
  const what = times === 1 ? 'a gig you went to' : `${formatCount(times)} gigs you went to`
  return (
    <Tooltip content={`Played at ${what}`} className="shrink-0">
      <span className="rounded-full bg-accent/15 px-1.5 py-px text-[10px] font-semibold uppercase tracking-wide text-accent">
        Seen live{times > 1 ? ` ${formatCount(times)}×` : ''}
        <span className="sr-only">: played at {what}</span>
      </span>
    </Tooltip>
  )
}

const folded = (name: string) =>
  name
    .toLowerCase()
    .replace(/^the\s+/, '')
    .trim()

/** The gigs you've been to where this artist played, each with what they played. */
export function PastGigs({ libraryId, artistKey, name }: { libraryId: number; artistKey: number; name: string }) {
  const gigs = useArtistPastGigs(libraryId, artistKey)
  const [open, setOpen] = useState<number | null>(null)
  if (!gigs.data?.length) return null
  return (
    <Card
      title="Gigs you’ve been to"
      action={
        <Link to="/gigs" className="text-sm text-accent hover:underline">
          All gigs
        </Link>
      }
    >
      <ul className="divide-y divide-border">
        {gigs.data.map((g) => {
          const setlist = g.setlists.find((s) => folded(s.artist) === folded(name))
          const others = g.artists.filter((a) => folded(a.name) !== folded(name)).map((a) => a.name)
          return (
            <li key={g.id} className="py-2.5 text-sm">
              <div className="flex flex-wrap items-baseline justify-between gap-x-3">
                <span className="font-semibold">{[g.name, g.venue].filter(Boolean).join(' · ') || 'A gig'}</span>
                <span className="text-xs text-muted tabular-nums">{formatDate(g.date)}</span>
              </div>
              <p className="text-xs text-muted">
                {[g.city, others.length ? `with ${others.slice(0, 4).join(', ')}${others.length > 4 ? '…' : ''}` : null]
                  .filter(Boolean)
                  .join(' · ')}
              </p>
              {setlist && setlist.songs.length > 0 && (
                <>
                  <button
                    type="button"
                    aria-expanded={open === g.id}
                    onClick={() => setOpen(open === g.id ? null : g.id)}
                    className="mt-1 text-xs text-accent hover:underline"
                  >
                    {open === g.id
                      ? 'Hide the setlist'
                      : `Setlist (${setlist.songs.length} ${setlist.songs.length === 1 ? 'track' : 'tracks'})`}
                  </button>
                  {open === g.id && (
                    <ol className="mt-1 list-decimal space-y-0.5 pl-6 text-xs">
                      {setlist.songs.map((song, i) => (
                        <li key={i} className={song.tape ? 'text-muted' : ''}>
                          {song.name}
                          {song.cover && <span className="text-muted"> ({song.cover} cover)</span>}
                          {song.tape && <span className="text-muted"> (tape)</span>}
                        </li>
                      ))}
                    </ol>
                  )}
                  {open === g.id && setlist.url && (
                    <a href={setlist.url} target="_blank" rel="noreferrer" className="mt-1 inline-block text-xs text-muted underline">
                      On setlist.fm
                    </a>
                  )}
                </>
              )}
            </li>
          )
        })}
      </ul>
    </Card>
  )
}

/** What's written about an artist or an album. A long text is set in columns of a width
 * that reads well: two where there's room for them, three where there's a lot (about 500 px
 * each at most), never more. A short one is in one. Until it's opened, its first lines only. */
export function Summary({ text }: { text: string | null }) {
  const [open, setOpen] = useState(false)
  if (!text) return null
  const columns = text.length > COLUMNS_FROM
  // (By the room the text has, not the window's: beside the widgets and the panels it varies.)
  const shown = columns
    ? `gap-x-8 @min-[42rem]:columns-2 @min-[78rem]:columns-3 ${open ? '' : 'h-[6lh] overflow-hidden [column-fill:auto]'}`
    : `max-w-[40rem] ${open ? '' : 'line-clamp-4'}`
  return (
    <div className="@container max-w-[98rem] text-sm text-muted">
      {/* (Opened and closed are two elements: the closed one's set height must not stay on
          the opened one, which then ran on into columns beside the page.) */}
      <p key={open ? 'open' : 'closed'} className={`whitespace-pre-line ${shown}`}>
        {text}
      </p>
      {text.length > 300 && (
        <button type="button" className="mt-1 text-accent" onClick={() => setOpen(!open)}>
          {open ? 'Less' : 'More'}
        </button>
      )}
    </div>
  )
}

/** A text this long (characters) is set in columns. */
const COLUMNS_FROM = 600

/** `over`: it's on a picture, so it's on glass of its own to be read there. */
export function BackLink({ to, label, over = false }: { to: string; label: string; over?: boolean }) {
  return (
    <Link
      to={to}
      className={`mb-4 inline-block text-sm ${over ? 'glass -my-1 rounded-full px-3 py-1 text-text hover:text-accent' : 'text-muted hover:text-text'}`}
    >
      ← {label}
    </Link>
  )
}

export function YourListens({ listens, showSongs, name }: { listens: Schemas['ItemListensOut']; showSongs: boolean; name: string }) {
  const [year, setYear] = useState<number | null>(null)
  if (!listens.listens) {
    return (
      <Card title="Your scrobbles">
        <p className="text-sm text-muted">None yet. Your listening history includes what you played and imported Last.fm scrobbles.</p>
      </Card>
    )
  }
  const unit = (n: number) => `${formatCount(n)} ${n === 1 ? 'scrobble' : 'scrobbles'}`
  return (
    <Card title="Your scrobbles">
      <div className="space-y-4">
        <div>
          <p className="font-display text-3xl font-bold">{formatCount(listens.listens)}</p>
          <p className="text-xs text-muted">
            {listens.first_at && `First ${formatDate(listens.first_at)}`}
            {listens.last_at && ` · last ${formatRelative(listens.last_at)}`}
          </p>
        </div>
        {listens.years.length > 1 && (
          <ColumnChart
            height={120}
            caption="Your scrobbles per year"
            unit={unit}
            points={listens.years.map((y) => ({ label: String(y.year), axis: String(y.year), value: y.listens }))}
            onSelect={(i) => setYear(listens.years[i].year)}
          />
        )}
        {showSongs && (
          <ol className="space-y-1.5">
            {listens.songs.slice(0, 5).map((song, i) => (
              <li key={song.name} className="flex items-center gap-3 text-sm">
                <span className="w-4 text-right text-xs text-muted tabular-nums">{i + 1}</span>
                <span className="min-w-0 flex-1 truncate">{song.name}</span>
                <span className="text-xs text-muted tabular-nums">{formatCount(song.listens)}</span>
              </li>
            ))}
          </ol>
        )}
      </div>
      {year !== null && (
        <ListensDialog
          title={`${name} in ${year}`}
          filter={{
            artist: listens.artist_keys,
            album: listens.album_key,
            start: new Date(year, 0, 1).toISOString(),
            end: new Date(year + 1, 0, 1).toISOString(),
          }}
          onClose={() => setYear(null)}
        />
      )}
    </Card>
  )
}

/** An artist's releases: grouped by type (albums, EPs, singles, live, compilations…), or
 * all in one Stage or crate, in the same order. */
export function Releases({
  libraryId,
  remember,
  artist,
  albums,
  size,
  setSize,
  view,
  setView,
}: {
  libraryId: number
  /** The artist's list's name, to come back to the album it was on. */
  remember: string
  artist: string
  albums: Schemas['AlbumSummary'][]
  size: CoverSize
  setSize: (size: CoverSize) => void
  view: AlbumsShownAs
  setView: (view: AlbumsShownAs) => void
}) {
  const lyricsIcons = useLyricsIcons()
  const ordered = releaseGroups(albums)
  const strip = useMemo(
    () => releaseGroups(albums).flatMap(([, items]) => items.map((al) => ({ ...al, artist_title: artist }))),
    [albums, artist],
  )
  const title = ordered.length > 1 ? 'Releases' : 'Albums'
  if (view === 'crate' && albums.length > 0)
    return (
      <Card title={title} action={<AlbumViewSwitch value={view} onChange={setView} views={ARTIST_VIEWS} />}>
        <AlbumFlow libraryId={libraryId} albums={strip} total={strip.length} mode="crate" showArtist={false} remember={remember} />
      </Card>
    )
  return (
    <>
      {ordered.map(([type, items]) => (
        <Card
          key={type}
          title={ordered.length > 1 ? (RELEASE_HEADINGS[type] ?? type) : 'Albums'}
          action={
            type === ordered[0][0] ? (
              <div className="flex flex-wrap justify-end gap-2">
                <AlbumViewSwitch value={view} onChange={setView} views={ARTIST_VIEWS} />
                <CoverSizeSwitch value={size} onChange={setSize} />
              </div>
            ) : undefined
          }
        >
          <ul className={ALBUM_GRIDS[size]}>
            {items.map((al) => (
              <li key={al.item_key}>
                <Link
                  to={`/library/albums/${al.item_key}`}
                  className="group block"
                  {...menuProps({ kind: 'album', libraryId, key: al.item_key, title: al.title, artist, thumb: al.thumb })}
                >
                  <VideoCover video={al.video}>
                    <Artwork
                      libraryId={libraryId}
                      path={al.thumb}
                      title={al.title}
                      size={COVER_PIXELS[size]}
                      className="w-full group-hover:opacity-85"
                    />
                  </VideoCover>
                  <div className="mt-2 truncate text-sm font-medium">{al.title}</div>
                </Link>
                <div className="flex items-center justify-between gap-2 text-xs text-muted">
                  <span className="flex items-center gap-1.5">
                    {al.year ?? ''}
                    {lyricsIcons && <AlbumLyricsIcon lyrics={al.lyrics} />}
                  </span>
                  <RateStars
                    libraryId={libraryId}
                    itemKey={al.item_key}
                    value={al.user_rating}
                    label={`Rate ${al.title}`}
                    size="size-3.5"
                  />
                </div>
              </li>
            ))}
          </ul>
        </Card>
      ))}
    </>
  )
}

/** How many of the tracks they're featured on show at first. */
const FEATURED = 10

/** Tracks by others that the artist is a guest on, the most popular first. */
export function FeaturedOn({ libraryId, artistKey }: { libraryId: number; artistKey: number }) {
  const featured = useArtistAppearsOn(libraryId, artistKey).data?.featured ?? []
  const [all, setAll] = useState(false)
  if (featured.length === 0) return null
  return (
    <Card title="Featured on">
      <TrackList libraryId={libraryId} tracks={all ? featured : featured.slice(0, FEATURED)} showAlbum />
      {featured.length > FEATURED && (
        <button type="button" onClick={() => setAll(!all)} className="mt-3 text-sm text-accent hover:underline">
          {all ? 'Show fewer' : `Show all ${formatCount(featured.length)}`}
        </button>
      )}
    </Card>
  )
}

/** Others' albums with tracks of the artist's own (compilations), and which those are. Tracks
 * they're a guest on are in "Featured on". */
export function AppearsOn({ libraryId, artistKey, size }: { libraryId: number; artistKey: number; size: CoverSize }) {
  const appears = useArtistAppearsOn(libraryId, artistKey)
  const albums = (appears.data?.albums ?? [])
    .map((al) => ({ ...al, songs: al.songs.filter((s) => !s.guest) }))
    .filter((al) => al.songs.length > 0)
  if (albums.length === 0) return null
  return (
    <Card title="Appears on">
      <ul className={ALBUM_GRIDS[size]}>
        {albums.map((al) => {
          const songs = al.songs.map((s) => s.title)
          return (
            <li key={al.item_key}>
              <Link
                to={`/library/albums/${al.item_key}`}
                className="group block"
                {...menuProps({
                  kind: 'album',
                  libraryId,
                  key: al.item_key,
                  title: al.title,
                  artist: al.artist_title,
                  artistKey: al.artist_item_key,
                  thumb: al.thumb,
                })}
              >
                <VideoCover video={al.video}>
                  <Artwork
                    libraryId={libraryId}
                    path={al.thumb}
                    title={al.title}
                    size={COVER_PIXELS[size]}
                    className="w-full group-hover:opacity-85"
                  />
                </VideoCover>
                <div className="mt-2 truncate text-sm font-medium">{al.title}</div>
              </Link>
              <div className="truncate text-xs text-muted">
                {al.artist_item_key ? (
                  <Link
                    to={`/library/artists/${al.artist_item_key}`}
                    className="hover:text-text hover:underline"
                    {...menuProps({ kind: 'artist', libraryId, key: al.artist_item_key, title: al.artist_title ?? 'Artist' })}
                  >
                    {al.artist_title}
                  </Link>
                ) : (
                  al.artist_title
                )}
                {al.year ? ` · ${al.year}` : ''}
              </div>
              <Tooltip content={songs.join(', ')}>
                <div className="truncate text-xs text-muted">{formatList(songs)}</div>
              </Tooltip>
            </li>
          )
        })}
      </ul>
    </Card>
  )
}
