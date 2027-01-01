import { PageName } from '../pageName'
import { focusOpener } from '../focus'
import { ArtistNames } from '../components/ArtistNames'
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type PointerEvent as ReactPointerEvent, type ReactNode } from 'react'
import { Link, Navigate, useSearchParams } from 'react-router'
import { useMe, useSetPreferences } from '../api/hooks'
import { imageUrl, useTags } from '../api/library'
import {
  PAGE,
  useTrackPages,
  useTrackVersions,
  rangeFilter,
  valuesFilter,
  withoutColumn,
  type ColumnId,
  type FilterColumn,
  type SortKey,
  type TrackFilters,
  type TrackRow,
  type TrackSort,
  type TracksView,
} from '../api/tracks'
import { errorMessage } from '../api/client'
import { FlagIcon } from '../components/Flag'
import { SongLyricsIcon } from '../components/LyricsIcon'
import { MoreButton } from '../components/QuickMenu'
import { RateStars } from '../components/RateStars'
import { useRatingScale } from '../components/ratingScale'
import { Select } from '../components/Select'
import { Tooltip } from '../components/Tooltip'
import { CheckBox, Notice, Spinner } from '../components/ui'
import { fieldFrame } from '../components/looks'
import { useLibrary } from '../components/useLibrary'
import { PopularityBar } from '../components/PopularityBar'
import { describeCover, formatBytes, formatCount, formatDuration, formatRelative } from '../format'
import { countryName } from '../places'
import { start, usePlayingKey } from '../player/playingOn'
import { menuProps, type MenuTarget } from '../player/quickMenu'
import { PlayRound, ShuffleRound } from './PlayPages'
import { ColumnFilter } from './TrackColumnFilter'

/**
 * Play's Tracks page, like Plex's: every track in a table. The columns are each person's own
 * (which, in what order, how wide: dragged at a header's right edge), and so is the sort (a
 * header's click; a shift-click sorts further by it, up to three deep). Searched and filtered (genre, style or mood, decade, rating, played or not,
 * added lately, file type, lyrics, covers); the filters are in the address, so Back keeps them.
 * Only the rows in view are drawn, and fetched a page at a time as they come into it.
 * Each song is listed once (its oldest release); one with more versions (live, demo,
 * remastered…) opens to show them under it.
 */

/** A row's height, the header's, and the play / … columns' widths (px; the play column's
 * for up to 9,999 rows: wider by a digit's width for each digit more). */
const ROW = 44
const HEAD = 36
const LEAD = 52
const TAIL = 44
/** Rows drawn beyond those in view, above and below. */
const OVERSCAN = 12
/** How far down the list was, for the same sort and filters: back there on coming back. */
const PLACE_KEY = 'humpback-tracks-place'
const MIN_WIDTH = 48
const MAX_WIDTH = 800

type Column = {
  label: string
  /** As it starts. */
  width: number
  sort?: TrackSort
  /** Sorted the other way first (most first). */
  most?: boolean
  right?: boolean
  /** Filtered by its own menu (its header's filter button, or a right-click on it). */
  filter?: FilterColumn
  cell: (r: TrackRow, libraryId: number) => ReactNode
}

const dash = <span className="text-muted/60">–</span>
/** An artist's name, linked to the album artist's page (the one a track is listed under). */
const artistCell = (r: TrackRow, name: string | null | undefined, libraryId: number) =>
  r.artist_item_key ? (
    <Link
      to={`/library/artists/${r.artist_item_key}`}
      className="truncate hover:underline"
      onClick={(e) => e.stopPropagation()}
      {...menuProps({ kind: 'artist', libraryId, key: r.artist_item_key, title: name ?? 'Artist' })}
    >
      {name}
    </Link>
  ) : (
    <span className="truncate">{name ?? ''}</span>
  )
const COLUMNS: Record<ColumnId, Column> = {
  number: { label: 'No.', width: 56, right: true, cell: (r) => r.number ?? dash },
  title: { label: 'Title', width: 300, sort: 'title', cell: () => null }, // (drawn by the row: it's the one with the cover)
  artist: {
    label: 'Artist',
    width: 200,
    sort: 'artist',
    filter: 'artist',
    cell: (r, libraryId) => (
      <span className="truncate">
        <ArtistNames libraryId={libraryId} name={r.artist} itemKey={r.artist_item_key} parts={r.artist_parts} className="hover:underline" />
      </span>
    ),
  },
  // (Whose album it's on: not the guests, nor the other artists on a split or a compilation.)
  album_artist: {
    label: 'Album artist',
    width: 200,
    sort: 'album_artist',
    filter: 'album_artist',
    cell: (r, libraryId) => artistCell(r, r.album_artist, libraryId),
  },
  album: {
    label: 'Album',
    width: 220,
    sort: 'album',
    cell: (r, libraryId) =>
      r.album_item_key ? (
        <Link
          to={`/library/albums/${r.album_item_key}`}
          className="truncate hover:underline"
          onClick={(e) => e.stopPropagation()}
          {...menuProps({
            kind: 'album',
            libraryId,
            key: r.album_item_key,
            title: r.album_title ?? 'Album',
            artist: r.artist,
            artistKey: r.artist_item_key,
            thumb: r.album_thumb,
          })}
        >
          {r.album_title}
        </Link>
      ) : (
        <span className="truncate">{r.album_title ?? ''}</span>
      ),
  },
  year: { label: 'Year', width: 88, sort: 'year', right: true, filter: 'year', cell: (r) => r.year ?? dash },
  length: { label: 'Length', width: 92, sort: 'length', right: true, cell: (r) => formatDuration(r.duration_ms) || dash },
  plays: { label: 'Scrobbles', width: 112, sort: 'plays', most: true, right: true, cell: (r) => (r.plays ? formatCount(r.plays) : dash) },
  recent: {
    label: 'Last 30 days',
    width: 108,
    sort: 'recent',
    most: true,
    right: true,
    cell: (r) => (r.recent_plays ? formatCount(r.recent_plays) : dash),
  },
  last_played: {
    label: 'Last played',
    width: 132,
    sort: 'last_played',
    most: true,
    cell: (r) => (r.last_played ? formatRelative(r.last_played) : dash),
  },
  rating: {
    label: 'Rating',
    width: 112,
    sort: 'rating',
    most: true,
    cell: (r, libraryId) => (
      <RateStars libraryId={libraryId} itemKey={r.item_key} value={r.user_rating} label={`Rate ${r.title}`} size="size-3.5" />
    ),
  },
  added: { label: 'Added', width: 124, sort: 'added', most: true, cell: (r) => (r.added_at ? formatRelative(r.added_at) : dash) },
  popularity: {
    label: 'Popularity',
    width: 104,
    sort: 'popularity',
    most: true,
    cell: (r) => <PopularityBar value={r.popularity_score} among="track" lastfm={r.popularity} listenbrainz={r.listenbrainz_listeners} />,
  },
  genre: {
    label: 'Genre',
    width: 160,
    filter: 'genre',
    cell: (r) => (r.genres.length ? <span className="truncate">{r.genres.join(', ')}</span> : dash),
  },
  country: {
    label: 'Country',
    width: 160,
    cell: (r) =>
      r.country || r.flag ? (
        <span className="inline-flex min-w-0 items-center gap-2">
          <span aria-hidden className="inline-flex shrink-0">
            <FlagIcon code={r.country} own={r.flag} className="h-3" />
          </span>
          {r.country && <span className="truncate">{countryName(r.country)}</span>}
        </span>
      ) : (
        dash
      ),
  },
  format: { label: 'Format', width: 80, sort: 'format', filter: 'format', cell: (r) => (r.format ? r.format.toUpperCase() : dash) },
  size: { label: 'Size', width: 88, sort: 'size', most: true, right: true, cell: (r) => (r.size ? formatBytes(r.size) : dash) },
  lyrics: { label: 'Lyrics', width: 72, cell: (r) => <SongLyricsIcon kind={r.lyrics} /> },
  cover: {
    label: 'Cover',
    width: 72,
    cell: (r) =>
      r.cover_of ? (
        // (Whose song it is, as the cover note on now playing says it.)
        <Tooltip content={describeCover(r.cover_of)}>
          <span className="inline-flex text-muted" aria-label="A cover">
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
              <path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3zM19 10v2a7 7 0 0 1-14 0v-2M12 19v3" />
            </svg>
          </span>
        </Tooltip>
      ) : (
        dash
      ),
  },
  // What it sounds like, from Humpback's own analysis (as the track's page has it).
  key: { label: 'Key', width: 104, sort: 'key', filter: 'key', cell: (r) => r.key ?? dash },
  tempo: {
    label: 'Tempo',
    width: 96,
    sort: 'tempo',
    most: true,
    right: true,
    filter: 'tempo',
    cell: (r) => (r.tempo ? `${r.tempo} BPM` : dash),
  },
  sounds: {
    label: 'Sounds like',
    width: 180,
    sort: 'sounds',
    filter: 'sounds',
    cell: (r) => (r.sounds_like?.length ? <span className="truncate">{r.sounds_like.join(', ')}</span> : dash),
  },
}
/** Every column, in the order the column menu lists the hidden ones. */
const ALL = Object.keys(COLUMNS) as ColumnId[]
const DEFAULT_VIEW: TracksView = {
  columns: (['title', 'artist', 'album', 'year', 'length', 'plays', 'rating'] as ColumnId[]).map((id) => ({
    id,
    width: COLUMNS[id].width,
  })),
  sort: 'artist',
  desc: false,
  then: [],
}

/** Widths these columns started with before, too narrow for their names: a saved view that has
 * one still has it because nobody changed it, so it gets today's. */
const TOO_NARROW: Partial<Record<ColumnId, number>> = { year: 72, length: 76, plays: 88 }

/** A saved view, without what's no longer a column (and the title always there). */
function cleaned(view: TracksView | null | undefined): TracksView {
  if (!view) return DEFAULT_VIEW
  const columns = view.columns
    .filter((c, i, all) => c.id in COLUMNS && all.findIndex((x) => x.id === c.id) === i)
    .map((c) => (c.width === TOO_NARROW[c.id] ? { ...c, width: COLUMNS[c.id].width } : c))
  if (!columns.some((c) => c.id === 'title')) columns.unshift({ id: 'title', width: COLUMNS.title.width })
  const sortable = (key: string) => Object.values(COLUMNS).some((c) => c.sort === key)
  const sort = sortable(view.sort) ? view.sort : 'artist'
  // (Each further sort a column's, once, not the first's.)
  const then = (view.then ?? [])
    .filter((k, i, all) => sortable(k.sort) && k.sort !== sort && all.findIndex((x) => x.sort === k.sort) === i)
    .slice(0, 2)
  return { columns, sort, desc: view.desc, then }
}

/** The column the address asks the list to be sorted by (`?sort=recent`: On repeat's title
 * links here), if it is one. */
function askedColumn(params: URLSearchParams): ColumnId | null {
  const asked = params.get('sort')
  return (asked && ALL.find((id) => COLUMNS[id].sort === asked)) || null
}

/** The view as it's shown: the person's own, or sorted as the address asks, with that column
 * in it (after the last one). Nothing's saved by being shown. */
function viewShown(view: TracksView, asked: ColumnId | null): TracksView {
  if (!asked) return view
  const col = COLUMNS[asked]
  const columns = view.columns.some((c) => c.id === asked) ? view.columns : [...view.columns, { id: asked, width: col.width }]
  return { columns, sort: col.sort!, desc: Boolean(col.most), then: [] }
}

/** Where the list was last scrolled to, if it was with these sort and filters. */
function readPlace(key: string): number | null {
  try {
    const kept = JSON.parse(sessionStorage.getItem(PLACE_KEY) ?? 'null') as { key: string; top: number } | null
    return kept?.key === key ? kept.top : null
  } catch {
    return null
  }
}

function savePlace(key: string, top: number) {
  try {
    sessionStorage.setItem(PLACE_KEY, JSON.stringify({ key, top }))
  } catch {
    // (not kept)
  }
}

export function TracksPage() {
  const { active, blocker } = useLibrary()
  const [params] = useSearchParams()
  // Opened without filters: those last used (kept in this browser), if any.
  const saved = params.toString() === '' ? readFilters() : null
  if (saved) return <Navigate to={{ search: `?${saved}` }} replace />
  if (blocker) return blocker
  return <Tracks libraryId={active!.id} />
}

// --- the filters, in the address ------------------------------------------------------------

const DECADES = Array.from({ length: 8 }, (_, i) => 2020 - i * 10)
const NUMBER = (v: string | null) => (v && /^\d+$/.test(v) ? Number(v) : undefined)

const FILTERS_KEY = 'humpback-tracks-filters'

/** The filters last used (as the address has them), in this browser. */
function readFilters(): string | null {
  try {
    return localStorage.getItem(FILTERS_KEY) || null
  } catch {
    return null
  }
}

function saveFilters(query: string) {
  try {
    if (query) localStorage.setItem(FILTERS_KEY, query)
    else localStorage.removeItem(FILTERS_KEY)
  } catch {
    // (private browsing: not kept)
  }
}

function filtersOf(params: URLSearchParams): TrackFilters & { decade?: number } {
  const decade = NUMBER(params.get('decade'))
  const yes = (v: string | null) => (v === 'yes' || v === 'no' ? v : undefined)
  return {
    q: params.get('q') || undefined,
    tag: params
      .getAll('tag')
      .map(Number)
      .filter((n) => n > 0),
    decade,
    // ("Older": 1949 and before.)
    year_from: decade === undefined ? undefined : decade === 1940 ? 0 : decade,
    year_to: decade === undefined ? undefined : decade + 9,
    rating: NUMBER(params.get('rating')),
    played: yes(params.get('played')),
    added_days: NUMBER(params.get('added')),
    format: params.get('format') || undefined,
    lyrics: (['yes', 'synced', 'word', 'no'] as const).find((k) => k === params.get('lyrics')),
    covers: (['only', 'none', 'originals'] as const).find((k) => k === params.get('covers')),
    cf: params.getAll('cf'),
  }
}

function Tracks({ libraryId }: { libraryId: number }) {
  const me = useMe()
  const savePrefs = useSetPreferences()
  const [draft, setDraft] = useState<TracksView | null>(null)
  const [params, setAddress] = useSearchParams()
  const asked = askedColumn(params)
  const view = viewShown(cleaned(draft ?? me.data?.preferences?.tracks_view), asked)
  const put = (next: TracksView, save = true) => {
    setDraft(next)
    if (save) savePrefs.mutate({ tracks_view: next })
    // (Sorted another way by hand: the address no longer asks for its own.)
    if (asked && (next.sort !== view.sort || next.desc !== view.desc || next.then?.length))
      setAddress(
        (p) => {
          const out = new URLSearchParams(p)
          out.delete('sort')
          return out
        },
        { replace: true },
      )
  }

  // The address as it is now. (React Router hands a change the address of the render that made
  // it: the search, applied a moment after typing, would put back filters chosen meanwhile.)
  const paramsNow = useRef(params)
  useLayoutEffect(() => {
    paramsNow.current = params
  }, [params])
  // (Each change kept in the browser as it's made: opened again without any, it's as it was.
  // Not a sort the address asked for: that's for this visit.)
  const setParams: typeof setAddress = (next, options) => {
    const out = new URLSearchParams(
      (typeof next === 'function' ? next(new URLSearchParams(paramsNow.current)) : next) as ConstructorParameters<
        typeof URLSearchParams
      >[0],
    )
    paramsNow.current = out
    const kept = new URLSearchParams(out)
    kept.delete('sort')
    saveFilters(kept.toString())
    setAddress(out, options)
  }
  const { decade, ...filters } = filtersOf(params)
  const setParam = (key: string, value: string | number | undefined) =>
    setParams(
      (p) => {
        const next = new URLSearchParams(p)
        if (value === undefined || value === '') next.delete(key)
        else next.set(key, String(value))
        return next
      },
      { replace: true },
    )
  // A column's own filter: what the address has for it, swapped for `entries`.
  const setCf = (column: FilterColumn, entries: string[]) =>
    setParams(
      (p) => {
        const next = new URLSearchParams(p)
        const kept = withoutColumn(next.getAll('cf'), column)
        next.delete('cf')
        for (const e of [...kept, ...entries]) next.append('cf', e)
        return next
      },
      { replace: true },
    )
  // The column whose own menu is open (sort and filter), and where its header is.
  const [menuOf, setMenuOf] = useState<{ id: ColumnId; at: DOMRect } | null>(null)
  const closeMenu = useCallback(() => setMenuOf(null), [])
  const [typed, setTyped] = useState(filters.q ?? '')
  useEffect(() => {
    const t = window.setTimeout(() => setParam('q', typed.trim() || undefined), 250)
    return () => window.clearTimeout(t)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [typed])

  // The table fills the window below where it starts (above the now-playing bar); it scrolls
  // inside, so its header stays, and wide columns scroll it sideways.
  const scroller = useRef<HTMLDivElement>(null)
  const above = useRef<HTMLDivElement>(null)
  const [top, setTop] = useState(0)
  // (Measured again as what's above it changes: the filters wrap, chosen tags come and go.)
  useLayoutEffect(() => {
    const measure = () => scroller.current && setTop(Math.round(scroller.current.getBoundingClientRect().top + window.scrollY))
    measure()
    window.addEventListener('resize', measure)
    const watch = typeof ResizeObserver === 'function' ? new ResizeObserver(measure) : null
    if (above.current) watch?.observe(above.current)
    return () => {
      window.removeEventListener('resize', measure)
      watch?.disconnect()
    }
  }, [])
  // The rows in view (and a few more); back at the top for another sort or filter, and where
  // it was on coming back to the page (from a track's album, say) with the same ones.
  const filterKey = JSON.stringify([filters, view.sort, view.desc, view.then])
  const [scrolled, setScrolled] = useState(() => {
    const top = readPlace(filterKey)
    const at = top === null ? 0 : Math.floor(Math.max(0, top - HEAD) / ROW)
    return { key: filterKey, start: Math.max(0, at - OVERSCAN), end: at + 40 }
  })
  const range = scrolled.key === filterKey ? scrolled : { start: 0, end: 40 }
  const onScroll = () => {
    const el = scroller.current
    if (!el) return
    const first = Math.floor(Math.max(0, el.scrollTop - HEAD) / ROW)
    const shown = Math.ceil(el.clientHeight / ROW)
    setScrolled({ key: filterKey, start: Math.max(0, first - OVERSCAN), end: first + shown + OVERSCAN })
    savePlace(filterKey, el.scrollTop)
  }
  const placed = useRef<string | null>(null)
  useEffect(() => {
    // (Not before it's been put where it was, below; nor for the sort and filters it was put there for.)
    if (placed.current === null || placed.current === filterKey) return
    placed.current = filterKey
    if (scroller.current) scroller.current.scrollTop = 0
  }, [filterKey])

  // The songs opened to show their versions (by the listed track's key, with where it is in the
  // list); closed again for another sort or filter.
  const [openState, setOpenState] = useState<{ key: string; songs: Map<number, number> }>({ key: filterKey, songs: new Map() })
  const opened = openState.key === filterKey ? openState.songs : new Map<number, number>()
  const toggleSong = (itemKey: number, i: number) => {
    const next = new Map(opened)
    if (next.has(itemKey)) next.delete(itemKey)
    else next.set(itemKey, i)
    setOpenState({ key: filterKey, songs: next })
  }
  const { rows: versions, loading: versionsLoading } = useTrackVersions(libraryId, [...opened.keys()], filters)
  const extra = [...opened.keys()].reduce((n, key) => n + (versions.get(key)?.length ?? 0), 0)
  // The pages in view: those of the rows from `extra` before the first drawn (versions shift
  // what's drawn down by at most that many) to the last.
  const wantedPages: number[] = []
  for (let p = Math.floor(Math.max(0, range.start - extra) / PAGE); p <= Math.floor(range.end / PAGE); p++) wantedPages.push(p)
  const { pages, first, isPending, reloading, error } = useTrackPages(
    libraryId,
    filters,
    view.sort as TrackSort,
    view.desc,
    view.then ?? [],
    wantedPages,
  )
  // Where the opened songs' versions go: under each where it is in the list now (it can move
  // as the list reloads: plays and ratings change), else where it was opened.
  const placeOf = (key: number, was: number): number => {
    for (const [p, page] of pages) {
      const at = page.items.findIndex((t) => t.item_key === key)
      if (at >= 0) return p * PAGE + at
    }
    return was
  }
  const inserts = [...opened].map(([key, i]) => ({ key, i: placeOf(key, i), rows: versions.get(key) ?? [] })).sort((a, b) => a.i - b.i)
  /** What's drawn at row `v`: a listed track (its place in the list), or one of its versions. */
  const slotAt = (v: number): { i: number; version?: TrackRow } => {
    let before = 0
    for (const o of inserts) {
      if (v <= o.i + before) return { i: v - before }
      if (v <= o.i + before + o.rows.length) return { i: o.i, version: o.rows[v - o.i - before - 1] }
      before += o.rows.length
    }
    return { i: v - before }
  }

  const total = first?.total ?? 0
  const drawn = total + extra
  // Back where it was, once the list is there to scroll (the first time it's drawn).
  useLayoutEffect(() => {
    if (placed.current !== null || !first) return
    placed.current = filterKey
    const top = readPlace(filterKey)
    if (top && scroller.current) scroller.current.scrollTop = top
  }, [first, filterKey])
  const lead = LEAD + Math.max(0, String(total).length - 4) * 8
  const rowAt = (i: number): TrackRow | undefined => pages.get(Math.floor(i / PAGE))?.items[i % PAGE]
  // The whole list plays (as it's filtered and sorted), not only the rows loaded: the server
  // makes the queue from it, from the one chosen (shuffled: any of them).
  const listed = {
    ...filters,
    versions: 'one' as const,
    sort: view.sort as TrackSort,
    desc: view.desc,
    then: (view.then ?? []).map((k) => (k.desc ? `${k.sort}:desc` : k.sort)),
  }
  const playList = (from?: number, shuffle = false) =>
    void start(libraryId, { kind: 'tracks', tracks: listed, start_item_key: from, shuffle }, 'Tracks')
  const play = (i: number) => {
    const r = rowAt(i)
    if (r) playList(r.item_key)
  }

  const template = [
    `${lead}px`,
    // (Each column at its own width, the room left over after the last: dragging a column's
    // right edge moves that edge, and the columns after it, whether they fit or not.)
    ...view.columns.map((c) => `${c.width}px`),
    'minmax(0, 1fr)',
    `${TAIL}px`,
  ].join(' ')
  const least = lead + TAIL + view.columns.reduce((n, c) => n + c.width, 0)
  const shown: number[] = []
  for (let v = range.start; v < Math.min(drawn, range.end); v++) shown.push(v)
  const filtered = Object.values(filters).some((v) => (Array.isArray(v) ? v.length : v !== undefined))

  return (
    <div>
      <div ref={above}>
        <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
          <h1 className="font-display text-3xl font-bold tracking-tight">Tracks</h1>
          <PageName name="Tracks" />
          <div className="flex items-center gap-2">
            {total > 0 && (
              <>
                <ShuffleRound label={filtered ? 'Shuffle these tracks' : 'Shuffle all tracks'} onClick={() => playList(undefined, true)} />
                <PlayRound label={filtered ? 'Play these tracks' : 'Play all tracks'} onClick={() => playList()} />
              </>
            )}
            {first && <TrackCount total={total} every={first.every ?? total} filtered={filtered} />}
            <ColumnMenu view={view} put={put} />
          </div>
        </div>
        <Filters
          libraryId={libraryId}
          typed={typed}
          onType={setTyped}
          filters={filters}
          decade={decade}
          formats={first?.formats ?? []}
          setParam={setParam}
          setCf={setCf}
          tags={params.getAll('tag').map(Number)}
          setTags={(tags) =>
            setParams(
              (p) => {
                const next = new URLSearchParams(p)
                next.delete('tag')
                for (const t of tags) next.append('tag', String(t))
                return next
              },
              { replace: true },
            )
          }
          onClear={
            filtered
              ? () => {
                  setTyped('')
                  setParams(new URLSearchParams(), { replace: true })
                }
              : null
          }
        />
      </div>
      {error ? (
        <Notice tone="error">{errorMessage(error)}</Notice>
      ) : (
        <div
          ref={scroller}
          onScroll={onScroll}
          role="table"
          aria-label="Tracks"
          aria-rowcount={drawn + 1}
          // (isolate: its header stays below what opens over the page, as the theme menu)
          className="pop-sheet relative isolate overflow-auto rounded-xl border border-border bg-surface/40"
          style={{ height: `max(360px, calc(100dvh - ${top}px - var(--np-bottom, 0px) - 16px))` }}
        >
          {/* A new sort or filter on its way: the list as it was, dimmed, a spinner over it. */}
          {reloading && (
            <div className="pointer-events-none sticky left-0 top-0 z-20 h-0 w-full">
              <div className="flex h-[min(60vh,32rem)] items-center justify-center">
                <Spinner large />
              </div>
            </div>
          )}
          <div style={{ minWidth: least }} className={reloading ? 'opacity-50 transition-opacity' : 'transition-opacity'}>
            <Header view={view} template={template} put={put} cf={filters.cf ?? []} onMenu={(id, at) => setMenuOf({ id, at })} />
            <div role="rowgroup" className="relative" style={{ height: drawn * ROW }}>
              {shown.map((v) => {
                const { i, version } = slotAt(v)
                if (version)
                  return (
                    <Row
                      key={`v-${version.item_key}`}
                      libraryId={libraryId}
                      row={version}
                      index={v}
                      view={view}
                      template={template}
                      version
                      onPlay={() =>
                        void start(libraryId, { kind: 'songs', item_keys: [version.item_key], start_item_key: version.item_key }, 'Tracks')
                      }
                    />
                  )
                const r = rowAt(i)
                return r ? (
                  <Row
                    key={r.item_key}
                    libraryId={libraryId}
                    row={r}
                    index={v}
                    number={i + 1}
                    view={view}
                    template={template}
                    open={opened.has(r.item_key)}
                    loading={versionsLoading.has(r.item_key)}
                    onToggle={r.versions > 1 ? () => toggleSong(r.item_key, i) : undefined}
                    onPlay={() => play(i)}
                  />
                ) : (
                  <div
                    key={`empty-${v}`}
                    aria-hidden
                    className="absolute inset-x-0 flex items-center gap-3 px-4"
                    style={{ top: v * ROW, height: ROW }}
                  >
                    <span className="h-3 w-1/3 rounded bg-surface-2" />
                    <span className="h-3 w-1/5 rounded bg-surface-2" />
                  </div>
                )
              })}
            </div>
            {!isPending && total === 0 && (
              <p className="px-4 py-6 text-sm text-muted">{filtered ? 'No tracks match.' : 'No tracks yet.'}</p>
            )}
          </div>
        </div>
      )}
      {menuOf && (
        <ColumnFilter
          libraryId={libraryId}
          label={COLUMNS[menuOf.id].label}
          column={COLUMNS[menuOf.id].filter ?? null}
          filters={filters}
          at={menuOf.at}
          sortable={Boolean(COLUMNS[menuOf.id].sort)}
          onSort={(desc) => put({ ...view, sort: COLUMNS[menuOf.id].sort!, desc, then: [] })}
          onApply={(entries) => setCf(COLUMNS[menuOf.id].filter!, entries)}
          onClose={closeMenu}
        />
      )}
    </div>
  )
}

// --- the header: sort, widths, and the columns ------------------------------------------------

/** The columns with `id` taken out and put in before the one now at `to` (the end: after all). */
function moved(view: TracksView, id: ColumnId, to: number): TracksView {
  const from = view.columns.findIndex((c) => c.id === id)
  const columns = view.columns.filter((c) => c.id !== id)
  columns.splice(to > from ? to - 1 : to, 0, view.columns[from])
  return { ...view, columns }
}

/** Dragging something along a list to move it: where it would go (an index, before which it
 * goes), from where the pointer is over the list's items (along x or y). */
function useDragOrder(axis: 'x' | 'y', onDrop: (id: ColumnId, to: number) => void) {
  // (`line`: where the marker goes, along the list, from its start: worked out as it moves.)
  const [drag, setDrag] = useState<{ id: ColumnId; to: number; line: number } | null>(null)
  const moving = useRef(false)
  const start = (e: ReactPointerEvent<HTMLElement>, id: ColumnId, items: () => HTMLElement[], box?: () => HTMLElement | null) => {
    if (e.button !== 0) return
    const x0 = e.clientX
    const y0 = e.clientY
    let to = -1
    moving.current = false
    const where = (ev: PointerEvent) => {
      const boxes = items().map((el) => el.getBoundingClientRect())
      const at = boxes.findIndex((b) => (axis === 'x' ? ev.clientX < b.left + b.width / 2 : ev.clientY < b.top + b.height / 2))
      return at === -1 ? boxes.length : at
    }
    const move = (ev: PointerEvent) => {
      if (!moving.current && Math.hypot(ev.clientX - x0, ev.clientY - y0) < 6) return
      moving.current = true
      document.body.classList.add('sizing')
      to = where(ev)
      const boxes = items().map((el) => el.getBoundingClientRect())
      const from = box?.()?.getBoundingClientRect()
      const edge =
        to < boxes.length
          ? axis === 'x'
            ? boxes[to].left
            : boxes[to].top
          : axis === 'x'
            ? boxes[boxes.length - 1].right
            : boxes[boxes.length - 1].bottom
      setDrag({ id, to, line: edge - (from ? (axis === 'x' ? from.left : from.top) : 0) })
    }
    const up = () => {
      window.removeEventListener('pointermove', move)
      window.removeEventListener('pointerup', up)
      window.removeEventListener('pointercancel', up)
      document.body.classList.remove('sizing')
      setDrag(null)
      if (moving.current && to >= 0) onDrop(id, to)
      // (Moved, not clicked: the click that follows the pointer going up does nothing.)
      window.setTimeout(() => (moving.current = false), 0)
    }
    window.addEventListener('pointermove', move)
    window.addEventListener('pointerup', up)
    window.addEventListener('pointercancel', up)
  }
  return { drag, start, wasDragged: () => moving.current }
}

function Header({
  view,
  template,
  put,
  cf,
  onMenu,
}: {
  view: TracksView
  template: string
  put: (next: TracksView, save?: boolean) => void
  /** The columns' own filters. */
  cf: string[]
  /** Opens a column's own menu (sort and filter), under its header. */
  onMenu: (id: ColumnId, at: DOMRect) => void
}) {
  const row = useRef<HTMLDivElement>(null)
  // A header dragged sideways moves its column (dropped between two others); a click sorts by
  // it (alone: the other way round if it already was); a shift-click sorts further by it,
  // after those there are (up to three in all; the last one makes way), or turns it round.
  const order = useDragOrder('x', (id, to) => put(moved(view, id, to)))
  const cells = () => [...(row.current?.querySelectorAll<HTMLElement>('[data-col]') ?? [])]
  const then = view.then ?? []
  const sortBy = (c: Column, further: boolean) => {
    if (!c.sort || order.wasDragged()) return
    if (!further || c.sort === view.sort) {
      const desc = view.sort === c.sort ? !view.desc : Boolean(c.most)
      put({ ...view, sort: c.sort, desc, then: further ? then : [] })
      return
    }
    const next: SortKey[] = then.some((k) => k.sort === c.sort)
      ? then.map((k) => (k.sort === c.sort ? { ...k, desc: !k.desc } : k))
      : [...then.slice(0, 1), { sort: c.sort, desc: Boolean(c.most) }]
    put({ ...view, then: next })
  }
  /** Where a column is among the sorts (0: the first; -1: not), and which way. */
  const sortOf = (key: string | undefined): { at: number; desc: boolean } =>
    key === view.sort
      ? { at: 0, desc: view.desc }
      : (() => {
          const at = then.findIndex((k) => k.sort === key)
          return { at: at < 0 ? -1 : at + 1, desc: at < 0 ? false : then[at].desc }
        })()
  const dropAt = order.drag?.line ?? null
  const widen = (id: ColumnId, width: number | null, save: boolean) =>
    put(
      {
        ...view,
        columns: view.columns.map((c) =>
          c.id === id ? { ...c, width: Math.round(Math.max(MIN_WIDTH, Math.min(MAX_WIDTH, width ?? COLUMNS[id].width))) } : c,
        ),
      },
      save,
    )
  return (
    // (Opaque, in the table's own tint over the page's colour: nothing shows through as it
    // scrolls under; a pixel up under the outline, so no gap shows there either.)
    <div
      ref={row}
      role="row"
      className="sticky -top-px z-10 grid border-b border-border bg-bg pt-px text-xs font-semibold text-muted [background-image:linear-gradient(color-mix(in_srgb,var(--color-surface)_40%,transparent),color-mix(in_srgb,var(--color-surface)_40%,transparent))]"
      style={{ gridTemplateColumns: template, height: HEAD + 1 }}
    >
      <span role="columnheader" className="flex items-center justify-end pr-3">
        #
      </span>
      {view.columns.map((c) => {
        const col = COLUMNS[c.id]
        const { at, desc } = sortOf(col.sort)
        const sorted = at === 0
        return (
          <div
            key={c.id}
            data-col={c.id}
            role="columnheader"
            aria-sort={sorted ? (view.desc ? 'descending' : 'ascending') : undefined}
            title={`${col.label}: ${col.sort ? 'click to sort, shift-click to sort further by it, ' : ''}drag to move`}
            onPointerDown={(e) => order.start(e, c.id, cells, () => row.current)}
            onContextMenu={(e) => {
              if (!col.sort && !col.filter) return
              e.preventDefault()
              onMenu(c.id, e.currentTarget.getBoundingClientRect())
            }}
            className={`group/h relative flex min-w-0 cursor-grab items-center touch-none ${order.drag?.id === c.id ? 'opacity-40' : ''}`}
          >
            {col.sort ? (
              <button
                type="button"
                onClick={(e) => sortBy(col, e.shiftKey)}
                aria-label={at > 0 ? `${col.label}, sorted ${ordinal(at + 1)}, ${desc ? 'descending' : 'ascending'}` : undefined}
                className={`flex h-full min-w-0 flex-1 items-center gap-1 px-3 hover:text-text ${col.right ? 'justify-end' : ''} ${at >= 0 ? 'text-text' : ''}`}
              >
                <span className="truncate">{col.label}</span>
                {at >= 0 && (
                  <span className="relative inline-flex shrink-0">
                    <svg
                      viewBox="0 0 24 24"
                      className={`size-3 ${desc ? '' : 'rotate-180'} ${at > 0 ? 'opacity-70' : ''}`}
                      fill="none"
                      stroke="currentColor"
                      strokeWidth={2.5}
                      strokeLinecap="round"
                      strokeLinejoin="round"
                      aria-hidden
                    >
                      <path d="m6 9 6 6 6-6" />
                    </svg>
                    {/* (Sorted further too: which sort each is, at the arrow's corner.) */}
                    {then.length > 0 && (
                      <span className="absolute -right-1.5 -top-1.5 text-[9px] leading-none tabular-nums text-muted">{at + 1}</span>
                    )}
                  </span>
                )}
              </button>
            ) : (
              <span className={`flex-1 truncate px-3 ${col.right ? 'text-right' : ''}`}>{col.label}</span>
            )}
            {col.filter && (
              <FilterButton label={col.label} on={withoutColumn(cf, col.filter).length !== cf.length} onOpen={(at) => onMenu(c.id, at)} />
            )}
            <Edge label={`${col.label}’s width`} width={c.width} onWidth={(w, save) => widen(c.id, w, save)} />
          </div>
        )
      })}
      <span aria-hidden />
      <span role="columnheader" aria-label="More" />
      {dropAt !== null && (
        <span
          aria-hidden
          className="pointer-events-none absolute inset-y-1 w-0.5 -translate-x-1/2 rounded bg-accent"
          style={{ left: dropAt }}
        />
      )}
    </div>
  )
}

/** A column's filter button: on the header, as it's hovered (and always, in the accent colour,
 * while the column's filtered). */
function FilterButton({ label, on, onOpen }: { label: string; on: boolean; onOpen: (at: DOMRect) => void }) {
  return (
    <Tooltip content={on ? `${label}: filtered` : `Filter by ${label.toLowerCase()}`}>
      <button
        type="button"
        aria-label={on ? `${label}: filtered. Change the filter` : `Filter by ${label.toLowerCase()}`}
        onPointerDown={(e) => e.stopPropagation()} // (not moving the column)
        onClick={(e) => onOpen((e.currentTarget.closest('[data-col]') ?? e.currentTarget).getBoundingClientRect())}
        className={`mr-1.5 flex size-6 shrink-0 items-center justify-center rounded hover:bg-surface-2 focus-visible:opacity-100 ${on ? 'text-accent' : 'text-muted opacity-0 hover:text-text group-hover/h:opacity-100'}`}
      >
        <svg
          viewBox="0 0 24 24"
          className="size-3.5"
          fill={on ? 'currentColor' : 'none'}
          stroke="currentColor"
          strokeWidth={2}
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden
        >
          <path d="M4 5h16l-6 7.5V19l-4-2v-4.5z" />
        </svg>
      </button>
    </Tooltip>
  )
}

/** A column's right edge: dragged, its width; the arrow keys too; a double-click, as it was. */
function Edge({ label, width, onWidth }: { label: string; width: number; onWidth: (width: number | null, save: boolean) => void }) {
  const [dragging, setDragging] = useState(false)
  const down = (e: ReactPointerEvent<HTMLDivElement>) => {
    if (e.button !== 0) return
    e.preventDefault()
    e.stopPropagation() // (sizing the column, not moving it)
    const el = e.currentTarget
    const x0 = e.clientX
    let w = width
    try {
      el.setPointerCapture(e.pointerId)
    } catch {
      // (a pointer that's gone already)
    }
    setDragging(true)
    document.body.classList.add('sizing')
    const move = (ev: PointerEvent) => {
      w = width + ev.clientX - x0
      onWidth(w, false)
    }
    const up = () => {
      setDragging(false)
      document.body.classList.remove('sizing')
      onWidth(w, true)
      el.removeEventListener('pointermove', move)
      el.removeEventListener('pointerup', up)
      el.removeEventListener('pointercancel', up)
    }
    el.addEventListener('pointermove', move)
    el.addEventListener('pointerup', up)
    el.addEventListener('pointercancel', up)
  }
  return (
    <div
      role="separator"
      aria-orientation="vertical"
      aria-label={label}
      aria-valuenow={width}
      aria-valuemin={MIN_WIDTH}
      aria-valuemax={MAX_WIDTH}
      tabIndex={0}
      onPointerDown={down}
      onDoubleClick={() => onWidth(null, true)}
      onKeyDown={(e) => {
        if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return
        e.preventDefault()
        onWidth(width + (e.key === 'ArrowRight' ? 16 : -16), true)
      }}
      className="absolute inset-y-1 -right-1 z-10 w-2 cursor-col-resize touch-none focus-visible:outline-none"
    >
      <span
        className={`absolute inset-y-0 left-1/2 w-px -translate-x-1/2 transition-colors ${dragging ? 'bg-accent' : 'bg-border group-hover/h:bg-muted/50 hover:!bg-accent'}`}
      />
    </div>
  )
}

/** Which columns, in what order (and back as they came). */
function ColumnMenu({ view, put }: { view: TracksView; put: (next: TracksView) => void }) {
  const [open, setOpen] = useState(false)
  const root = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!open) return
    const away = (e: PointerEvent) => !root.current?.contains(e.target as Node) && setOpen(false)
    const esc = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return
      focusOpener(root.current)
      setOpen(false)
    }
    document.addEventListener('pointerdown', away)
    document.addEventListener('keydown', esc)
    return () => {
      document.removeEventListener('pointerdown', away)
      document.removeEventListener('keydown', esc)
    }
  }, [open])
  const ids = view.columns.map((c) => c.id)
  const listed = [...ids, ...ALL.filter((id) => !ids.includes(id))]
  const toggle = (id: ColumnId) =>
    put({
      ...view,
      columns: ids.includes(id) ? view.columns.filter((c) => c.id !== id) : [...view.columns, { id, width: COLUMNS[id].width }],
    })
  const move = (id: ColumnId, by: -1 | 1) => {
    const at = ids.indexOf(id)
    if (at + by < 0 || at + by >= ids.length) return
    put(moved(view, id, by > 0 ? at + 2 : at - 1))
  }
  const list = useRef<HTMLUListElement>(null)
  const order = useDragOrder('y', (id, to) => put(moved(view, id, to)))
  const rows = () => [...(list.current?.querySelectorAll<HTMLElement>('[data-shown]') ?? [])]
  return (
    <div ref={root} className="relative">
      <Tooltip content="Columns">
        <button
          type="button"
          aria-label="Columns"
          aria-expanded={open}
          onClick={() => setOpen(!open)}
          className={`flex size-9 items-center justify-center rounded-full text-muted hover:bg-surface-2 hover:text-text ${open ? 'bg-surface-2 text-text' : ''}`}
        >
          <svg
            viewBox="0 0 24 24"
            className="size-[18px]"
            fill="none"
            stroke="currentColor"
            strokeWidth={2}
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden
          >
            <path d="M4 5h16v14H4zM9.5 5v14M14.5 5v14" />
          </svg>
        </button>
      </Tooltip>
      {open && (
        <div
          role="group"
          aria-label="Columns"
          className="absolute right-0 top-full z-30 mt-1 w-64 rounded-xl border border-border bg-surface p-2 text-sm font-normal text-text shadow-2xl"
        >
          <ul ref={list} className="relative max-h-[60vh] overflow-y-auto">
            {listed.map((id, i) => {
              const on = ids.includes(id)
              const name = COLUMNS[id].label === 'No.' ? 'Track number' : COLUMNS[id].label
              return (
                <li
                  key={id}
                  data-shown={on ? id : undefined}
                  className={`relative flex items-center gap-1.5 rounded-md px-1.5 py-1 hover:bg-surface-2 ${order.drag?.id === id ? 'opacity-40' : ''}`}
                >
                  {order.drag && on && order.drag.to === i && (
                    <span aria-hidden className="pointer-events-none absolute inset-x-1 -top-px h-0.5 rounded bg-accent" />
                  )}
                  {order.drag && on && order.drag.to === ids.length && i === ids.length - 1 && (
                    <span aria-hidden className="pointer-events-none absolute inset-x-1 -bottom-px h-0.5 rounded bg-accent" />
                  )}
                  <button
                    type="button"
                    role="checkbox"
                    aria-checked={on}
                    disabled={id === 'title'}
                    onClick={() => toggle(id)}
                    className="flex min-w-0 flex-1 items-center gap-2 text-left disabled:cursor-default"
                  >
                    <CheckBox on={on} dim={id === 'title'} />
                    <span className="truncate text-[13px]">{name}</span>
                  </button>
                  {on && (
                    <button
                      type="button"
                      aria-label={`Move ${name} (drag, or the arrow keys)`}
                      title="Drag to move"
                      onPointerDown={(e) => order.start(e, id, rows)}
                      onKeyDown={(e) => {
                        if (e.key !== 'ArrowUp' && e.key !== 'ArrowDown') return
                        e.preventDefault()
                        move(id, e.key === 'ArrowUp' ? -1 : 1)
                      }}
                      className="flex size-6 shrink-0 cursor-grab touch-none items-center justify-center rounded text-muted hover:text-text"
                    >
                      <svg viewBox="0 0 24 24" className="size-3.5" fill="currentColor" aria-hidden>
                        <circle cx="9" cy="6" r="1.6" />
                        <circle cx="15" cy="6" r="1.6" />
                        <circle cx="9" cy="12" r="1.6" />
                        <circle cx="15" cy="12" r="1.6" />
                        <circle cx="9" cy="18" r="1.6" />
                        <circle cx="15" cy="18" r="1.6" />
                      </svg>
                    </button>
                  )}
                </li>
              )
            })}
          </ul>
          <div className="mt-1 border-t border-border px-1.5 pt-2">
            <button
              type="button"
              onClick={() => put(DEFAULT_VIEW)}
              aria-label="Back to the standard columns"
              className="text-xs text-accent hover:underline"
            >
              Reset
            </button>
          </div>
        </div>
      )}
    </div>
  )
}

// --- a row --------------------------------------------------------------------------------------

function Row({
  libraryId,
  row: r,
  index,
  number,
  view,
  template,
  version = false,
  open = false,
  loading = false,
  onToggle,
  onPlay,
}: {
  libraryId: number
  row: TrackRow
  /** Where it's drawn (rows from the top, versions included). */
  index: number
  /** Its number in the list (a version under a song has none). */
  number?: number
  view: TracksView
  template: string
  /** One of an opened song's versions, drawn under it. */
  version?: boolean
  open?: boolean
  /** Its versions on their way. */
  loading?: boolean
  /** Opens or closes its versions (a song with more than one). */
  onToggle?: () => void
  onPlay: () => void
}) {
  const playing = usePlayingKey(libraryId) === r.item_key
  const target = (): MenuTarget => ({
    kind: 'song',
    libraryId,
    key: r.item_key,
    title: r.title,
    artist: r.artist,
    album: r.album_title,
    albumKey: r.album_item_key,
    artistKey: r.artist_item_key,
    thumb: r.album_thumb,
    play: onPlay,
  })
  const menu = menuProps(target)
  return (
    <div
      role="row"
      aria-rowindex={index + 2}
      onDoubleClick={onPlay}
      {...menu}
      className={`group absolute inset-x-0 grid items-center border-b border-border/40 text-sm hover:bg-surface-2 ${version ? 'bg-surface-2/50' : ''}`}
      style={{ ...menu.style, top: index * ROW, height: ROW, gridTemplateColumns: template }}
    >
      <span role="cell" className="relative flex items-center justify-end pr-3 text-xs text-muted tabular-nums">
        {playing ? <span className="text-accent">♪</span> : <span className="group-hover:invisible">{number ?? ''}</span>}
        <button
          type="button"
          aria-label={`Play ${r.title}`}
          onClick={onPlay}
          // (Round, in the accent colour: as the album pages' are.)
          className="absolute right-2.5 flex size-6 items-center justify-center rounded-full bg-accent text-on-accent opacity-0 shadow-sm transition-[opacity,transform] hover:scale-110 focus-visible:opacity-100 group-hover:opacity-100"
        >
          <svg viewBox="0 0 12 12" className="ml-px size-2.5" aria-hidden>
            <path d="M3 1.5v9l7.5-4.5z" fill="currentColor" />
          </svg>
        </button>
      </span>
      {view.columns.map((c) => {
        const col = COLUMNS[c.id]
        if (c.id === 'title')
          return (
            <span key={c.id} role="cell" className={`flex min-w-0 items-center gap-2.5 px-3 ${version ? 'pl-9' : ''}`}>
              <img
                src={imageUrl(libraryId, r.album_thumb, 64) ?? undefined}
                alt=""
                loading="lazy"
                className={`shrink-0 rounded bg-surface-2 object-cover ${version ? 'size-7' : 'size-8'}`}
              />
              <span className={`truncate ${version ? '' : 'font-medium'} ${playing ? 'text-accent' : ''}`}>{r.title}</span>
              {onToggle && (
                <Tooltip content={open ? 'Hide other versions' : `Show ${r.versions} other versions (live, demo, remastered…)`}>
                  <button
                    type="button"
                    aria-label={open ? `Hide the versions of ${r.title}` : `Show the ${r.versions} versions of ${r.title}`}
                    aria-expanded={open}
                    onClick={(e) => {
                      e.stopPropagation()
                      onToggle()
                    }}
                    onDoubleClick={(e) => e.stopPropagation()}
                    className={`flex shrink-0 items-center gap-0.5 rounded-full px-1.5 py-0.5 text-xs tabular-nums hover:bg-surface-2 hover:text-text ${open ? 'bg-surface-2 text-text' : 'text-muted'}`}
                  >
                    {r.versions}
                    {loading ? (
                      <Spinner small />
                    ) : (
                      <svg
                        viewBox="0 0 24 24"
                        className={`size-3.5 transition-transform ${open ? 'rotate-180' : ''}`}
                        fill="none"
                        stroke="currentColor"
                        strokeWidth={2.5}
                        strokeLinecap="round"
                        strokeLinejoin="round"
                        aria-hidden
                      >
                        <path d="m6 9 6 6 6-6" />
                      </svg>
                    )}
                  </button>
                </Tooltip>
              )}
            </span>
          )
        return (
          <span
            key={c.id}
            role="cell"
            className={`flex min-w-0 items-center px-3 ${col.right ? 'justify-end tabular-nums' : ''} ${c.id === 'artist' || c.id === 'album_artist' || c.id === 'album' ? '' : 'text-muted'}`}
          >
            {col.cell(r, libraryId)}
          </span>
        )
      })}
      <span aria-hidden />
      <span role="cell" className="flex items-center justify-center">
        <MoreButton target={target()} className="size-7 opacity-0 focus-visible:opacity-100 group-hover:opacity-100" />
      </span>
    </div>
  )
}

// --- the filters --------------------------------------------------------------------------------

function Filters({
  libraryId,
  typed,
  onType,
  filters,
  decade,
  formats,
  setParam,
  setCf,
  tags,
  setTags,
  onClear,
}: {
  libraryId: number
  typed: string
  onType: (q: string) => void
  filters: TrackFilters
  decade: number | undefined
  formats: string[]
  setParam: (key: string, value: string | number | undefined) => void
  setCf: (column: FilterColumn, entries: string[]) => void
  tags: number[]
  setTags: (tags: number[]) => void
  onClear: (() => void) | null
}) {
  const thumbs = useRatingScale().scale === 'thumbs'
  const genres = useTags(libraryId, 'genre')
  const styles = useTags(libraryId, 'style')
  const moods = useTags(libraryId, 'mood')
  const known = [
    ...(genres.data ?? []).map((t) => ({ ...t, group: 'Genres' })),
    ...(styles.data ?? []).map((t) => ({ ...t, group: 'Styles' })),
    ...(moods.data ?? []).map((t) => ({ ...t, group: 'Moods' })),
  ]
  const name = (id: number) => known.find((t) => t.id === id)?.name ?? '…'
  const any = (label: string) => ({ value: '', label })
  // The columns' own filters, each as a chip (its column may not be shown).
  const cf = filters.cf ?? []
  const columnChips: [FilterColumn, string][] = []
  for (const col of Object.values(COLUMNS)) {
    if (!col.filter) continue
    if (col.filter === 'tempo') {
      const r = rangeFilter(cf)
      if (r)
        columnChips.push([
          'tempo',
          r.from !== undefined && r.to !== undefined
            ? `Tempo: ${r.from}–${r.to} BPM`
            : r.from !== undefined
              ? `Tempo: ${r.from} BPM or more`
              : `Tempo: up to ${r.to} BPM`,
        ])
      continue
    }
    const f = valuesFilter(cf, col.filter)
    if (!f) continue
    const shown = (v: string) =>
      v === ''
        ? 'none'
        : col.filter === 'sounds'
          ? (v.split('---').at(-1) ?? v)
          : col.filter === 'genre'
            ? name(Number(v))
            : col.filter === 'format'
              ? v.toUpperCase()
              : v
    const list = f.values.slice(0, 3).map(shown).join(', ') + (f.values.length > 3 ? ` and ${f.values.length - 3} more` : '')
    columnChips.push([col.filter, `${col.label}: ${f.mode === 'not' ? `not ${list}` : list}`])
  }
  return (
    <div className="mb-3 space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <input
          type="search"
          value={typed}
          onChange={(e) => onType(e.target.value)}
          placeholder="Search tracks, artists, or albums"
          aria-label="Search tracks, artists, or albums"
          className={`w-full ${fieldFrame} px-3 py-1.5 text-sm sm:w-72`}
        />
        <Select
          size="sm"
          label="Genre, style, or mood"
          value={0}
          options={[
            { value: 0, label: 'Genre, style, or mood' },
            ...known.filter((t) => !tags.includes(t.id)).map((t) => ({ value: t.id, label: t.name, group: t.group })),
          ]}
          onChange={(id) => id && setTags([...tags, id])}
        />
        <Select
          size="sm"
          label="Decade"
          value={decade === undefined ? '' : String(decade)}
          options={[any('Any year'), ...DECADES.map((d) => ({ value: String(d), label: `${d}s` })), { value: '1940', label: 'Older' }]}
          onChange={(v) => setParam('decade', v || undefined)}
        />
        <Select
          size="sm"
          label="Rating"
          value={filters.rating === undefined ? '' : String(filters.rating)}
          options={[
            any('Any rating'),
            // (With likes: any like, three stars or more.)
            ...(thumbs
              ? [{ value: '3', label: 'Liked' }]
              : [5, 4, 3, 2, 1].map((n) => ({ value: String(n), label: n === 5 ? '★★★★★' : `${'★'.repeat(n)} or more` }))),
            { value: '0', label: 'Unrated' },
          ]}
          onChange={(v) => setParam('rating', v || undefined)}
        />
        <Select
          size="sm"
          label="Played"
          value={filters.played ?? ''}
          options={[any('Played or not'), { value: 'yes', label: 'Played' }, { value: 'no', label: 'Never played' }]}
          onChange={(v) => setParam('played', v || undefined)}
        />
        <Select
          size="sm"
          label="Added"
          value={filters.added_days === undefined ? '' : String(filters.added_days)}
          options={[
            any('Added any time'),
            { value: '7', label: 'Added this week' },
            { value: '30', label: 'Added this month' },
            { value: '90', label: 'Added in the last 3 months' },
            { value: '365', label: 'Added this year' },
          ]}
          onChange={(v) => setParam('added', v || undefined)}
        />
        {formats.length > 1 || filters.format ? (
          <Select
            size="sm"
            label="Format"
            value={filters.format ?? ''}
            options={[any('Any format'), ...formats.map((f) => ({ value: f, label: f.toUpperCase() }))]}
            onChange={(v) => setParam('format', v || undefined)}
          />
        ) : null}
        <Select
          size="sm"
          label="Lyrics"
          value={filters.lyrics ?? ''}
          options={[
            any('Lyrics or not'),
            { value: 'yes', label: 'With lyrics' },
            { value: 'synced', label: 'Synced lyrics' },
            { value: 'word', label: 'Word-synced lyrics' },
            { value: 'no', label: 'Without lyrics' },
          ]}
          onChange={(v) => setParam('lyrics', v || undefined)}
        />
        <Select
          size="sm"
          label="Covers"
          value={filters.covers ?? ''}
          options={[
            any('Covers or not'),
            { value: 'only', label: 'Only covers' },
            { value: 'none', label: 'No covers' },
            { value: 'originals', label: 'Originals of your covers' },
          ]}
          onChange={(v) => setParam('covers', v || undefined)}
        />
        {onClear && (
          <button type="button" onClick={onClear} className="px-2 text-sm text-accent hover:underline">
            Clear
          </button>
        )}
      </div>
      {(tags.length > 0 || columnChips.length > 0) && (
        <div className="flex flex-wrap gap-1.5">
          {columnChips.map(([column, text]) => (
            <span
              key={column}
              className="inline-flex items-center gap-1 rounded-full bg-accent/15 py-0.5 pl-3 pr-1 text-xs font-medium text-accent"
            >
              {text}
              <button
                type="button"
                aria-label={`Clear the filter: ${text}`}
                onClick={() => setCf(column, [])}
                className="flex size-5 items-center justify-center rounded-full hover:bg-accent/20"
              >
                <svg
                  viewBox="0 0 24 24"
                  className="size-3"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth={2.5}
                  strokeLinecap="round"
                  aria-hidden
                >
                  <path d="M6 6l12 12M18 6 6 18" />
                </svg>
              </button>
            </span>
          ))}
          {tags.map((id) => (
            <span
              key={id}
              className="inline-flex items-center gap-1 rounded-full bg-accent/15 py-0.5 pl-3 pr-1 text-xs font-medium text-accent"
            >
              {name(id)}
              <button
                type="button"
                aria-label={`Not ${name(id)}`}
                onClick={() => setTags(tags.filter((t) => t !== id))}
                className="flex size-5 items-center justify-center rounded-full hover:bg-accent/20"
              >
                <svg
                  viewBox="0 0 24 24"
                  className="size-3"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth={2.5}
                  strokeLinecap="round"
                  aria-hidden
                >
                  <path d="M6 6l12 12M18 6 6 18" />
                </svg>
              </button>
            </span>
          ))}
        </div>
      )}
    </div>
  )
}

/** "second", "third". */
function ordinal(n: number): string {
  return n === 2 ? 'second' : n === 3 ? 'third' : `${n}th`
}

/** The number of tracks listed; over it (and its (i)), why it isn't the library's number. */
function TrackCount({ total, every, filtered }: { total: number; every: number; filtered: boolean }) {
  const folded = every > total
  return (
    <Tooltip
      content={
        <span className="block max-w-72 space-y-1">
          {folded && (
            <span className="block">
              Each track is listed once. Its other versions (live, remastered, on compilations…) are under it: choose the arrow by its
              title. Including every version, there are {formatCount(every)} {every === 1 ? 'track' : 'tracks'}.
            </span>
          )}
          <span className="block">{filtered ? 'Only the tracks the search and filters let through, ' : 'Only '}in the library.</span>
        </span>
      }
    >
      <span
        tabIndex={0}
        className="inline-flex cursor-default items-center gap-1 rounded text-sm text-muted tabular-nums"
        aria-live="polite"
      >
        {formatCount(total)} {total === 1 ? 'track' : 'tracks'}
        <svg
          viewBox="0 0 24 24"
          className="size-4"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.8"
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-label="Why this number"
        >
          <circle cx="12" cy="12" r="9" />
          <path d="M12 11v5.5M12 7.8v.1" />
        </svg>
      </span>
    </Tooltip>
  )
}
