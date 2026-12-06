import { useEffect, useLayoutEffect, useRef, useState, type PointerEvent as ReactPointerEvent, type ReactNode } from 'react'
import { Link, Navigate, useSearchParams } from 'react-router'
import { useMe, useSetPreferences } from '../api/hooks'
import { imageUrl, useTags } from '../api/library'
import {
  PAGE,
  useTrackPages,
  useTrackVersions,
  type ColumnId,
  type SortKey,
  type TrackFilters,
  type TrackRow,
  type TrackSort,
  type TracksView,
} from '../api/tracks'
import { errorMessage } from '../api/client'
import { SongLyricsIcon } from '../components/LyricsIcon'
import { MoreButton } from '../components/QuickMenu'
import { RateStars } from '../components/RateStars'
import { Select } from '../components/Select'
import { Tooltip } from '../components/Tooltip'
import { Notice, Spinner } from '../components/ui'
import { fieldFrame } from '../components/looks'
import { useLibraryServer } from '../components/useLibraryServer'
import { describeCover, formatBytes, formatCompact, formatCount, formatDuration, formatRelative } from '../format'
import { start, usePlayer } from '../player/engine'
import { menuProps, type MenuTarget } from '../player/quickMenu'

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
const PLACE_KEY = 'plekstender-tracks-place'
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
  cell: (r: TrackRow, serverId: number) => ReactNode
}

const dash = <span className="text-muted/60">–</span>
const COLUMNS: Record<ColumnId, Column> = {
  number: { label: 'No.', width: 56, right: true, cell: (r) => r.number ?? dash },
  title: { label: 'Title', width: 300, sort: 'title', cell: () => null }, // (drawn by the row: it's the one with the cover)
  artist: {
    label: 'Artist',
    width: 200,
    sort: 'artist',
    cell: (r, serverId) =>
      r.artist_rating_key ? (
        <Link
          to={`/library/artists/${r.artist_rating_key}`}
          className="truncate hover:underline"
          onClick={(e) => e.stopPropagation()}
          {...menuProps({ kind: 'artist', serverId, key: r.artist_rating_key, title: r.artist ?? 'Artist' })}
        >
          {r.artist}
        </Link>
      ) : (
        <span className="truncate">{r.artist ?? ''}</span>
      ),
  },
  album: {
    label: 'Album',
    width: 220,
    sort: 'album',
    cell: (r, serverId) =>
      r.album_rating_key ? (
        <Link
          to={`/library/albums/${r.album_rating_key}`}
          className="truncate hover:underline"
          onClick={(e) => e.stopPropagation()}
          {...menuProps({
            kind: 'album',
            serverId,
            key: r.album_rating_key,
            title: r.album_title ?? 'Album',
            artist: r.artist,
            artistKey: r.artist_rating_key,
            thumb: r.album_thumb,
          })}
        >
          {r.album_title}
        </Link>
      ) : (
        <span className="truncate">{r.album_title ?? ''}</span>
      ),
  },
  year: { label: 'Year', width: 72, sort: 'year', right: true, cell: (r) => r.year ?? dash },
  length: { label: 'Length', width: 76, sort: 'length', right: true, cell: (r) => formatDuration(r.duration_ms) || dash },
  plays: { label: 'Plays', width: 72, sort: 'plays', most: true, right: true, cell: (r) => (r.plays ? formatCount(r.plays) : dash) },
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
    cell: (r, serverId) => (
      <RateStars serverId={serverId} ratingKey={r.rating_key} value={r.user_rating} label={`Rate ${r.title}`} size="size-3.5" />
    ),
  },
  added: { label: 'Added', width: 124, sort: 'added', most: true, cell: (r) => (r.added_at ? formatRelative(r.added_at) : dash) },
  popularity: {
    label: 'Popularity',
    width: 104,
    sort: 'popularity',
    most: true,
    right: true,
    cell: (r) => (r.popularity ? formatCompact(r.popularity) : dash),
  },
  genre: { label: 'Genre', width: 160, cell: (r) => (r.genres.length ? <span className="truncate">{r.genres.join(', ')}</span> : dash) },
  format: { label: 'Format', width: 80, sort: 'format', cell: (r) => (r.format ? r.format.toUpperCase() : dash) },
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

/** A saved view, without what's no longer a column (and the title always there). */
function cleaned(view: TracksView | null | undefined): TracksView {
  if (!view) return DEFAULT_VIEW
  const columns = view.columns.filter((c, i, all) => c.id in COLUMNS && all.findIndex((x) => x.id === c.id) === i)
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
  const { active, blocker } = useLibraryServer()
  const [params] = useSearchParams()
  // Opened without filters: those last used (kept in this browser), if any.
  const saved = params.toString() === '' ? readFilters() : null
  if (saved) return <Navigate to={{ search: `?${saved}` }} replace />
  if (blocker) return blocker
  return <Tracks serverId={active!.id} />
}

// --- the filters, in the address ------------------------------------------------------------

const DECADES = Array.from({ length: 8 }, (_, i) => 2020 - i * 10)
const NUMBER = (v: string | null) => (v && /^\d+$/.test(v) ? Number(v) : undefined)

const FILTERS_KEY = 'plekstender-tracks-filters'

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
  }
}

function Tracks({ serverId }: { serverId: number }) {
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

  // (Each change kept in the browser as it's made: opened again without any, it's as it was.
  // Not a sort the address asked for: that's for this visit.)
  const setParams: typeof setAddress = (next, options) =>
    setAddress((p) => {
      const out = typeof next === 'function' ? next(p) : new URLSearchParams(next as ConstructorParameters<typeof URLSearchParams>[0])
      const kept = new URLSearchParams(out as ConstructorParameters<typeof URLSearchParams>[0])
      kept.delete('sort')
      saveFilters(kept.toString())
      return out
    }, options)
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
  const toggleSong = (ratingKey: number, i: number) => {
    const next = new Map(opened)
    if (next.has(ratingKey)) next.delete(ratingKey)
    else next.set(ratingKey, i)
    setOpenState({ key: filterKey, songs: next })
  }
  const { rows: versions, loading: versionsLoading } = useTrackVersions(serverId, [...opened.keys()], filters)
  const extra = [...opened.keys()].reduce((n, key) => n + (versions.get(key)?.length ?? 0), 0)
  // The pages in view: those of the rows from `extra` before the first drawn (versions shift
  // what's drawn down by at most that many) to the last.
  const wantedPages: number[] = []
  for (let p = Math.floor(Math.max(0, range.start - extra) / PAGE); p <= Math.floor(range.end / PAGE); p++) wantedPages.push(p)
  const { pages, first, isPending, reloading, error } = useTrackPages(
    serverId,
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
      const at = page.items.findIndex((t) => t.rating_key === key)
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
  // The tracks loaded around one (it plays from there; Previous goes back through them).
  const around = (i: number) => {
    const keys: number[] = []
    let from = i
    while (from > 0 && i - from < 50 && rowAt(from - 1)) from--
    for (let k = from; k < Math.min(total, i + 200); k++) {
      const r = rowAt(k)
      if (!r) break
      keys.push(r.rating_key)
    }
    return keys
  }
  const play = (i: number) => {
    const r = rowAt(i)
    if (r) void start(serverId, { kind: 'songs', rating_keys: around(i), start_rating_key: r.rating_key }, 'Tracks')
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
          <div className="flex items-center gap-2">
            {first && <TrackCount total={total} every={first.every ?? total} filtered={filtered} />}
            <ColumnMenu view={view} put={put} />
          </div>
        </div>
        <Filters
          serverId={serverId}
          typed={typed}
          onType={setTyped}
          filters={filters}
          decade={decade}
          formats={first?.formats ?? []}
          setParam={setParam}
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
          className="relative isolate overflow-auto rounded-xl border border-border bg-surface/40"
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
            <Header view={view} template={template} put={put} />
            <div role="rowgroup" className="relative" style={{ height: drawn * ROW }}>
              {shown.map((v) => {
                const { i, version } = slotAt(v)
                if (version)
                  return (
                    <Row
                      key={`v-${version.rating_key}`}
                      serverId={serverId}
                      row={version}
                      index={v}
                      view={view}
                      template={template}
                      version
                      onPlay={() =>
                        void start(
                          serverId,
                          { kind: 'songs', rating_keys: [version.rating_key], start_rating_key: version.rating_key },
                          'Tracks',
                        )
                      }
                      songs={() => [version.rating_key]}
                    />
                  )
                const r = rowAt(i)
                return r ? (
                  <Row
                    key={r.rating_key}
                    serverId={serverId}
                    row={r}
                    index={v}
                    number={i + 1}
                    view={view}
                    template={template}
                    open={opened.has(r.rating_key)}
                    loading={versionsLoading.has(r.rating_key)}
                    onToggle={r.versions > 1 ? () => toggleSong(r.rating_key, i) : undefined}
                    onPlay={() => play(i)}
                    songs={() => around(i)}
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
              <p className="px-4 py-6 text-sm text-muted">{filtered ? 'No tracks like that.' : 'No tracks yet.'}</p>
            )}
          </div>
        </div>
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

function Header({ view, template, put }: { view: TracksView; template: string; put: (next: TracksView, save?: boolean) => void }) {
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
      className="sticky -top-px z-10 grid border-b border-border bg-bg pt-px text-[11px] font-semibold uppercase tracking-wider text-muted [background-image:linear-gradient(color-mix(in_srgb,var(--color-surface)_40%,transparent),color-mix(in_srgb,var(--color-surface)_40%,transparent))]"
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
            className={`group/h relative flex min-w-0 cursor-grab items-center touch-none ${order.drag?.id === c.id ? 'opacity-40' : ''}`}
          >
            {col.sort ? (
              <button
                type="button"
                onClick={(e) => sortBy(col, e.shiftKey)}
                aria-label={at > 0 ? `${col.label}, sorted ${ordinal(at + 1)}, ${desc ? 'descending' : 'ascending'}` : undefined}
                className={`flex h-full min-w-0 flex-1 items-center gap-1 px-3 uppercase tracking-wider hover:text-text ${col.right ? 'justify-end' : ''} ${at >= 0 ? 'text-text' : ''}`}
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
            <Edge label={`${col.label}'s width`} width={c.width} onWidth={(w, save) => widen(c.id, w, save)} />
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
    const esc = (e: KeyboardEvent) => e.key === 'Escape' && setOpen(false)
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
                    <span
                      aria-hidden
                      className={`flex size-4 shrink-0 items-center justify-center rounded border ${on ? 'border-accent bg-accent text-on-accent' : 'border-border bg-surface-2'} ${id === 'title' ? 'opacity-50' : ''}`}
                    >
                      {on && (
                        <svg
                          viewBox="0 0 24 24"
                          className="size-3"
                          fill="none"
                          stroke="currentColor"
                          strokeWidth={3.5}
                          strokeLinecap="round"
                          strokeLinejoin="round"
                        >
                          <path d="m5 12 5 5 9-10" />
                        </svg>
                      )}
                    </span>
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
  serverId,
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
  songs,
}: {
  serverId: number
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
  songs: () => number[]
}) {
  const player = usePlayer()
  const playing = player.serverId === serverId && player.items[player.index]?.rating_key === r.rating_key
  const target = (): MenuTarget => ({
    kind: 'song',
    serverId,
    key: r.rating_key,
    title: r.title,
    artist: r.artist,
    album: r.album_title,
    albumKey: r.album_rating_key,
    artistKey: r.artist_rating_key,
    thumb: r.album_thumb,
    songs: songs(),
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
                src={imageUrl(serverId, r.album_thumb, 64) ?? undefined}
                alt=""
                loading="lazy"
                className={`shrink-0 rounded bg-surface-2 object-cover ${version ? 'size-7' : 'size-8'}`}
              />
              <span className={`truncate ${version ? '' : 'font-medium'} ${playing ? 'text-accent' : ''}`}>{r.title}</span>
              {onToggle && (
                <Tooltip content={open ? 'Hide its versions' : `Show its ${r.versions} versions (live, demo, remastered…)`}>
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
            className={`flex min-w-0 items-center px-3 ${col.right ? 'justify-end tabular-nums' : ''} ${c.id === 'artist' || c.id === 'album' ? '' : 'text-muted'}`}
          >
            {col.cell(r, serverId)}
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
  serverId,
  typed,
  onType,
  filters,
  decade,
  formats,
  setParam,
  tags,
  setTags,
  onClear,
}: {
  serverId: number
  typed: string
  onType: (q: string) => void
  filters: TrackFilters
  decade: number | undefined
  formats: string[]
  setParam: (key: string, value: string | number | undefined) => void
  tags: number[]
  setTags: (tags: number[]) => void
  onClear: (() => void) | null
}) {
  const genres = useTags(serverId, 'genre')
  const styles = useTags(serverId, 'style')
  const moods = useTags(serverId, 'mood')
  const known = [
    ...(genres.data ?? []).map((t) => ({ ...t, group: 'Genres' })),
    ...(styles.data ?? []).map((t) => ({ ...t, group: 'Styles' })),
    ...(moods.data ?? []).map((t) => ({ ...t, group: 'Moods' })),
  ]
  const name = (id: number) => known.find((t) => t.id === id)?.name ?? '…'
  const any = (label: string) => ({ value: '', label })
  return (
    <div className="mb-3 space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <input
          type="search"
          value={typed}
          onChange={(e) => onType(e.target.value)}
          placeholder="Search tracks, artists or albums"
          aria-label="Search tracks, artists or albums"
          className={`w-full ${fieldFrame} px-3 py-1.5 text-sm sm:w-72`}
        />
        <Select
          size="sm"
          label="Genre, style or mood"
          value={0}
          options={[
            { value: 0, label: 'Genre, style or mood' },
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
            ...[5, 4, 3, 2, 1].map((n) => ({ value: String(n), label: n === 5 ? '★★★★★' : `${'★'.repeat(n)} or more` })),
            { value: '0', label: 'Not rated' },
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
            { value: '90', label: 'Added in 3 months' },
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
      {tags.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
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
              Each song is listed once; its other versions (live, remastered, on compilations…) open under it, from the arrow by its title.
              With every version, there are {formatCount(every)} {every === 1 ? 'track' : 'tracks'}.
            </span>
          )}
          <span className="block">
            {filtered ? 'Only the tracks the search and filters let through, ' : 'Only '}in the music libraries you chose, that your Plex
            account can see.
          </span>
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
