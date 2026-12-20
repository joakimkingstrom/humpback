import { menuProps } from '../../player/quickMenu'
import { useArtistsWithGigs } from '../../api/live'
import { GigMarker } from '../../components/GigMarker'
import { VideoCover } from '../../components/VideoCover'
import { Fragment, useEffect, useMemo, useRef, type ReactNode } from 'react'
import { AlbumFlow } from '../../components/AlbumFlow'
import { savedIndex } from '../../flowSpots'
import { type FlowMode } from '../../albumViews'
import { Link } from 'react-router'
import { errorMessage, type Schemas } from '../../api/client'
import {
  useAlbumIndex,
  useAlbumWindow,
  useArtistIndex,
  useArtistWindow,
  useArtists,
  useLibraryAlbums,
  useTags,
  type AlbumSort,
  type ArtistSort,
  type TagKind,
} from '../../api/library'
import { Artwork } from '../../components/library'
import { RateStars } from '../../components/RateStars'
import { Chip, Notice, Spinner } from '../../components/ui'
import { formatCount } from '../../format'
import { countryFlag, countryName } from '../../places'
import { COVER_PIXELS, type CoverSize } from '../../coverSize'
import { nothing, FILTER_KINDS, ARTIST_GRIDS } from './shared'
import { WindowGrid } from './WindowGrid'

export function AlbumFlowView({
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

export function AlbumGrid({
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

/** Under the search: genres, styles, or moods (`start`, the switch for `kind`), the ones to
 * filter by as chips, and the cover size and sort on the right (`end`). The switch and the chips
 * are left out on narrow windows. */
export function TagFilter({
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

export function ArtistGrid({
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
