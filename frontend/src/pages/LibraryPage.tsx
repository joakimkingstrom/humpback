import { useArtistPastGigs } from '../api/gigs'
import { MoreButton, OutsideArtist } from '../components/QuickMenu'
import { menuProps, openQuickMenu, type MenuTarget } from '../player/quickMenu'
import { HERO_LOGO, heroBase, heroPosition, heroSizeOf, heroStart, heroSteps } from '../components/heroSize'
import { start as startPlaying, usePlayer } from '../player/engine'
import { usePlayMode } from '../player/mode'
import { setPageSteps } from '../player/pageSteps'
import { useArtistGigs, useArtistsWithGigs } from '../api/live'
import { GigMarker } from '../components/GigMarker'
import { GigRow } from '../components/GigRow'
import { SongSources } from '../components/SongSources'
import { ArtistCovers, CoverOf } from '../components/Covers'
import { SongVersions } from '../components/SongVersions'
import { VideoCover } from '../components/VideoCover'
import { AlbumCoverView } from '../components/AlbumCoverView'
import { ArtistPictureView } from '../components/ArtistPictureView'
import { AlbumLyricsIcon, SongLyricsIcon } from '../components/LyricsIcon'
import { useLyricsIcons, usePlayerSettings, useSetPreferences, useTrackPreviews } from '../api/hooks'
import { PlayButton } from '../components/PlayButton'
import { Fragment, useDeferredValue, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { AlbumFlow, AlbumViewSwitch, JumpTo, type IndexEntry } from '../components/AlbumFlow'
import { savedIndex } from '../flowSpots'
import { ALBUM_VIEWS, ARTIST_VIEWS, PLAY_VIEWS, useStageWide, type AlbumView as AlbumsShownAs, type FlowMode } from '../albumViews'
import { ListensDialog } from '../components/listens'
import { ArtistHeaderButton } from './ArtistLogosPage'
import { Select } from '../components/Select'
import { Tooltip } from '../components/Tooltip'
import { Link, Navigate, useParams, useSearchParams } from 'react-router'
import { errorMessage, type Schemas } from '../api/client'
import {
  imageUrl,
  useAlbum,
  useArtist,
  useArtistAppearsOn,
  useArtistCovers,
  useArtistMembers,
  useArtistNeighbours,
  useArtistSoundsLike,
  useArtistsAhead,
  useAlbumIndex,
  useActiveLibrary,
  useAlbumWindow,
  useArtistIndex,
  useArtistWindow,
  useArtists,
  useLibraryAlbums,
  useTags,
  type AlbumSort,
  type ArtistSort,
  type TagKind,
} from '../api/library'
import { ColumnChart } from '../components/charts'
import { Artwork } from '../components/library'
import { BandMembers } from '../components/BandMembers'
import { RateStars } from '../components/RateStars'
import { useLibrary } from '../components/useLibrary'
import { AlbumFiles, ArtistFiles } from '../components/MusicFiles'
import { ArtistInfoButton } from '../components/ArtistInfoDialog'
import { EditTagsButton } from '../components/EditTagsDialog'
import { ArtistNfo } from '../components/NfoCards'
import { TagHistory } from '../components/TagEditor'
import { TagChips } from '../components/TagChip'
import { Segmented } from '../components/Segmented'
import { Card, Chip, Notice, Spinner } from '../components/ui'
import { fieldClass, pillClass } from '../components/looks'
import {
  formatCompact,
  formatCount,
  formatDate,
  formatDuration,
  formatList,
  formatRelative,
  formatYearsActive,
  isVariousArtists,
} from '../format'
import { countryFlag, countryName } from '../places'
import { InfoNote } from '../components/InfoNote'
import { COVER_PIXELS, useCoverSize, type CoverSize } from '../coverSize'
import { useStoredChoice } from '../storedChoice'
import { CoverSizeSwitch } from '../components/CoverSizeSwitch'
import { AboutCredit } from '../components/AboutCredit'
import { SourceRatings } from '../components/SourceRatings'
import { aboutText } from '../aboutText'

const SORTS: { value: ArtistSort; label: string }[] = [
  { value: 'title', label: 'Name' },
  { value: 'popularity', label: 'Popularity' },
  { value: 'plays', label: 'Most played' },
  { value: 'rating', label: 'Your rating' },
  { value: 'added', label: 'Recently added' },
  { value: 'country', label: 'Country (A–Z)' },
]
const ARTIST_SORT_KEYS = SORTS.map((s) => s.value)

/** Library → Artists or Albums: the old address (/library, ?view=albums) goes to the page. */
export function LibraryPage() {
  const [params] = useSearchParams()
  return <Navigate to={params.get('view') === 'albums' ? '/library/albums' : '/library/artists'} replace />
}

/** Library → Artists: searchable, and filtered by genre, style, or mood. */
export function LibraryArtistsPage() {
  const { active, blocker } = useLibrary()
  return blocker ?? <ArtistsView libraryId={active!.id} />
}

/** Library → Albums: searchable by album or artist, filtered by tag and release type. */
export function LibraryAlbumsPage() {
  const { active, blocker } = useLibrary()
  return blocker ?? <AlbumsView libraryId={active!.id} />
}

/** Genres, styles, or moods: which the chips under the search row are. */
function TagKindSwitch({ value, onChange }: { value: TagKind; onChange: (kind: TagKind) => void }) {
  // Not on narrow windows, like the chips: too little room for them to be of use.
  return <Segmented label="Filter by" value={value} options={FILTER_KINDS} onChange={onChange} className="max-sm:hidden" />
}

function ArtistsView({ libraryId }: { libraryId: number }) {
  const [query, setQuery] = useState('')
  const [sort, setSort] = useStoredChoice<ArtistSort>('library-artists-sort', ARTIST_SORT_KEYS, 'title')
  const [tag, setTag] = useState<number | null>(null)
  const [kind, setKind] = useStoredChoice<TagKind>('library-artists-tag-kind', TAG_KIND_KEYS, 'genre')
  const [size, setSize] = useCoverSize('library-cover-size')
  const deferredQuery = useDeferredValue(query.trim())
  return (
    <>
      <input
        type="search"
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        placeholder="Search artists"
        className={`mb-3 w-full ${fieldClass}`}
        aria-label="Search artists"
      />
      <TagFilter
        libraryId={libraryId}
        kind={kind}
        selected={tag}
        onSelect={setTag}
        start={
          <TagKindSwitch
            value={kind}
            onChange={(k) => {
              setKind(k)
              setTag(null)
            }}
          />
        }
        end={
          <>
            <CoverSizeSwitch value={size} onChange={setSize} />
            <Select label="Sort by" value={sort} onChange={setSort} options={SORTS} />
          </>
        }
      />
      <ArtistGrid libraryId={libraryId} q={deferredQuery} sort={sort} tag={tag} size={size} />
    </>
  )
}

const ALBUM_SORTS: { value: AlbumSort; label: string }[] = [
  { value: 'artist', label: 'Artist' },
  { value: 'title', label: 'Title' },
  { value: 'newest', label: 'Newest' },
  { value: 'oldest', label: 'Oldest' },
  { value: 'added', label: 'Recently added' },
  { value: 'rating', label: 'Your rating' },
  { value: 'plays', label: 'Most played' },
  { value: 'popularity', label: 'Popularity' },
]
const ALBUM_SORT_KEYS = ALBUM_SORTS.map((s) => s.value)

/** Release types as the type filter names them (others as the library has them). */
const TYPE_NAMES: Record<string, string> = {
  Album: 'Albums',
  EP: 'EPs',
  Single: 'Singles',
  Compilation: 'Compilations',
  Live: 'Live',
  Soundtrack: 'Soundtracks',
  Remix: 'Remixes',
  Demo: 'Demos',
  Mixtape: 'Mixtapes',
}

function AlbumsView({ libraryId }: { libraryId: number }) {
  const [query, setQuery] = useState('')
  const [sort, setSort] = useStoredChoice<AlbumSort>('library-albums-sort', ALBUM_SORT_KEYS, 'artist')
  const [tag, setTag] = useState<number | null>(null)
  const [kind, setKind] = useStoredChoice<TagKind>('library-albums-tag-kind', TAG_KIND_KEYS, 'genre')
  const [type, setType] = useState<string | null>(null)
  const [size, setSize] = useCoverSize('library-album-size')
  const [explored, setExplored] = useStoredChoice<AlbumsShownAs>('library-albums-view', ALBUM_VIEWS, 'grid')
  // Play mode browses on the Stage or in the crate (its own choice, the Stage first).
  const play = usePlayMode()
  const [played, setPlayed] = useStoredChoice<AlbumsShownAs>('play-albums-view', PLAY_VIEWS, 'stage')
  const [view, setView] = play ? [played, setPlayed] : [explored, setExplored]
  // (Play: the Stage always the page's whole width, no button for it.)
  const [stageWide, setWide] = useStageWide()
  const wide = play || stageWide
  const q = useDeferredValue(query.trim())
  const albums = useLibraryAlbums(libraryId, q, sort, tag, type)
  const counts = albums.data?.pages[0]?.types ?? {}
  const types = Object.entries(counts).sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
  const all = types.reduce((n, [, c]) => n + c, 0)
  return (
    <>
      <input
        type="search"
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        placeholder="Search albums or artists"
        className={`mb-3 w-full ${fieldClass}`}
        aria-label="Search albums or artists"
      />
      <TagFilter
        libraryId={libraryId}
        kind={kind}
        selected={tag}
        onSelect={setTag}
        className="mb-3"
        start={
          <TagKindSwitch
            value={kind}
            onChange={(k) => {
              setKind(k)
              setTag(null)
            }}
          />
        }
        end={
          <>
            <AlbumViewSwitch value={view} onChange={setView} views={play ? PLAY_VIEWS : undefined} />
            {view === 'grid' && <CoverSizeSwitch value={size} onChange={setSize} />}
            <Select label="Sort by" value={sort} onChange={setSort} options={ALBUM_SORTS} />
          </>
        }
      />
      <div className="mb-5 flex items-center gap-3">
        <div className="no-scrollbar flex min-w-0 flex-1 gap-2 overflow-x-auto py-1" role="group" aria-label="Release type">
          {([[null, 'All', all], ...types.map(([t, n]) => [t, TYPE_NAMES[t] ?? t, n])] as [string | null, string, number][]).map(
            ([value, label, n]) => {
              const on = type === value
              return (
                <Chip key={value ?? 'all'} on={on} onClick={() => setType(value)} className="shrink-0">
                  {label} <span className="tabular-nums opacity-75">{formatCount(n)}</span>
                </Chip>
              )
            },
          )}
        </div>
      </div>
      {view === 'grid' ? (
        <AlbumGrid key={`${q}|${sort}|${tag}|${type}`} libraryId={libraryId} albums={albums} size={size} filters={{ q, sort, tag, type }} />
      ) : (
        // Back to the first album when what's shown changes.
        <AlbumFlowView
          key={`${q}|${sort}|${tag}|${type}`}
          remember={`albums:${libraryId}:${q}|${sort}|${tag}|${type}`}
          libraryId={libraryId}
          albums={albums}
          filters={{ q, sort, tag, type }}
          mode={view}
          wide={wide}
          onWide={play ? undefined : setWide}
        />
      )}
    </>
  )
}

function AlbumFlowView({
  libraryId,
  albums,
  filters,
  mode,
  wide,
  onWide,
  remember,
}: {
  libraryId: number
  albums: ReturnType<typeof useLibraryAlbums>
  /** What the list is filtered and sorted by. */
  filters: { q: string; sort: AlbumSort; tag: number | null; type: string | null }
  mode: FlowMode
  wide: boolean
  onWide?: (wide: boolean) => void
  /** The list's name, to come back to the album it was on. */
  remember: string
}) {
  const first = albums.isPlaceholderData ? undefined : albums.data?.pages[0]
  // The albums by position: the page it was left on is fetched along with the first.
  const saved = useMemo(() => savedIndex(remember), [remember])
  const window = useAlbumWindow(libraryId, filters.q, filters.sort, filters.tag, filters.type, first, saved === undefined ? [] : [saved])
  const index = useAlbumIndex(libraryId, filters.q, filters.sort, filters.tag, filters.type)
  if (albums.isPending || albums.isPlaceholderData) return <Spinner />
  if (albums.isError) return <Notice tone="error">{errorMessage(albums.error)}</Notice>
  return (
    <AlbumFlow
      libraryId={libraryId}
      albums={window.albums}
      total={first?.total ?? 0}
      want={window.want}
      index={index.data}
      mode={mode}
      wide={wide}
      onWide={onWide}
      remember={remember}
    />
  )
}

/** An album in a grid of covers: the cover, its title, the artist and year, the rating. */
function AlbumTile({ libraryId, al, size }: { libraryId: number; al: Schemas['AlbumListPage']['items'][number]; size: CoverSize }) {
  return (
    <>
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
            className="w-full transition-opacity group-hover:opacity-85"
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
        {[al.year, al.release_type !== 'Album' ? al.release_type : null]
          .filter(Boolean)
          .map((p) => ` · ${p}`)
          .join('')}
      </div>
      <RateStars libraryId={libraryId} itemKey={al.item_key} value={al.user_rating} label={`Rate ${al.title}`} size="size-3.5" />
    </>
  )
}

function AlbumGrid({
  libraryId,
  albums,
  size,
  filters,
}: {
  libraryId: number
  albums: ReturnType<typeof useLibraryAlbums>
  size: CoverSize
  /** What the list is filtered and sorted by. */
  filters: { q: string; sort: AlbumSort; tag: number | null; type: string | null }
}) {
  // Letters, or decades, down the side to jump to.
  const first = albums.data?.pages[0]
  // The albums by position: the grid is as long as the list, filled in where it's looked at.
  const { albums: items, want } = useAlbumWindow(libraryId, filters.q, filters.sort, filters.tag, filters.type, first)
  const index = useAlbumIndex(libraryId, filters.q, filters.sort, filters.tag, filters.type)
  if (albums.isPending) return <Spinner />
  if (albums.isError) return <Notice tone="error">{errorMessage(albums.error)}</Notice>
  const total = first?.total ?? 0
  return (
    <>
      <p className="mb-3 text-xs text-muted">
        {formatCount(total)} {total === 1 ? 'album' : 'albums'}
      </p>
      {total === 0 ? (
        <p className="text-sm text-muted">No albums match.</p>
      ) : (
        <WindowGrid
          items={items}
          want={albums.isPlaceholderData ? nothing : want}
          size={size}
          label="Albums"
          index={albums.isPlaceholderData ? undefined : index.data}
        >
          {(al) => <AlbumTile libraryId={libraryId} al={al} size={size} />}
        </WindowGrid>
      )}
    </>
  )
}

const nothing = () => {}
/** How far above and below the window a grid's covers are asked for (px). */
const AHEAD = 600
/** What a sticky header covers at the top of the window (px): the row under it is the first in view. */
const UNDER_HEADER = 96

/** A grid of covers as long as the whole list: the ones not fetched yet are empty squares,
 * and `want` hears which positions are in view (so the scrollbar is the whole library's, and
 * any position can be jumped to). `index`: letters (or decades) to jump to, down the side. */
function WindowGrid<T>({
  items,
  want,
  size,
  label,
  round = false,
  index,
  children,
}: {
  items: (T | null)[]
  want: (from: number, to: number) => void
  size: CoverSize
  label: string
  /** Round pictures (artists). */
  round?: boolean
  index?: IndexEntry[]
  children: (item: T) => ReactNode
}) {
  const list = useRef<HTMLUListElement>(null)
  // The first position in view (for the letter that's lit).
  const [top, setTop] = useState(0)
  const count = items.length
  useLayoutEffect(() => {
    const ul = list.current
    if (!ul || count === 0) return
    let frame = 0
    const measure = () => {
      frame = 0
      // Every row as tall as the first cover with its lines, so an empty square takes the
      // room its cover will.
      const height = (ul.firstElementChild?.firstElementChild as HTMLElement | null)?.offsetHeight ?? 0
      if (!height) return
      ul.style.gridAutoRows = `${height}px`
      const style = getComputedStyle(ul)
      const columns = Math.max(1, style.gridTemplateColumns.split(' ').length)
      const row = height + (parseFloat(style.rowGap) || 0)
      const box = ul.getBoundingClientRect()
      const from = Math.max(0, Math.floor((-box.top - AHEAD) / row)) * columns
      const to = Math.max(0, Math.ceil((window.innerHeight - box.top + AHEAD) / row)) * columns
      want(Math.min(from, count - 1), Math.min(to, count - 1))
      setTop(Math.min(count - 1, Math.max(0, Math.floor((UNDER_HEADER - box.top) / row)) * columns))
    }
    const soon = () => {
      if (!frame) frame = requestAnimationFrame(measure)
    }
    measure()
    const observer = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(soon)
    observer?.observe(ul)
    // (The first cover too: its lines can change height with the font, which the grid, at a
    // set row height, wouldn't show.)
    if (ul.firstElementChild?.firstElementChild) observer?.observe(ul.firstElementChild.firstElementChild)
    // (Whichever element scrolls: scroll events don't bubble, so they're caught on the way down.)
    window.addEventListener('scroll', soon, { capture: true, passive: true })
    window.addEventListener('resize', soon)
    return () => {
      cancelAnimationFrame(frame)
      observer?.disconnect()
      window.removeEventListener('scroll', soon, { capture: true })
      window.removeEventListener('resize', soon)
    }
  }, [count, size, want])
  const jump = (position: number) => list.current?.children[position]?.scrollIntoView?.({ block: 'start' })
  return (
    <div className="flex items-start gap-2">
      <ul ref={list} className={`${ARTIST_GRIDS[size]} min-w-0 flex-1`} aria-label={label}>
        {items.map((item, i) =>
          item ? (
            <li key={i} className="scroll-mt-24">
              <div>{children(item)}</div>
            </li>
          ) : (
            <li key={i} aria-hidden className="scroll-mt-24 [content-visibility:auto]">
              <div className={`aspect-square w-full bg-surface-2/60 ${round ? 'rounded-full' : 'rounded-lg'}`} />
            </li>
          ),
        )}
      </ul>
      {index && index.length > 1 && (
        <JumpTo
          vertical
          index={index}
          current={top}
          onJump={jump}
          className="sticky top-20 h-[calc(100dvh-13rem)] max-h-[40rem] shrink-0"
        />
      )}
    </div>
  )
}

const FILTER_KINDS: [TagKind, string][] = [
  ['genre', 'Genres'],
  ['style', 'Styles'],
  ['mood', 'Moods'],
]
const TAG_KIND_KEYS = FILTER_KINDS.map(([k]) => k)

/** Under the search: genres, styles, or moods (`start`, the switch for `kind`), the ones to
 * filter by as chips, and the cover size and sort on the right (`end`). The switch and the chips
 * are left out on narrow windows. */
function TagFilter({
  libraryId,
  kind,
  selected,
  onSelect,
  start,
  end,
  className = 'mb-5',
}: {
  libraryId: number
  kind: TagKind
  selected: number | null
  onSelect: (id: number | null) => void
  /** At the start of the row (the kind of tag). */
  start?: ReactNode
  /** At the right end of the row (the cover size and the sort). */
  end?: ReactNode
  className?: string
}) {
  const tags = useTags(libraryId, kind)
  const label = FILTER_KINDS.find(([k]) => k === kind)?.[1] ?? ''
  const chosen = tags.data?.find((t) => t.id === selected)
  return (
    // The kind switch, the chips (scrolling sideways in the room between), and the size and sort.
    <div className={`flex items-center gap-3 ${className}`}>
      {start && <div className="flex shrink-0 gap-2">{start}</div>}
      <div
        className="no-scrollbar flex min-w-0 flex-1 gap-2 overflow-x-auto py-1 max-sm:hidden"
        role="group"
        aria-label={`Filter by ${label.toLowerCase()}`}
      >
        {tags.data?.length === 0 && <span className="py-1 text-xs text-muted">No {label.toLowerCase()} yet.</span>}
        {tags.data?.slice(0, 40).map((t) => {
          const on = t.id === selected
          return (
            <Chip key={t.id} on={on} onClick={() => onSelect(on ? null : t.id)} className={`shrink-0 ${kind === 'mood' ? 'italic' : ''}`}>
              {t.name}
            </Chip>
          )
        })}
      </div>
      {chosen && (
        <Link to={`/library/tags/${chosen.id}`} className="shrink-0 py-1 text-xs text-accent hover:underline max-sm:hidden">
          {chosen.name} page →
        </Link>
      )}
      {end && <div className="ml-auto flex shrink-0 gap-2 max-sm:shrink max-sm:flex-wrap max-sm:justify-end">{end}</div>}
    </div>
  )
}

/** The library's artists, by cover size. */
const ARTIST_GRIDS: Record<CoverSize, string> = {
  small: 'grid grid-cols-3 gap-3 sm:grid-cols-4 md:grid-cols-6 lg:grid-cols-8',
  medium: 'grid grid-cols-2 gap-4 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-6',
  large: 'grid grid-cols-1 gap-5 min-[420px]:grid-cols-2 md:grid-cols-3 lg:grid-cols-4',
}
/** An artist's albums (in the wider column), by cover size. */
const ALBUM_GRIDS: Record<CoverSize, string> = {
  small: 'grid grid-cols-3 gap-3 sm:grid-cols-4 md:grid-cols-5',
  medium: 'grid grid-cols-2 gap-4 sm:grid-cols-3',
  large: 'grid grid-cols-1 gap-5 min-[420px]:grid-cols-2',
}

/** An artist in a grid: the picture (marked when there's a gig coming), the name, the rating. */
function ArtistTile({
  libraryId,
  a,
  size,
  gig,
}: {
  libraryId: number
  a: Schemas['ArtistPage']['items'][number]
  size: CoverSize
  gig: boolean
}) {
  return (
    <>
      <Link
        to={`/library/artists/${a.item_key}`}
        className="group block"
        {...menuProps({ kind: 'artist', libraryId, key: a.item_key, title: a.title, thumb: a.thumb })}
      >
        <div className="relative">
          <Artwork
            libraryId={libraryId}
            path={a.thumb}
            title={a.title}
            size={COVER_PIXELS[size]}
            round
            className="w-full transition-opacity group-hover:opacity-85"
          />
          {gig && <GigMarker className="bottom-[6%] right-[6%] size-7" />}
        </div>
        <div className="mt-2 truncate text-center text-sm font-medium">{a.title}</div>
      </Link>
      <div className="flex justify-center">
        <RateStars libraryId={libraryId} itemKey={a.item_key} value={a.user_rating} label={`Rate ${a.title}`} size="size-3.5" />
      </div>
    </>
  )
}

function ArtistGrid({
  libraryId,
  q,
  sort,
  tag,
  size,
}: {
  libraryId: number
  q: string
  sort: ArtistSort
  tag: number | null
  size: CoverSize
}) {
  if (sort === 'country') return <ArtistsByCountry libraryId={libraryId} q={q} tag={tag} size={size} />
  // (Made afresh when what's listed changes: it starts at the top of the new list.)
  return <ArtistsByPosition key={`${q}|${sort}|${tag}`} libraryId={libraryId} q={q} sort={sort} tag={tag} size={size} />
}

function ArtistsByPosition({
  libraryId,
  q,
  sort,
  tag,
  size,
}: {
  libraryId: number
  q: string
  sort: ArtistSort
  tag: number | null
  size: CoverSize
}) {
  // Letters down the side to jump to.
  const artists = useArtists(libraryId, q, sort, tag)
  const withGigs = useArtistsWithGigs(libraryId)
  const first = artists.data?.pages[0]
  const { items, want } = useArtistWindow(libraryId, q, sort, tag, first)
  const index = useArtistIndex(libraryId, q, sort, tag)
  if (artists.isPending) return <Spinner />
  if (artists.isError) return <Notice tone="error">{errorMessage(artists.error)}</Notice>
  const total = first?.total ?? 0
  return (
    <>
      <p className="mb-3 text-xs text-muted">
        {formatCount(total)} {total === 1 ? 'artist' : 'artists'}
      </p>
      {total === 0 ? (
        <p className="text-sm text-muted">No artists match.</p>
      ) : (
        <WindowGrid
          items={items}
          want={artists.isPlaceholderData ? nothing : want}
          size={size}
          label="Artists"
          round
          index={artists.isPlaceholderData ? undefined : index.data}
        >
          {(a) => <ArtistTile libraryId={libraryId} a={a} size={size} gig={withGigs.data?.has(a.item_key) === true} />}
        </WindowGrid>
      )}
    </>
  )
}

/** Artists by country: each country a heading, more fetched as the end comes into view. */
function ArtistsByCountry({ libraryId, q, tag, size }: { libraryId: number; q: string; tag: number | null; size: CoverSize }) {
  const artists = useArtists(libraryId, q, 'country', tag)
  const withGigs = useArtistsWithGigs(libraryId)
  const sentinel = useRef<HTMLDivElement>(null)
  const { hasNextPage, isFetchingNextPage, fetchNextPage } = artists

  // Load the next page when the end of the grid scrolls into view.
  useEffect(() => {
    const el = sentinel.current
    if (!el || !hasNextPage) return
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries[0]?.isIntersecting && !isFetchingNextPage) void fetchNextPage()
      },
      { rootMargin: '600px' },
    )
    observer.observe(el)
    return () => observer.disconnect()
  }, [hasNextPage, isFetchingNextPage, fetchNextPage])

  if (artists.isPending) return <Spinner />
  if (artists.isError) return <Notice tone="error">{errorMessage(artists.error)}</Notice>
  const items = artists.data.pages.flatMap((p) => p.items)
  const total = artists.data.pages[0]?.total ?? 0

  return (
    <>
      <p className="mb-3 text-xs text-muted">
        {formatCount(total)} {total === 1 ? 'artist' : 'artists'}
      </p>
      {items.length === 0 ? (
        <p className="text-sm text-muted">No artists match.</p>
      ) : (
        <ul className={ARTIST_GRIDS[size]}>
          {items.map((a, i) => (
            <Fragment key={a.item_key}>
              {(i === 0 || (items[i - 1].country_code ?? null) !== (a.country_code ?? null)) && (
                <li
                  className="col-span-full mt-2 flex items-center gap-2 border-b border-border pb-1 text-sm font-semibold first:mt-0"
                  aria-label={a.country_code ? countryName(a.country_code) : 'Country not known'}
                >
                  <span aria-hidden className="text-lg leading-none">
                    {a.country_code ? countryFlag(a.country_code) : '🌐'}
                  </span>
                  {a.country_code ? countryName(a.country_code) : 'Not known (yet)'}
                </li>
              )}
              <li>
                <ArtistTile libraryId={libraryId} a={a} size={size} gig={withGigs.data?.has(a.item_key) === true} />
              </li>
            </Fragment>
          ))}
        </ul>
      )}
      <div ref={sentinel} className="flex justify-center py-6">
        {isFetchingNextPage && <Spinner small />}
      </div>
    </>
  )
}

function TrackList({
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
  const player = usePlayer()
  const nowKey = player.libraryId === libraryId ? (player.items[player.index]?.item_key ?? null) : null
  const twoTap = usePlayerSettings().tap === 'two'
  const songTarget = (t: Schemas['TrackOut']): MenuTarget => ({
    kind: 'song',
    libraryId,
    key: t.item_key,
    title: t.title,
    artist: t.original_title,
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
                  {[t.original_title, showAlbum ? t.album_title : null].filter(Boolean).join(' · ')}
                </span>
              )}
              {t.cover_of && <CoverOf libraryId={libraryId} trackKey={t.item_key} cover={t.cover_of} />}
            </span>
            <Tooltip content="Last.fm listeners" className="hidden w-14 justify-end sm:inline-flex">
              <span className="text-xs text-muted tabular-nums">{formatCompact(t.popularity)}</span>
            </Tooltip>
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
function PastGigs({ libraryId, artistKey, name }: { libraryId: number; artistKey: number; name: string }) {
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
function Summary({ text }: { text: string | null }) {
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

function BackLink({ to, label }: { to: string; label: string }) {
  return (
    <Link to={to} className="mb-4 inline-block text-sm text-muted hover:text-text">
      ← {label}
    </Link>
  )
}

function YourListens({ listens, showSongs, name }: { listens: Schemas['ItemListensOut']; showSongs: boolean; name: string }) {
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

const RELEASE_ORDER = ['Album', 'EP', 'Single', 'Live', 'Compilation', 'Soundtrack']
const RELEASE_HEADINGS: Record<string, string> = {
  Album: 'Albums',
  EP: 'EPs',
  Single: 'Singles',
  Live: 'Live',
  Compilation: 'Compilations',
  Soundtrack: 'Soundtracks',
}

/** An artist's releases grouped by type (albums, EPs, singles, live, compilations…), each
 * group in the order given (oldest first), as the artist page shows them. */
function releaseGroups(albums: Schemas['AlbumSummary'][]): [string, Schemas['AlbumSummary'][]][] {
  const groups = new Map<string, Schemas['AlbumSummary'][]>()
  for (const al of albums) groups.set(al.release_type ?? 'Album', [...(groups.get(al.release_type ?? 'Album') ?? []), al])
  const rank = (type: string) => {
    const i = RELEASE_ORDER.indexOf(type)
    return i < 0 ? RELEASE_ORDER.length : i
  }
  return [...groups.entries()].sort(([a], [b]) => rank(a) - rank(b) || a.localeCompare(b))
}

/** An artist's releases: grouped by type (albums, EPs, singles, live, compilations…), or
 * all in one Stage or crate, in the same order. */
function Releases({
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

/** Others' albums the artist is on (compilations, guest spots), with their songs on each. */
function AppearsOn({ libraryId, artistKey, size }: { libraryId: number; artistKey: number; size: CoverSize }) {
  const appears = useArtistAppearsOn(libraryId, artistKey)
  if (!appears.data || appears.data.albums.length === 0) return null
  return (
    <Card title="Appears on">
      <ul className={ALBUM_GRIDS[size]}>
        {appears.data.albums.map((al) => {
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

export function ArtistPage() {
  const { blocker, active } = useLibrary()
  const key = Number(useParams().key)
  const play = usePlayMode()
  if (blocker) return blocker
  return (
    <>
      <ArtistView libraryId={active!.id} artistKey={key} />
      {/* Edits to this artist's files, with undo (server owners; Explore: Play is for playing). */}
      {active!.is_owner && !play && (
        <div className="mt-4 space-y-4">
          <ArtistFiles libraryId={active!.id} artistKey={key} />
          <ArtistNfo libraryId={active!.id} artistKey={key} />
          <TagHistory libraryId={active!.id} artist={key} collapsible="artist-tag-history" />
        </div>
      )}
    </>
  )
}

type HeroArtist = {
  item_key: number
  title: string
  art: string | null
  fanart?: Schemas['ArtistFanartOut'] | null
  albums?: { thumb: string | null }[]
}

/** The covers a header can be made of: "Various Artists" has no face, so their releases
 * stand in (unless the owner chose a picture for them). None: no collage. */
function heroCovers(a: HeroArtist): string[] {
  if (!isVariousArtists(a.title) || (a.fanart?.background && a.fanart.background_chosen)) return []
  return [...new Set((a.albums ?? []).map((al) => al.thumb).filter((t): t is string => Boolean(t)))]
}

const COLLAGE_TILES = 96 // enough for four rows on the widest window

/** The covers in an order of their own for each `seed`, gone through again until there are
 * enough to fill the header. */
function collageOf(covers: string[], seed: number): string[] {
  let state = seed >>> 0
  const random = () => {
    // (mulberry32: the same order every time for the same seed.)
    state = (state + 0x6d2b79f5) >>> 0
    let t = state
    t = Math.imul(t ^ (t >>> 15), t | 1)
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61)
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
  const out: string[] = []
  while (covers.length > 0 && out.length < COLLAGE_TILES) {
    const round = [...covers]
    for (let i = round.length - 1; i > 0; i--) {
      const j = Math.floor(random() * (i + 1))
      ;[round[i], round[j]] = [round[j], round[i]]
    }
    out.push(...round)
  }
  return out.slice(0, COLLAGE_TILES)
}

/** Where Play's artist header's picture comes from, decided before anything's drawn (so the
 * header doesn't come and go): Plex's (the server owner's choice) when it has one, else
 * fanart.tv's background; none, no header. */
function heroPicture(a: HeroArtist): 'fanart' | 'plex' | 'collage' | null {
  if (a.fanart?.background && a.fanart.background_chosen) return 'fanart' // (the owner chose it: before the library's own)
  if (heroCovers(a).length > 0) return 'collage'
  return a.art ? 'plex' : a.fanart?.background ? 'fanart' : null
}

/** The hero's size button: what the next size is. */
const HERO_SIZING = {
  larger: { label: 'Show more of the picture', icon: 'M7 9l5-5 5 5M7 15l5 5 5-5' },
  whole: { label: 'Show the whole picture', icon: 'M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5' },
  collapse: { label: 'Back to standard size', icon: 'M7 4l5 5 5-5M7 20l5-5 5 5' },
}

/** Play mode's artist header: the artist's picture (else fanart.tv's background), the
 * logo (else the name), and play and shuffle. Nothing to show: no header. */
function ArtistHero({ libraryId, artist: a }: { libraryId: number; artist: HeroArtist }) {
  const fanart = `/api/libraries/${libraryId}/library/artists/${a.item_key}/fanart`
  // (In the pictures' addresses: it changes when the owner chooses another, so that one shows.)
  const stamp = a.fanart?.version ? `?v=${a.fanart.version}` : ''
  const [background, setBackground] = useState<'fanart' | 'plex' | 'collage' | null>(() => heroPicture(a))
  // The collage's order: kept in this browser, so it's the same picture until it's shuffled.
  const seedKey = `hero-collage:${libraryId}:${a.item_key}`
  const [seed, setSeed] = useState(() => Number(localStorage.getItem(seedKey)) || 1)
  const covers = useMemo(() => (background === 'collage' ? collageOf(heroCovers(a), seed) : []), [background, a, seed])
  const [logo, setLogo] = useState(a.fanart ? a.fanart.logo : true)
  const [shown, setShown] = useState(false)
  // Its size: the usual one, half as tall again, or the whole picture (as far as the picture
  // allows), starting at the one last chosen; the button at its top right goes to the next.
  // (The size chosen with the button is remembered, on the account: artist pages start there.)
  const playerSettings = usePlayerSettings()
  const savePreferences = useSetPreferences()
  const start = playerSettings.artist_hero
  const owner = useActiveLibrary().active?.is_owner === true
  // (An element in state: it's there only once there's a picture.)
  const [box, setBox] = useState<HTMLDivElement | null>(null)
  const [natural, setNatural] = useState<{ w: number; h: number } | null>(null)
  const [room, setRoom] = useState({ width: 0, window: window.innerWidth })
  useEffect(() => {
    if (!box || typeof ResizeObserver === 'undefined') return
    const seen = new ResizeObserver(() => setRoom({ width: box.clientWidth, window: window.innerWidth }))
    seen.observe(box)
    return () => seen.disconnect()
  }, [box])
  const base = heroBase(room.window)
  const steps = natural && room.width ? heroSteps(room.width, base, natural) : [base]
  const [chosen, setChosen] = useState<number | null>(null)
  const at = Math.min(chosen ?? heroStart(steps, start), steps.length - 1)
  const next = (at + 1) % steps.length
  const sizing = steps.length > 1 ? (next === 0 ? 'collapse' : next === steps.length - 1 ? 'whole' : 'larger') : null
  // Not asked about yet (fanart.tv): ask now, for next time (and show it, if there's no other).
  useEffect(() => {
    if (a.fanart !== null && a.fanart !== undefined) return
    const probe = new Image()
    probe.onload = () => setBackground((b) => b ?? 'fanart')
    probe.src = `${fanart}/background`
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])
  const src = background === 'fanart' ? `${fanart}/background${stamp}` : background === 'plex' ? imageUrl(libraryId, a.art, 1600) : null
  if (!src && covers.length === 0) return null
  const round = 'flex items-center justify-center rounded-full shadow-lg transition-transform hover:scale-105'
  const menu = menuProps({ kind: 'artist', libraryId, key: a.item_key, title: a.title })
  return (
    <div
      ref={setBox}
      {...menu}
      className={`pop-card relative -mx-4 mb-6 h-[clamp(12rem,30vw,21rem)] overflow-hidden bg-surface-2 sm:mx-0 sm:rounded-2xl ${chosen !== null ? 'transition-[height] duration-350 ease-[cubic-bezier(0.2,0.8,0.2,1)] motion-reduce:transition-none' : ''}`}
      style={{ ...menu.style, ...(natural && room.width ? { height: steps[at] } : {}) }}
    >
      {!src && (
        <div
          data-testid="hero-collage"
          aria-hidden
          className="absolute inset-0 grid grid-cols-[repeat(auto-fill,minmax(6.5rem,1fr))] content-center overflow-hidden"
        >
          {covers.map((cover, at) => (
            <img
              key={`${at}:${cover}`}
              src={imageUrl(libraryId, cover, 256) ?? undefined}
              alt=""
              loading="lazy"
              decoding="async"
              className="aspect-square w-full bg-surface-2 object-cover"
            />
          ))}
        </div>
      )}
      {!src && (
        <Tooltip content="Shuffle the picture" className={`absolute top-3 ${owner ? 'right-14' : 'right-3'}`}>
          <button
            type="button"
            aria-label="Shuffle the picture"
            onClick={() => {
              const next = Math.floor(Math.random() * 2 ** 31) + 1
              localStorage.setItem(seedKey, String(next))
              setSeed(next)
            }}
            className="flex size-9 items-center justify-center rounded-full bg-black/35 text-white shadow-lg backdrop-blur transition-transform hover:scale-105"
          >
            <svg
              viewBox="0 0 24 24"
              className="size-4.5"
              fill="none"
              stroke="currentColor"
              strokeWidth={2}
              strokeLinecap="round"
              strokeLinejoin="round"
              aria-hidden
            >
              <rect x="3" y="3" width="18" height="18" rx="3" />
              <path d="M8 8h.01M16 8h.01M12 12h.01M8 16h.01M16 16h.01" />
            </svg>
          </button>
        </Tooltip>
      )}
      {src && (
        <img
          key={src}
          src={src}
          alt=""
          onLoad={(e) => {
            setShown(true)
            const { naturalWidth: w, naturalHeight: h } = e.currentTarget
            if (w && h) setNatural({ w, h })
          }}
          onError={() => setBackground(background === 'plex' && a.fanart?.background !== false ? 'fanart' : null)}
          className={`absolute inset-0 size-full object-cover object-[50%_30%] transition-opacity duration-700 ${shown ? 'opacity-100' : 'opacity-0'}`}
          // (The part the owner chose to show; a taller header grows from it both ways.)
          style={
            natural && room.width && a.fanart?.spot != null
              ? { objectPosition: `50% ${heroPosition((room.width * natural.h) / natural.w, steps[at], a.fanart.spot)}%` }
              : undefined
          }
        />
      )}
      <div aria-hidden className="absolute inset-0 bg-gradient-to-t from-black/75 via-black/15 to-transparent" />
      {owner && (
        <span className={`absolute top-3 ${sizing ? 'right-14' : 'right-3'}`}>
          <ArtistHeaderButton
            libraryId={libraryId}
            artist={a.item_key}
            title={a.title}
            libraryPicture={a.art ? imageUrl(libraryId, a.art, 1600) : null}
            className="flex size-9 items-center justify-center rounded-full bg-black/35 text-white shadow-lg backdrop-blur transition-transform hover:scale-105"
          />
        </span>
      )}
      {sizing && (
        <Tooltip content={HERO_SIZING[sizing].label} className="absolute right-3 top-3">
          <button
            type="button"
            aria-label={HERO_SIZING[sizing].label}
            onClick={() => {
              setChosen(next)
              const size = heroSizeOf(steps, next)
              if (size !== start) savePreferences.mutate({ player: { ...playerSettings, artist_hero: size } })
            }}
            className="flex size-9 items-center justify-center rounded-full bg-black/35 text-white shadow-lg backdrop-blur transition-transform hover:scale-105"
          >
            <svg
              viewBox="0 0 24 24"
              className="size-4.5"
              fill="none"
              stroke="currentColor"
              strokeWidth={2}
              strokeLinecap="round"
              strokeLinejoin="round"
              aria-hidden
            >
              <path d={HERO_SIZING[sizing].icon} />
            </svg>
          </button>
        </Tooltip>
      )}
      <div className="absolute inset-x-5 bottom-5 flex items-end justify-between gap-4">
        {logo ? (
          <img
            src={`${fanart}/logo${stamp}`}
            alt={a.title}
            onError={() => setLogo(false)}
            className="min-w-0 max-w-[60%] object-contain object-left drop-shadow-[0_2px_8px_rgba(0,0,0,.5)]"
            // (As big as the person set in Settings → Play → Layout.)
            style={{ maxHeight: HERO_LOGO[playerSettings.artist_logo ?? 'standard'] }}
          />
        ) : (
          <span className="min-w-0 truncate font-display text-4xl font-bold text-white drop-shadow-[0_2px_8px_rgba(0,0,0,.5)]">
            {a.title}
          </span>
        )}
        <div className="flex shrink-0 items-center gap-2">
          <Tooltip content="Shuffle">
            <button
              type="button"
              aria-label={`Shuffle ${a.title}`}
              onClick={() => void startPlaying(libraryId, { kind: 'artist', key: a.item_key, shuffle: true }, a.title)}
              className={`${round} size-11 bg-white/20 text-white backdrop-blur`}
            >
              <svg
                viewBox="0 0 24 24"
                className="size-5"
                fill="none"
                stroke="currentColor"
                strokeWidth={2}
                strokeLinecap="round"
                strokeLinejoin="round"
                aria-hidden
              >
                <path d="M16 3h5v5M4 20 21 3M21 16v5h-5M15 15l6 6M4 4l5 5" />
              </svg>
            </button>
          </Tooltip>
          <Tooltip content="Play">
            <button
              type="button"
              aria-label={`Play ${a.title}`}
              onClick={() => void startPlaying(libraryId, { kind: 'artist', key: a.item_key }, a.title)}
              className={`${round} size-14 bg-accent text-on-accent`}
            >
              <svg viewBox="0 0 12 12" className="ml-0.5 size-5" aria-hidden>
                <path d="M3 1.5v9l7.5-4.5z" fill="currentColor" />
              </svg>
            </button>
          </Tooltip>
        </div>
      </div>
    </div>
  )
}

type Step = { item_key: number; title: string }

/** Previous and next, as subtle arrows in the margins either side of the page, halfway down
 * the window: placed from where the page's content really starts and ends (measured, so
 * nothing wide can end up under them), and left out when the margins are too narrow. */
function PageSteps({
  what,
  path,
  previous,
  next,
}: {
  /** "artist" or "album": for the labels. */
  what: string
  /** Where a step goes, e.g. "/library/artists". */
  path: string
  previous: Step | null | undefined
  next: Step | null | undefined
}) {
  // (Play: the page is the whole width, with no margin outside it: it makes room for them on
  // its sides while they're there.)
  const play = usePlayMode()
  useLayoutEffect(() => {
    const main = document.querySelector('main')
    if (!play || !main) return
    main.dataset.steps = ''
    return () => {
      delete main.dataset.steps
    }
  }, [play])
  // (For the keyboard too: , and . step, whether or not the arrows fit.)
  const before = previous ? `${path}/${previous.item_key}` : null
  const after = next ? `${path}/${next.item_key}` : null
  useEffect(() => {
    setPageSteps({ previous: before, next: after })
    return () => setPageSteps(null)
  }, [before, after])
  const margins = usePageMargins()
  const fits = margins !== null && margins.left >= ARROW_ROOM && margins.right >= ARROW_ROOM
  const step = (to: Step | null | undefined, side: 'previous' | 'next') =>
    to && fits ? (
      <Link
        to={`${path}/${to.item_key}`}
        aria-label={`${side === 'previous' ? 'Previous' : 'Next'} ${what}: ${to.title}`}
        title={to.title}
        style={side === 'previous' ? { left: margins.left - ARROW_ROOM + ARROW_GAP } : { right: margins.right - ARROW_ROOM + ARROW_GAP }}
        className="fixed top-1/2 z-20 flex -translate-y-1/2 items-center justify-center rounded-full p-2 text-muted/60 transition-colors hover:bg-surface-2 hover:text-text"
      >
        <svg viewBox="0 0 24 24" className="size-8" aria-hidden>
          <path
            d={side === 'previous' ? 'M15 4l-8 8 8 8' : 'M9 4l8 8-8 8'}
            fill="none"
            stroke="currentColor"
            strokeWidth="1.5"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      </Link>
    ) : null
  return (
    <nav aria-label={`Other ${what}s`}>
      {step(previous, 'previous')}
      {step(next, 'next')}
    </nav>
  )
}

/** Previous and next artist, by name as the library lists them. */
function ArtistSteps({ libraryId, artistKey }: { libraryId: number; artistKey: number }) {
  const found = useArtistNeighbours(libraryId, artistKey)
  useArtistsAhead(libraryId, [found.data?.previous?.item_key, found.data?.next?.item_key])
  return <PageSteps what="artist" path="/library/artists" previous={found.data?.previous} next={found.data?.next} />
}

/** Previous and next of the artist's releases, in the order their page shows them: by type
 * (albums, EPs, singles…), each oldest first. */
function AlbumSteps({ libraryId, albumKey, artistKey }: { libraryId: number; albumKey: number; artistKey: number }) {
  const artist = useArtist(libraryId, artistKey)
  const order = releaseGroups(artist.data?.albums ?? []).flatMap(([, items]) => items)
  const i = order.findIndex((al) => al.item_key === albumKey)
  if (i < 0) return null
  return <PageSteps what="album" path="/library/albums" previous={order[i - 1]} next={order[i + 1]} />
}

const ARROW_GAP = 8 // px between an arrow and the content, and the window's edge
const ARROW_ROOM = 48 + ARROW_GAP * 2 // an arrow (p-2 around 32 px) with its gaps

/** How much room there is left and right of the page's content (<main>, without its
 * padding, and however wide its content really is), kept up to date as the window and the
 * page change size. Null before it's measured. */
function usePageMargins(): { left: number; right: number } | null {
  const [margins, setMargins] = useState<{ left: number; right: number } | null>(null)
  useLayoutEffect(() => {
    const main = document.querySelector('main')
    if (!main) return
    const measure = () => {
      const box = main.getBoundingClientRect()
      const style = getComputedStyle(main)
      const left = box.left + parseFloat(style.paddingLeft || '0')
      const right = box.left + Math.max(box.width, main.scrollWidth) - parseFloat(style.paddingRight || '0')
      const next = { left: Math.round(left), right: Math.round(window.innerWidth - right) }
      setMargins((m) => (m && m.left === next.left && m.right === next.right ? m : next))
    }
    measure()
    const observer = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(measure)
    observer?.observe(main)
    window.addEventListener('resize', measure)
    return () => {
      observer?.disconnect()
      window.removeEventListener('resize', measure)
    }
  }, [])
  return margins
}

function ArtistView({ libraryId, artistKey }: { libraryId: number; artistKey: number }) {
  const artist = useArtist(libraryId, artistKey)
  // What the page's parts below ask for, asked for now: alongside the artist, not after.
  useArtistNeighbours(libraryId, artistKey)
  useArtistAppearsOn(libraryId, artistKey)
  useArtistMembers(libraryId, artistKey)
  useArtistCovers(libraryId, artistKey)
  useArtistSoundsLike(libraryId, artistKey)
  // The releases' cover size, for "Appears on" too.
  const [size, setSize] = useCoverSize('artist-cover-size')
  // How the releases are shown: a grid or a crate (no Stage here).
  const [view, setView] = useStoredChoice<AlbumsShownAs>('artist-albums-view', ARTIST_VIEWS, 'grid')
  const gigs = useArtistGigs(libraryId, artistKey)
  const play = usePlayMode()
  const hidePicture = usePlayerSettings().hide_artist_picture
  const owner = useActiveLibrary().active?.is_owner === true
  if (artist.isPending) return <Spinner />
  if (artist.isError) return <Notice tone="error">{errorMessage(artist.error)}</Notice>
  const a = artist.data
  const flag = a.country && countryFlag(a.country) && (
    <Tooltip content={countryName(a.country)}>
      <span role="img" aria-label={`From ${countryName(a.country)}`} className={`shrink-0 leading-tight ${play ? 'text-2xl' : 'text-3xl'}`}>
        {countryFlag(a.country)}
      </span>
    </Tooltip>
  )
  // The years they've been active ("1968–75, 1981–"), beside the flag.
  const years = a.years_active && a.years_active.periods.length > 0 && (
    <Tooltip content={`Years active, from ${a.years_active.source}`}>
      <span className={`shrink-0 tabular-nums text-muted ${play ? '' : 'text-base'}`}>{formatYearsActive(a.years_active.periods)}</span>
    </Tooltip>
  )
  const place = (flag || years) && (
    <span className="flex shrink-0 items-center gap-2">
      {years}
      {flag}
    </span>
  )
  const releases = (
    <Releases
      libraryId={libraryId}
      remember={`artist:${libraryId}:${artistKey}`}
      artist={a.title}
      albums={a.albums}
      size={size}
      setSize={setSize}
      view={view}
      setView={setView}
    />
  )

  // The picture, the rating, the tags and the bio; what's under it in the wide column, and in
  // the narrow one beside it.
  const header = (
    <div className={`flex flex-col gap-6 sm:flex-row ${play ? '' : 'mb-8'}`}>
      {/* (Play, when asked for in Settings: no round picture under a header that has the
          artist's picture already, and their logo or name on it.) */}
      {!(play && hidePicture && heroPicture(a)) && (
        <div className="relative w-40 shrink-0 self-center sm:self-start">
          <ArtistPictureView libraryId={libraryId} artist={a} className="w-full">
            <Artwork libraryId={libraryId} path={a.thumb} title={a.title} size={400} round className="w-full" />
          </ArtistPictureView>
          {(gigs.data?.length ?? 0) > 0 && <GigMarker className="bottom-[6%] right-[6%] size-9" />}
        </div>
      )}
      <div className="min-w-0 flex-1 space-y-3">
        {/* (Play: with a picture header, the name's in it, not here too; no … beside it; the
            flag sits on the rating's row.) */}
        <div className={`flex items-start justify-between gap-3 ${play && heroPicture(a) ? 'sr-only' : ''}`}>
          <div className="flex min-w-0 items-center gap-2">
            <h1 className="min-w-0 text-3xl font-bold tracking-tight">{a.title}</h1>
            {!play && (
              <MoreButton
                target={{ kind: 'artist', libraryId, key: a.item_key, title: a.title, thumb: a.thumb }}
                className="hidden md:flex"
              />
            )}
            {/* (Explore: the picture and logo that Play's header shows are chosen from here too.
                Play: here when there's no picture header to hold the pencil.) */}
            {(!play || !heroPicture(a)) && owner && (
              <ArtistHeaderButton
                libraryId={libraryId}
                artist={a.item_key}
                title={a.title}
                libraryPicture={a.art ? imageUrl(libraryId, a.art, 1600) : null}
                className="flex size-8 items-center justify-center rounded-full text-muted hover:bg-surface-2 hover:text-text"
              />
            )}
            {!play && (
              <ArtistInfoButton
                libraryId={libraryId}
                artistKey={a.item_key}
                name={a.title}
                className="flex size-8 items-center justify-center rounded-full text-muted hover:bg-surface-2 hover:text-text"
              />
            )}
          </div>
          {!play && place}
        </div>
        {/* (Play: the years and the flag at the row's right end, as Explore has them by the name.) */}
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-muted">
          <RateStars libraryId={libraryId} itemKey={a.item_key} value={a.user_rating} label={`Rate the artist ${a.title}`} size="size-5" />
          <Tooltip content="The library’s count or the scrobbles in your history, whichever is higher">
            <span>{formatCount(a.plays)} scrobbles</span>
          </Tooltip>
          {a.popularity !== null && (
            <Tooltip content="Sum of the Last.fm listeners of the artist’s top tracks">
              <span>Popularity {formatCompact(a.popularity)}</span>
            </Tooltip>
          )}
          {play && place && <span className="ml-auto">{place}</span>}
        </div>
        <TagChips tags={a.tags} />
        <Summary text={aboutText(a)} />
        <AboutCredit item={a} />
      </div>
    </div>
  )
  const main = (
    <>
      {gigs.data && gigs.data.length > 0 && (
        <Card
          title="Upcoming gigs"
          action={
            <Link to="/gigs" className="text-sm text-accent hover:underline">
              All gigs
            </Link>
          }
        >
          <ul className="-mx-3 divide-y divide-border">
            {gigs.data.map((show) => (
              <GigRow key={show.id} show={show} libraryId={libraryId} />
            ))}
          </ul>
        </Card>
      )}
      <PastGigs libraryId={libraryId} artistKey={artistKey} name={a.title} />
      {a.top_tracks.length > 0 && (
        <Card title="Most popular tracks">
          <TrackList libraryId={libraryId} tracks={a.top_tracks} showAlbum showListens={a.your_listens.listens > 0} />
        </Card>
      )}
      {releases}
      <AppearsOn libraryId={libraryId} artistKey={artistKey} size={size} />
    </>
  )
  const side = (
    <>
      <YourListens listens={a.your_listens} showSongs name={a.title} />
      <BandMembers libraryId={libraryId} artistKey={a.item_key} />
      <ArtistCovers libraryId={libraryId} artistKey={a.item_key} />
      <SoundsLike libraryId={libraryId} artistKey={a.item_key} />
      {a.similar.length > 0 && (
        <Card
          title="Similar artists"
          action={
            <InfoNote label="About similar artists">
              Similar artists are less reliable for lesser-known artists, especially from smaller countries. They’re often matched by where
              they’re from or the language they sing in, rather than what they sound like.
            </InfoNote>
          }
        >
          <ul className="flex flex-wrap gap-2">
            {a.similar.map((s) =>
              s.item_key ? (
                <li key={s.name}>
                  <Link
                    to={`/library/artists/${s.item_key}`}
                    className={`block ${pillClass('accent', 'md')}`}
                    {...menuProps({ kind: 'artist', libraryId, key: s.item_key, title: s.name })}
                  >
                    {s.name}
                  </Link>
                </li>
              ) : (
                <li key={s.name}>
                  <Tooltip content="Not in your library">
                    <OutsideArtist libraryId={libraryId} name={s.name} className={`block ${pillClass('muted', 'md')}`} />
                  </Tooltip>
                </li>
              ),
            )}
          </ul>
        </Card>
      )}
    </>
  )

  return (
    // (Play: the page is the window's width, but never wider than the bio's three columns
    // with the widgets beside them.)
    <div className={play ? 'mx-auto max-w-[165rem]' : undefined}>
      <BackLink to="/library/artists" label="Library" />
      <ArtistSteps libraryId={libraryId} artistKey={artistKey} />
      {/* (Made afresh when the owner changes its picture or logo: it starts from what there is.) */}
      {play && <ArtistHero key={`${a.item_key}:${JSON.stringify(a.fanart ?? null)}`} libraryId={libraryId} artist={a} />}
      {play ? (
        // Play: the widgets beside the header too, so the bio isn't as wide as the window.
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
          <div className="min-w-0 space-y-6">
            {header}
            {main}
          </div>
          <div className="space-y-6">{side}</div>
        </div>
      ) : (
        <>
          {header}
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
            <div className="space-y-6">{main}</div>
            <div className="space-y-6">{side}</div>
          </div>
        </>
      )}
    </div>
  )
}

export function AlbumPage() {
  const { blocker, active } = useLibrary()
  const key = Number(useParams().key)
  const play = usePlayMode()
  if (blocker) return blocker
  return (
    <>
      <AlbumView libraryId={active!.id} albumKey={key} />
      {/* (Explore only: Play is for playing.) */}
      {active!.is_owner && !play && (
        <div className="mt-4">
          <AlbumFiles libraryId={active!.id} albumKey={key} />
        </div>
      )}
    </>
  )
}

/** Play the album (or shuffled), in the player. Desktop only, as the player is. */
function PlayAlbum({
  libraryId,
  albumKey,
  title,
  artist,
  artistKey,
  thumb,
}: {
  libraryId: number
  albumKey: number
  title: string
  artist: string | null
  artistKey: number | null
  thumb: string | null
}) {
  const owner = useActiveLibrary().active?.is_owner === true
  const play = usePlayMode()
  return (
    <div
      className="hidden items-center gap-2 md:flex"
      {...menuProps({ kind: 'album', libraryId, key: albumKey, title, artist, artistKey, thumb })}
    >
      <button
        type="button"
        onClick={() => void startPlaying(libraryId, { kind: 'album', key: albumKey }, title)}
        className="pop-btn inline-flex items-center gap-2 rounded-full bg-accent px-4 py-2 text-sm font-semibold text-on-accent hover:bg-accent-strong"
      >
        <svg viewBox="0 0 12 12" className="size-3" aria-hidden>
          <path d="M3 1.5v9l7.5-4.5z" fill="currentColor" />
        </svg>
        Play
      </button>
      <Tooltip content="Shuffle the album">
        <button
          type="button"
          aria-label={`Shuffle ${title}`}
          onClick={() => void startPlaying(libraryId, { kind: 'album', key: albumKey, shuffle: true }, title)}
          className="pop-outline flex size-9 items-center justify-center rounded-full bg-surface-2 text-text hover:bg-border"
        >
          <svg
            viewBox="0 0 24 24"
            className="size-4"
            fill="none"
            stroke="currentColor"
            strokeWidth={2}
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden
          >
            <path d="M16 3h5v5M4 20 21 3M21 16v5h-5M15 15l6 6M4 4l5 5" />
          </svg>
        </button>
      </Tooltip>
      <MoreButton target={{ kind: 'album', libraryId, key: albumKey, title, artist, artistKey, thumb }} />
      {owner && !play && (
        <EditTagsButton
          libraryId={libraryId}
          title={title}
          selection={{ album_keys: [albumKey] }}
          className="flex size-8 items-center justify-center rounded-full text-muted hover:bg-surface-2 hover:text-text"
        />
      )}
    </div>
  )
}

function AlbumView({ libraryId, albumKey }: { libraryId: number; albumKey: number }) {
  const album = useAlbum(libraryId, albumKey)
  const lyricsIcons = useLyricsIcons()
  if (album.isPending) return <Spinner />
  if (album.isError) return <Notice tone="error">{errorMessage(album.error)}</Notice>
  const al = album.data
  const discs = new Set(al.tracks.map((t) => t.disc ?? 1))

  return (
    <>
      {al.artist_item_key ? (
        <>
          <BackLink to={`/library/artists/${al.artist_item_key}`} label={al.artist_title ?? 'Artist'} />
          <AlbumSteps libraryId={libraryId} albumKey={al.item_key} artistKey={al.artist_item_key} />
        </>
      ) : (
        <BackLink to="/library/albums" label="Library" />
      )}
      <div className="mb-8 flex flex-col gap-6 sm:flex-row">
        <AlbumCoverView libraryId={libraryId} album={al} className="w-56 shrink-0 self-center sm:self-start">
          <VideoCover video={al.video}>
            <Artwork libraryId={libraryId} path={al.thumb} title={al.title} size={600} className="w-full" />
          </VideoCover>
        </AlbumCoverView>
        <div className="min-w-0 flex-1 space-y-3">
          <h1 className="text-3xl font-bold tracking-tight">{al.title}</h1>
          <p className="text-sm text-muted">{[al.artist_title, al.year, al.studio].filter(Boolean).join(' · ')}</p>
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-muted">
            <RateStars
              libraryId={libraryId}
              itemKey={al.item_key}
              value={al.user_rating}
              label={`Rate the album ${al.title}`}
              size="size-5"
            />
            {al.critic_rating !== null && <span>Critics {al.critic_rating.toFixed(1)}/10</span>}
            <SourceRatings ratings={al.ratings} />
            <Tooltip content="The library’s count or the scrobbles in your history, whichever is higher">
              <span>{formatCount(al.plays)} scrobbles</span>
            </Tooltip>
            {lyricsIcons && <AlbumLyricsIcon lyrics={al.lyrics} />}
          </div>
          <PlayAlbum
            libraryId={libraryId}
            albumKey={al.item_key}
            title={al.title}
            artist={al.artist_title}
            artistKey={al.artist_item_key}
            thumb={al.thumb}
          />
          <TagChips tags={al.tags} />
          <Summary text={aboutText(al)} />
          <AboutCredit item={al} />
        </div>
      </div>
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
        <Card>
          {[...discs]
            .sort((a, b) => a - b)
            .map((disc) => (
              <div key={disc}>
                {discs.size > 1 && <h3 className="mb-1 mt-3 text-xs font-semibold uppercase tracking-wider text-muted">Disc {disc}</h3>}
                <TrackList
                  libraryId={libraryId}
                  tracks={al.tracks.filter((t) => (t.disc ?? 1) === disc)}
                  showListens={al.your_listens.listens > 0}
                />
              </div>
            ))}
        </Card>
        <div className="space-y-6">
          <YourListens listens={al.your_listens} showSongs={false} name={al.title} />
          {al.song_sources && (
            <SongSources
              libraryId={libraryId}
              sources={al.song_sources}
              unmatched={al.sources_unmatched ?? 0}
              albumArtist={al.artist_title}
              compilation={al.release_type !== 'Live'}
            />
          )}
        </div>
      </div>
    </>
  )
}

/** Artists in the library that sound like this one (Humpback's own analysis), beside the
 * similar ones (by listeners): none without the analysis, no card. */
function SoundsLike({ libraryId, artistKey }: { libraryId: number; artistKey: number }) {
  const found = useArtistSoundsLike(libraryId, artistKey)
  if (!found.data?.length) return null
  return (
    <Card
      title="Sounds like"
      action={
        <InfoNote label="About Sounds like">
          Artists in your library that sound like this one, based on the sonic analysis. Similar artists are based on who listens to them.
        </InfoNote>
      }
    >
      <ul className="flex flex-wrap gap-2">
        {found.data.map((s) => (
          <li key={s.item_key}>
            <Link
              to={`/library/artists/${s.item_key}`}
              className={`block ${pillClass('accent', 'md')}`}
              {...(s.item_key ? menuProps({ kind: 'artist', libraryId, key: s.item_key, title: s.name }) : {})}
            >
              {s.name}
            </Link>
          </li>
        ))}
      </ul>
    </Card>
  )
}
