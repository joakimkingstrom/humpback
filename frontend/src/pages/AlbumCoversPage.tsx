import { useDeferredValue, useEffect, useRef, useState } from 'react'
import { Link } from 'react-router'
import {
  useAlbumCovers,
  useApplyBest,
  useApplyCover,
  useCoverCandidates,
  useCoverPreview,
  useCoverSources,
  useKeepCover,
  useStartBestCovers,
  type AlbumCover,
  type BestOutcome,
  type BestSource,
  type CoverFilter,
  type CoverSort,
  type CoverSource,
  type LowPx,
} from '../api/albumCovers'
import { useArtworkJobs, useUploadImage, type SourceSpec } from '../api/artwork'
import { useMe, useSetPreferences } from '../api/hooks'
import { errorMessage, type Schemas } from '../api/client'
import { isPluginTab, usePicturePlugins } from '../api/plugins'
import { imageUrl } from '../api/library'
import { FilePicker } from '../components/controls'
import { Artwork } from '../components/library'
import { Zoomable } from '../components/Lightbox'
import { ArtworkJobStop } from '../components/ArtworkJobStatus'
import { ResultStrip } from '../components/ResultStrip'
import { ScrollTabs } from '../components/ScrollTabs'
import { Segmented } from '../components/Segmented'
import { Button, Card, Chip, Notice, Spinner } from '../components/ui'
import { fieldClass, fieldFrame } from '../components/looks'
import { useFillHeight } from '../fillHeight'
import { formatCount, formatRelative } from '../format'
import { useRangeSelection } from '../selection'
import { Select } from '../components/Select'

type Tab = CoverSource | 'upload'
// The built-in sources, as the preferences keep them (plugins' tabs are kept apart).
type BuiltInSource = Schemas['Preferences']['cover_source']
type BuiltInTab = NonNullable<Schemas['Preferences']['cover_tabs']>[number]

const FILTERS: [CoverFilter, string][] = [
  ['needs', 'Needs a better one'],
  ['missing', 'No cover'],
  ['low', 'Low resolution'],
  ['ok', 'Fine'],
  ['all', 'All'],
]
const TABS: [Tab, string][] = [
  ['deezer', 'Deezer'],
  ['itunes', 'iTunes'],
  ['coverartarchive', 'Cover Art Archive'],
  ['tidal', 'Tidal'],
  ['fanart', 'fanart.tv'],
  ['servers', 'Paired servers'],
  ['search', 'Web search'],
  ['upload', 'Upload'],
]
const SOURCE_NAME: Record<string, string> = {
  coverartarchive: 'Cover Art Archive',
  deezer: 'Deezer',
  itunes: 'iTunes',
  tidal: 'Tidal',
  fanart: 'fanart.tv',
  servers: 'a paired server',
  library: 'the library',
  search: 'web search',
  upload: 'an upload',
}
/** Where a cover came from, in words (a plugin since removed: no longer named). */
const sourceName = (source: string) => SOURCE_NAME[source] ?? (isPluginTab(source) ? 'a plugin' : source)

const size = (w: number | null | undefined, h: number | null | undefined) => (w && h ? `${w}×${h}` : null)
/** From this many pixels on the shorter side a cover is shown in green: as good as it gets. */
const GREAT = 1500
const great = (w: number | null | undefined, h: number | null | undefined) => Boolean(w && h && Math.min(w, h) >= GREAT)
const sizeTone = (w: number | null | undefined, h: number | null | undefined) => (great(w, h) ? 'text-ok' : 'text-muted')

/** How a cover is doing, for the list and the editor. */
function CoverBadge({ cover }: { cover: AlbumCover }) {
  const [text, tone] =
    cover.state === 'missing'
      ? [cover.thumb ? 'Can’t be read' : 'No cover', 'bg-danger/15 text-danger']
      : cover.state === 'low'
        ? [size(cover.width, cover.height) ?? 'Low', 'bg-warn/15 text-warn']
        : cover.state === 'unchecked'
          ? ['Measuring…', 'text-muted']
          : [size(cover.width, cover.height) ?? 'OK', great(cover.width, cover.height) ? 'bg-ok/15 text-ok' : 'text-muted']
  return (
    <span className={`shrink-0 rounded-full px-2 py-0.5 text-[11px] font-medium tabular-nums ${tone}`}>
      {cover.kept ? `Kept · ${text}` : text}
    </span>
  )
}

const LOW_LIMITS: LowPx[] = [600, 1000, 1500]
const SORTS: [CoverSort, string][] = [
  ['smallest', 'Smallest cover first'],
  ['added', 'Added'],
  ['changed', 'Recently changed'],
  ['name', 'Artist'],
]

/** A choice kept in this browser between visits. */
function useKept<T extends string | number>(key: string, initial: T, allowed: readonly T[]): [T, (v: T) => void] {
  const [value, setValue] = useState<T>(() => {
    const stored = localStorage.getItem(key)
    const found = allowed.find((a) => String(a) === stored)
    return found ?? initial
  })
  return [
    value,
    (v: T) => {
      localStorage.setItem(key, String(v))
      setValue(v)
    },
  ]
}

/** Library → Edit → Album covers (server owners): the albums down the left third, the
 * preview and (glued to the bottom of the window) the covers found on the rest. */
export function AlbumCovers({ libraryId }: { libraryId: number }) {
  const [show, setShow] = useState<CoverFilter>('needs')
  const [query, setQuery] = useState('')
  const me = useMe()
  const savePreferences = useSetPreferences()
  // Kept on the account (paired servers' covers replace ones under it), and in this browser
  // from before that.
  const [keptLow, keepLow] = useKept<LowPx>('cover-low-px', 600, LOW_LIMITS)
  const savedLow = (me.data?.preferences?.cover_low_px ?? null) as LowPx | null
  const lowPx = savedLow ?? keptLow
  const setLowPx = (px: LowPx) => {
    keepLow(px)
    savePreferences.mutate({ cover_low_px: px })
  }
  const moved = useRef(false)
  useEffect(() => {
    if (moved.current || !me.data || savedLow !== null || keptLow === 600) return
    moved.current = true
    savePreferences.mutate({ cover_low_px: keptLow })
  }, [me.data, savedLow, keptLow, savePreferences])
  const [chosenSort, setSort] = useKept<CoverSort | 'auto'>('cover-sort', 'auto', ['auto', 'smallest', 'added', 'changed', 'name'])
  const sort: CoverSort = chosenSort === 'auto' ? (show === 'all' ? 'name' : 'smallest') : chosenSort
  const [selected, setSelected] = useState<AlbumCover | null>(null)
  const q = useDeferredValue(query.trim())
  const albums = useAlbumCovers(libraryId, show, q, lowPx, sort)
  const { ref: fillRef, style: fillStyle } = useFillHeight<HTMLDivElement>()
  const items = albums.data?.pages.flatMap((p) => p.items) ?? []
  const counts = albums.data?.pages[0]?.counts ?? {}
  const n = (k: string) => counts[k] ?? 0
  const filterCount: Record<CoverFilter, number> = {
    needs: n('missing') + n('low'),
    missing: n('missing'),
    low: n('low'),
    ok: n('ok'),
    all: n('missing') + n('low') + n('ok') + n('unchecked') + n('kept'),
  }
  const current = selected ? (items.find((a) => a.item_key === selected.item_key) ?? selected) : null
  const ticked = useRangeSelection<number>()
  const order = items.map((a) => a.item_key)

  return (
    <div
      ref={fillRef}
      style={fillStyle}
      className="grid grid-cols-1 gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,2fr)] lg:grid-rows-[minmax(0,1fr)]"
    >
      <section
        aria-label="Albums"
        className={`min-h-0 flex-col gap-3 pop-card rounded-2xl border border-border bg-surface p-3 ${current ? 'hidden lg:flex' : 'flex'}`}
      >
        <input
          type="search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search albums or artists"
          aria-label="Search albums or artists"
          className={`w-full ${fieldClass}`}
        />
        <div className="flex flex-wrap gap-1.5" role="group" aria-label="Show">
          {FILTERS.map(([key, label]) => (
            <Chip key={key} on={show === key} onClick={() => setShow(key)}>
              {label} <span className="tabular-nums opacity-70">{formatCount(filterCount[key])}</span>
            </Chip>
          ))}
        </div>
        <div className="flex flex-wrap items-end justify-between gap-x-3 gap-y-2 text-xs text-muted">
          <div className="space-y-1">
            <span className="block" aria-hidden>
              Low resolution: under
            </span>
            <Segmented<string>
              label="Low resolution: under"
              value={String(lowPx)}
              onChange={(v) => setLowPx(Number(v) as LowPx)}
              options={LOW_LIMITS.map((px) => [String(px), `${px} px`])}
              size="sm"
            />
          </div>
          <div className="space-y-1">
            <span id="covers-sort" className="block">
              Sort
            </span>
            <Select<CoverSort>
              labelledBy="covers-sort"
              size="sm"
              value={sort}
              onChange={setSort}
              options={SORTS.map(([value, label]) => ({ value, label }))}
            />
          </div>
        </div>
        {((show !== 'all' && (albums.data?.pages[0]?.total ?? 0) > 0) || ticked.selected.size > 0) && (
          <BestMatches
            libraryId={libraryId}
            show={show === 'all' ? 'needs' : show}
            q={q}
            lowPx={lowPx}
            count={albums.data?.pages[0]?.total ?? 0}
            ticked={[...ticked.selected]}
            onStarted={ticked.clear}
          />
        )}
        {n('unchecked') > 0 && (
          <p className="flex items-center gap-2 text-xs text-muted">
            <Spinner small /> Measuring {formatCount(n('unchecked'))} covers…
          </p>
        )}
        {albums.isPending ? (
          <div className="flex justify-center py-8">
            <Spinner />
          </div>
        ) : albums.isError ? (
          <Notice tone="error">{errorMessage(albums.error)}</Notice>
        ) : (
          <ul
            className="max-h-[70vh] min-h-0 flex-1 divide-y divide-border overflow-y-auto border-t border-border lg:max-h-none"
            aria-label="Albums"
          >
            {items.map((a) => (
              <li
                key={a.item_key}
                className={`flex items-center rounded-lg ${current?.item_key === a.item_key ? 'bg-surface-2' : 'hover:bg-surface-2'}`}
              >
                <input
                  type="checkbox"
                  aria-label={`Choose ${a.title}`}
                  title="Choose (shift-click: a range)"
                  checked={ticked.selected.has(a.item_key)}
                  onChange={() => undefined}
                  onClick={(e) => ticked.toggle(a.item_key, order, e.shiftKey)}
                  className="ml-2 shrink-0"
                />
                <button
                  type="button"
                  onClick={() => setSelected(a)}
                  className="flex min-w-0 flex-1 items-center gap-3 px-2 py-2 text-left text-sm"
                >
                  <Artwork libraryId={libraryId} path={a.thumb} title={a.title} size={96} className="size-10 shrink-0" />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate font-medium">{a.title}</span>
                    <span className="block truncate text-xs text-muted">
                      {sort === 'added' && a.added_at
                        ? [a.artist, `added ${formatRelative(a.added_at)}`].filter(Boolean).join(' · ')
                        : sort === 'changed' && a.applied_at
                          ? [a.artist, `changed ${formatRelative(a.applied_at)}`].filter(Boolean).join(' · ')
                          : [a.artist, a.year].filter(Boolean).join(' · ')}
                    </span>
                  </span>
                  <CoverBadge cover={a} />
                </button>
              </li>
            ))}
            {albums.hasNextPage && (
              <li className="p-2 text-center">
                <Button variant="ghost" busy={albums.isFetchingNextPage} onClick={() => void albums.fetchNextPage()}>
                  More
                </Button>
              </li>
            )}
            {items.length === 0 && (
              <li className="p-3 text-sm text-muted">
                {show === 'all' || q
                  ? 'No albums match.'
                  : n('unchecked')
                    ? 'None so far: covers are still being measured.'
                    : 'None: every cover looks good.'}
              </li>
            )}
          </ul>
        )}
        <p className="px-1 text-xs text-muted">Low resolution: under {lowPx} pixels on the shorter side.</p>
      </section>
      {current ? (
        <CoverEditor key={current.item_key} libraryId={libraryId} album={current} onBack={() => setSelected(null)} onSaved={setSelected} />
      ) : (
        <Card>
          <p className="text-sm text-muted">Choose an album to find it a better cover.</p>
        </Card>
      )}
    </div>
  )
}

/** One album's cover: now and a new one side by side, the sources below, and Save.
 * On this page, and from an album's own page (`back` names where Back goes, always shown). */
export function CoverEditor({
  libraryId,
  album,
  onBack,
  onSaved,
  back,
  className = '',
}: {
  libraryId: number
  album: AlbumCover
  onBack: () => void
  onSaved: (album: AlbumCover) => void
  back?: string
  className?: string
}) {
  const me = useMe()
  const savePreferences = useSetPreferences()
  const usable = useUsableSources(libraryId)
  const uploads = useCoverSources(libraryId).data?.upload ?? true
  // The built-in sources set up here, then each cover plugin that's on, then web search.
  const plugins = usePicturePlugins('cover').map(({ tab, name }): [Tab, string] => [tab, name])
  const builtIn = TABS.filter(([key]) => (key === 'upload' ? uploads : usable.includes(key)))
  const tabs = [...builtIn, ...plugins]
  const tabName = Object.fromEntries(tabs) as Record<Tab, string>
  // Each in your order (others after them, as listed): the plugins' (kept apart from the
  // built-in sources', which apps know) together, before Search and Upload.
  const inOrder = (keys: Tab[], saved: Tab[]) => [...saved.filter((k) => keys.includes(k)), ...keys.filter((k) => !saved.includes(k))]
  const builtInOrder = inOrder(
    builtIn.map(([k]) => k),
    (me.data?.preferences?.cover_tabs ?? []) as Tab[],
  )
  const pluginOrder = inOrder(
    plugins.map(([k]) => k),
    (me.data?.preferences?.cover_plugin_tabs ?? []).filter(isPluginTab),
  )
  const last = builtInOrder.findIndex((k) => k === 'search' || k === 'upload')
  const tabOrder =
    last < 0 ? [...builtInOrder, ...pluginOrder] : [...builtInOrder.slice(0, last), ...pluginOrder, ...builtInOrder.slice(last)]
  // The default: a plugin's while it's on, else a built-in source.
  const pluginDefault = me.data?.preferences?.cover_plugin_default
  const opensOn: Tab =
    pluginDefault && isPluginTab(pluginDefault) && pluginOrder.includes(pluginDefault)
      ? pluginDefault
      : ((me.data?.preferences?.cover_source ?? 'deezer') as Tab)
  const [picked, setTab] = useState<Tab>(opensOn)
  // Only sources that are set up: the default (or the first) when the one picked isn't.
  const tab: Tab = tabs.some(([k]) => k === picked) ? picked : tabs.some(([k]) => k === opensOn) ? opensOn : tabs[0][0]
  const [source, setSource] = useState<SourceSpec | null>(null)
  // Cropped to a square unless unticked, for people who chose that (Crop to a square → Always).
  const squarePref = me.data?.preferences?.square_covers ?? false
  const [squareChoice, setSquare] = useState<boolean | null>(null)
  const square = squareChoice ?? squarePref
  const [notice, setNotice] = useState<string | null>(null)
  const preview = useCoverPreview(libraryId, album.item_key, source, square)
  const apply = useApplyCover(libraryId)
  const best = useApplyBest(libraryId)
  const [found, setFound] = useState<BestOutcome | null>(null)
  const keep = useKeepCover(libraryId)
  const choose = (spec: SourceSpec) => {
    setNotice(null)
    setSource(spec)
  }
  const now = size(album.width, album.height)
  const wide = preview.width && preview.height && preview.width !== preview.height

  const results =
    tab === 'upload' ? (
      <CoverUpload libraryId={libraryId} onUploaded={(id) => choose({ kind: 'upload', upload_id: id })} />
    ) : tab === 'search' ? (
      <WebSearch
        libraryId={libraryId}
        album={album}
        selected={source?.kind === 'candidate' ? (source.token ?? null) : null}
        onChoose={(token) => choose({ kind: 'candidate', token })}
      />
    ) : (
      <CoverGrid
        libraryId={libraryId}
        album={album}
        source={tab}
        sourceName={tabName[tab]}
        selected={source?.kind === 'candidate' ? (source.token ?? null) : null}
        onChoose={(token) => choose({ kind: 'candidate', token })}
      />
    )

  return (
    <div className={`flex min-h-0 min-w-0 flex-col gap-4 ${className}`}>
      {/* The album and the preview: all the room above the results. */}
      <section
        aria-label="Preview"
        className="flex min-h-0 flex-1 flex-col gap-3 pop-card rounded-2xl border border-border bg-surface p-4 sm:p-5"
      >
        <div className="flex flex-wrap items-center gap-3">
          <button type="button" onClick={onBack} className={`text-sm text-muted hover:text-text ${back ? '' : 'lg:hidden'}`}>
            ← {back ?? 'Albums'}
          </button>
          <div className="min-w-0 flex-1">
            <h2 className="truncate text-2xl font-bold">
              <Link to={`/library/albums/${album.item_key}`} className="hover:underline">
                {album.title}
              </Link>
            </h2>
            <p className="truncate text-sm text-muted">{[album.artist, album.year].filter(Boolean).join(' · ')}</p>
          </div>
          <Button
            variant="secondary"
            busy={best.isPending}
            title="The largest cover of this album on Deezer, iTunes, Tidal, or the Cover Art Archive, if it’s at least 1000 × 1000"
            onClick={() =>
              best.mutate(album.item_key, {
                onSuccess: (out) => {
                  setFound(out)
                  if (out.outcome === 'applied' && out.cover) {
                    setSource(null)
                    onSaved(out.cover)
                  }
                },
              })
            }
          >
            Apply best match
          </Button>
          {album.state !== 'ok' && album.state !== 'unchecked' && (
            <Button
              variant="ghost"
              busy={keep.isPending}
              onClick={() =>
                keep.mutate({ key: album.item_key, kept: !album.kept }, { onSuccess: () => onSaved({ ...album, kept: !album.kept }) })
              }
            >
              {album.kept ? 'Show in the list again' : 'It’s fine as it is'}
            </Button>
          )}
        </div>
        {best.isError && <Notice tone="error">{errorMessage(best.error)}</Notice>}
        {found && <Notice>{bestText(found)}</Notice>}

        {/* As big as fits: two squares side by side in the room the preview has. */}
        <div className="flex min-h-0 flex-1 justify-center gap-6 lg:[container-type:size]">
          <figure className="w-1/2 space-y-1 lg:w-[min(calc(100cqh-1.75rem),calc(50cqw-0.75rem))]">
            <Zoomable
              image={
                album.thumb
                  ? {
                      src: imageUrl(libraryId, album.thumb, 1000)!,
                      alt: `Current cover of ${album.title}`,
                    }
                  : null
              }
            >
              <Artwork libraryId={libraryId} path={album.thumb} title={album.title} size={1000} className="w-full" />
            </Zoomable>
            <figcaption className="text-center text-sm text-muted">
              Now
              {now && <span className={sizeTone(album.width, album.height)}> · {now}</span>}
            </figcaption>
          </figure>
          <figure className="w-1/2 space-y-1 lg:w-[min(calc(100cqh-1.75rem),calc(50cqw-0.75rem))]">
            <div className="relative aspect-square overflow-hidden rounded-lg bg-surface-2">
              {preview.url && (
                <Zoomable
                  image={{
                    src: preview.url,
                    alt: `New cover for ${album.title}`,
                  }}
                  className="size-full"
                >
                  <img src={preview.url} alt={`New cover for ${album.title}`} className="size-full object-contain" />
                </Zoomable>
              )}
              {!source && (
                <span className="absolute inset-0 flex items-center justify-center p-2 text-center text-sm text-muted">
                  Choose a cover below
                </span>
              )}
              {preview.loading && (
                <span className="absolute inset-0 flex items-center justify-center bg-bg/40">
                  <Spinner />
                </span>
              )}
            </div>
            <figcaption className="text-center text-sm text-muted">
              New
              {preview.width ? (
                <span className={sizeTone(preview.width, preview.height)}> · {size(preview.width, preview.height)}</span>
              ) : (
                ''
              )}
            </figcaption>
          </figure>
        </div>
        {preview.error && (
          <div className="mt-3">
            <Notice tone="error">{preview.error}</Notice>
          </div>
        )}
        {/* Save, with how the cover is cropped beside it. */}
        <div className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-2 text-sm">
          <Button
            variant="primary"
            disabled={!source || Boolean(preview.error)}
            busy={apply.isPending}
            onClick={() =>
              source &&
              apply.mutate(
                { key: album.item_key, source, square },
                {
                  onSuccess: (saved) => {
                    setNotice('Saved.')
                    setSource(null)
                    onSaved(saved)
                  },
                },
              )
            }
          >
            Save
          </Button>
          {(wide || square) && (
            <>
              <label className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={square}
                  onChange={(e) => setSquare(e.target.checked)}
                  className="accent-[var(--color-accent)]"
                />
                Crop to a square
              </label>
              <label className="flex items-center gap-2 text-xs text-muted">
                <input
                  type="checkbox"
                  checked={squarePref}
                  disabled={savePreferences.isPending}
                  onChange={(e) => {
                    savePreferences.mutate({ square_covers: e.target.checked })
                    setSquare(null) // follow the new default
                  }}
                  className="accent-[var(--color-accent)]"
                />
                Always (for every album)
              </label>
            </>
          )}
        </div>
        {apply.isError && (
          <div className="mt-3">
            <Notice tone="error">{errorMessage(apply.error)}</Notice>
          </div>
        )}
        {notice && <p className="mt-3 text-sm text-ok">{notice}</p>}
        {album.applied_at && (
          <p className="mt-2 text-xs text-muted">
            Last changed {formatRelative(album.applied_at)}
            {album.source && ` (from ${album.source_name ?? sourceName(album.source)})`}.
          </p>
        )}
        <p className="mt-3 text-xs text-muted">Saved for everyone using the library. Covers over 3000 pixels are scaled down.</p>
      </section>

      {/* The covers found: one row, glued to the bottom of the window, scrolling sideways. */}
      <section
        aria-label="Where from"
        className="flex h-[19rem] shrink-0 flex-col pop-card rounded-2xl border border-border bg-surface px-3 pt-2 pb-3"
      >
        <ScrollTabs
          label="Where from"
          className="pop-tabs mb-3 border-b border-border"
          order={tabOrder}
          onReorder={(order) =>
            savePreferences.mutate({
              cover_tabs: order.filter((k) => !isPluginTab(k)) as BuiltInTab[],
              cover_plugin_tabs: order.filter(isPluginTab),
            })
          }
          renderTab={(key) => (
            // The star: the default source (filled), or make this one the default.
            <span
              role="presentation"
              className={`group flex items-center border-b-2 pb-2 ${tab === key ? 'border-accent' : 'border-transparent'}`}
            >
              <button
                type="button"
                role="tab"
                aria-selected={tab === key}
                onClick={() => setTab(key)}
                className={`pl-3 text-sm font-medium ${key === 'upload' ? 'pr-3' : 'pr-1'} ${tab === key ? 'text-text' : 'text-muted hover:text-text'}`}
              >
                {tabName[key]}
              </button>
              {key !== 'upload' &&
                (key === opensOn ? (
                  <span className="pr-3 text-sm text-accent" title="Default source" aria-label="Default source">
                    ★
                  </span>
                ) : (
                  <button
                    type="button"
                    onClick={() =>
                      savePreferences.mutate(
                        isPluginTab(key)
                          ? { cover_plugin_default: key }
                          : { cover_source: key as BuiltInSource, cover_plugin_default: null },
                      )
                    }
                    title="Set as default source"
                    aria-label={`Set ${tabName[key]} as default source`}
                    className={`pr-3 text-sm text-muted hover:text-accent focus-visible:opacity-100 ${tab === key ? 'opacity-100' : 'opacity-0 group-hover:opacity-100'}`}
                  >
                    ☆
                  </button>
                ))}
            </span>
          )}
        />
        <div className="flex min-h-0 flex-1 flex-col overflow-y-auto">{results}</div>
      </section>
    </div>
  )
}

const BEST_RULE = 'the same album by the same artist, at least 1000 × 1000'

function bestText(out: BestOutcome): string {
  const from = out.cover?.source_name ?? (out.source ? sourceName(out.source) : null)
  const found = from ? `${from}, ${size(out.width, out.height)}` : ''
  if (out.outcome === 'applied') return `Saved the best match (${found}).`
  if (out.outcome === 'already') return `The current cover is already as large as the best match (${found}).`
  return `No match found: nothing on Deezer, iTunes, Tidal, or the Cover Art Archive is ${BEST_RULE}.`
}

/** The best match for every album listed, in the background (a few seconds an album). */
const BEST_SOURCES: [BestSource, string][] = [
  ['deezer', 'Deezer'],
  ['itunes', 'iTunes'],
  ['tidal', 'Tidal'],
  ['coverartarchive', 'Cover Art Archive'],
  ['servers', 'Paired servers'],
]

// Needing nothing set up: what's offered until the server says which are usable.
const OPEN_SOURCES: CoverSource[] = ['deezer', 'itunes', 'coverartarchive']

function useUsableSources(libraryId: number): CoverSource[] {
  return useCoverSources(libraryId).data?.sources ?? OPEN_SOURCES
}

function BestMatches({
  libraryId,
  show,
  q,
  lowPx,
  count: listed,
  ticked,
  onStarted,
}: {
  libraryId: number
  show: Exclude<CoverFilter, 'all'>
  q: string
  lowPx: LowPx
  count: number
  /** The ticked albums: these instead of the ones listed. */
  ticked: number[]
  onStarted: () => void
}) {
  const count = ticked.length || listed
  const upgrade = !ticked.length && show === 'ok'
  const jobs = useArtworkJobs(libraryId)
  const start = useStartBestCovers(libraryId)
  const me = useMe()
  const savePreferences = useSetPreferences()
  const usable = useUsableSources(libraryId)
  const offered = BEST_SOURCES.filter(([key]) => usable.includes(key))
  const saved = me.data?.preferences?.best_cover_sources ?? BEST_SOURCES.map(([k]) => k)
  const [chosen, setChosen] = useState<BestSource[] | null>(null)
  // Only the ones set up are offered (and asked for).
  const sources = (chosen ?? saved).filter((k) => usable.includes(k))
  const [confirming, setConfirming] = useState(false)
  const latest = jobs.data?.find((j) => j.kind === 'covers')
  const running = latest && (latest.status === 'queued' || latest.status === 'running')
  const { done = 0, total = 0 } = (latest?.progress ?? {}) as {
    done?: number
    total?: number
  }
  const stats = (latest?.stats ?? {}) as Record<string, number>
  return (
    <div className="space-y-2 pop-outline rounded-2xl border border-border bg-surface p-3 text-sm">
      {running ? (
        <div className="space-y-2" aria-live="polite">
          <p>
            Applying best matches…{' '}
            <span className="tabular-nums text-muted">
              {done} / {total || '?'}
            </span>
          </p>
          <div className="h-1.5 overflow-hidden rounded-full bg-surface-2">
            <div className="h-full rounded-full bg-accent transition-[width]" style={{ width: `${total ? (done / total) * 100 : 5}%` }} />
          </div>
          <ArtworkJobStop job={latest} />
        </div>
      ) : confirming ? (
        <div className="space-y-2">
          <p>
            Look for a cover for {count === 1 ? 'the album' : `all ${formatCount(count)} albums`} {ticked.length ? 'ticked' : 'listed'} that
            is {BEST_RULE}, and save the biggest{upgrade ? ' where it’s bigger than the one there' : ''}? Albums without one
            {upgrade ? ' (or with a cover as big already)' : ''} are left alone. It takes a few seconds an album.
          </p>
          <fieldset className="space-y-1">
            <legend className="mb-1 text-xs font-medium text-muted">Look on</legend>
            {offered.map(([key, label]) => (
              <label key={key} className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={sources.includes(key)}
                  onChange={(e) =>
                    setChosen(
                      e.target.checked
                        ? offered.map(([k]) => k).filter((k) => k === key || sources.includes(k))
                        : sources.filter((k) => k !== key),
                    )
                  }
                  className="accent-[var(--color-accent)]"
                />
                {label}
              </label>
            ))}
          </fieldset>
          <div className="flex gap-2">
            <Button
              variant="primary"
              busy={start.isPending}
              disabled={sources.length === 0}
              onClick={() => {
                // Remembered (on the account), and used by "Apply best match" on one album too.
                // Ones not set up now keep their saved choice, for when they are.
                const keep = BEST_SOURCES.map(([k]) => k).filter((k) => (usable.includes(k) ? sources.includes(k) : saved.includes(k)))
                if (chosen && keep.join() !== saved.join()) savePreferences.mutate({ best_cover_sources: keep })
                start.mutate(
                  { show, q: q || undefined, low_px: lowPx, sources, item_keys: ticked.length ? ticked : null },
                  {
                    onSettled: () => setConfirming(false),
                    onSuccess: onStarted,
                  },
                )
              }}
            >
              Apply to {formatCount(count)}
            </Button>
            <Button variant="ghost" onClick={() => setConfirming(false)}>
              Cancel
            </Button>
          </div>
        </div>
      ) : (
        <>
          <Button variant="secondary" onClick={() => setConfirming(true)} className="w-full">
            {ticked.length
              ? `Apply best match to ${formatCount(ticked.length)} ticked`
              : upgrade
                ? 'Upgrade to the biggest found'
                : 'Apply best matches'}
          </Button>
          {latest?.status === 'succeeded' && (
            <p className="text-xs text-muted">
              Last run: {stats.applied ?? 0} applied
              {stats.not_found ? `, ${stats.not_found} without a match` : ''}
              {stats.already ? `, ${stats.already} already as big` : ''}
              {stats.failed ? `, ${stats.failed} failed` : ''}.
            </p>
          )}
          {latest?.status === 'failed' && (
            <p className={`text-xs ${latest.stop_requested ? 'text-muted' : 'text-danger'}`}>
              {latest.stop_requested ? `Last run: ${latest.error}` : `Last run failed: ${latest.error}`}
            </p>
          )}
        </>
      )}
      {start.isError && <Notice tone="error">{errorMessage(start.error)}</Notice>}
    </div>
  )
}

function CoverGrid({
  libraryId,
  album,
  source,
  sourceName: named,
  query = '',
  tile = 'size-44',
  selected,
  onChoose,
}: {
  libraryId: number
  album: AlbumCover
  source: CoverSource
  /** What the tab is called (a plugin's name). */
  sourceName?: string
  query?: string
  /** The covers' size in the row (the web search's are smaller, under its search box). */
  tile?: string
  selected: string | null
  onChoose: (token: string) => void
}) {
  const found = useCoverCandidates(libraryId, album.item_key, source, query)
  if (found.isPending)
    return (
      <div className="flex h-full flex-col items-center justify-center gap-3 text-sm text-muted">
        <Spinner large />
        <p>
          {source === 'search'
            ? 'Searching the web…'
            : source === 'servers'
              ? 'Asking paired servers…'
              : `Looking on ${source === 'coverartarchive' ? 'the Cover Art Archive' : (named ?? sourceName(source))}…`}
        </p>
      </div>
    )
  if (found.isError) return <Notice tone="error">{errorMessage(found.error)}</Notice>
  const { candidates, note } = found.data
  return (
    <div className="flex min-h-0 flex-1 flex-col gap-2">
      {note && <p className="text-xs text-muted">{note}</p>}
      {candidates.length === 0 ? (
        <p className="text-sm text-muted">None found here.</p>
      ) : (
        <ResultStrip label="Covers found">
          {candidates.map((c) => {
            const dims = size(c.width, c.height) ?? (c.up_to ? `up to ${c.up_to} px` : null)
            return (
              <li key={c.token} className="shrink-0">
                <button
                  type="button"
                  onClick={() => onChoose(c.token)}
                  aria-pressed={selected === c.token}
                  className={`block rounded-lg border-2 p-1 text-left ${selected === c.token ? 'border-accent' : 'border-transparent hover:border-border'}`}
                >
                  <div className={`${tile} overflow-hidden rounded bg-surface-2`}>
                    <img src={c.thumb} alt="" loading="lazy" className="size-full object-cover" />
                  </div>
                  <span className="mt-1 block max-w-44 truncate text-xs" title={c.label ?? undefined}>
                    {c.label ?? 'Cover'}
                  </span>
                  {dims && <span className={`block text-[11px] tabular-nums ${sizeTone(c.width, c.height)}`}>{dims}</span>}
                </button>
              </li>
            )
          })}
        </ResultStrip>
      )}
    </div>
  )
}

function WebSearch({
  libraryId,
  album,
  selected,
  onChoose,
}: {
  libraryId: number
  album: AlbumCover
  selected: string | null
  onChoose: (token: string) => void
}) {
  const start = `${album.artist ?? ''} ${album.title} album cover`.trim()
  const [text, setText] = useState(start)
  const [query, setQuery] = useState(start)
  return (
    <div className="flex min-h-0 flex-1 flex-col gap-2">
      <form
        className="flex gap-2"
        role="search"
        onSubmit={(e) => {
          e.preventDefault()
          if (text.trim()) setQuery(text.trim())
        }}
      >
        <input
          aria-label="Search the web for a cover"
          value={text}
          onChange={(e) => setText(e.target.value)}
          className={`w-full ${fieldFrame} px-3 py-1.5 text-sm`}
        />
        <Button type="submit" variant="secondary" size="sm" disabled={!text.trim()} className="shrink-0">
          Search
        </Button>
      </form>
      <CoverGrid
        libraryId={libraryId}
        album={album}
        source="search"
        query={query === start ? '' : query}
        tile="size-32"
        selected={selected}
        onChoose={onChoose}
      />
    </div>
  )
}

function CoverUpload({ libraryId, onUploaded }: { libraryId: number; onUploaded: (id: string) => void }) {
  const upload = useUploadImage(libraryId)
  return (
    <div className="min-h-0 flex-1 space-y-3 overflow-y-auto">
      <FilePicker
        accept="image/png,image/jpeg,image/webp,image/gif"
        label="An image file"
        hint="PNG, JPEG, WebP, or GIF, up to 15 MB."
        onFile={(file) => upload.mutate(file, { onSuccess: (r) => onUploaded(r.upload_id) })}
      />
      {upload.isPending && <Spinner small />}
      {upload.isError && <Notice tone="error">{errorMessage(upload.error)}</Notice>}
    </div>
  )
}
