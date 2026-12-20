import { usePlayMode } from '../player/mode'
import { useDeferredValue, useState } from 'react'
import { AlbumViewSwitch } from '../components/AlbumFlow'
import { ALBUM_VIEWS, PLAY_VIEWS, useStageWide, type AlbumView as AlbumsShownAs } from '../albumViews'
import { Select } from '../components/Select'
import { Navigate, useSearchParams } from 'react-router'
import { useLibraryAlbums, type AlbumSort, type ArtistSort, type TagKind } from '../api/library'
import { useLibrary } from '../components/useLibrary'
import { Segmented } from '../components/Segmented'
import { Chip } from '../components/ui'
import { fieldClass } from '../components/looks'
import { formatCount } from '../format'
import { useCoverSize } from '../coverSize'
import { useStoredChoice } from '../storedChoice'
import { CoverSizeSwitch } from '../components/CoverSizeSwitch'
import { AlbumFlowView, AlbumGrid, TagFilter, ArtistGrid } from './library/grids'
import { FILTER_KINDS, TAG_KIND_KEYS } from './library/shared'

export { ArtistPage } from './library/ArtistPage'
export { AlbumPage } from './library/AlbumPage'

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
