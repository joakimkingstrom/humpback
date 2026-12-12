import { useQueries } from '@tanstack/react-query'
import { useState } from 'react'
import { api, unwrap } from './client'
import type { components, operations } from './schema'

/** Play's Tracks page: every track, a page (of PAGE rows) at a time, as they scroll into view. */

export type TrackRow = components['schemas']['TrackRow']
export type TrackListPage = components['schemas']['TrackListPage']
export type TracksView = components['schemas']['TracksView']
/** A further sort (a shift-clicked header). */
export type SortKey = components['schemas']['TracksSortKey']
export type ColumnId = components['schemas']['TracksColumn']['id']
type Query = NonNullable<operations['list_tracks_api_libraries__library_id__library_tracks_get']['parameters']['query']>
export type TrackSort = NonNullable<Query['sort']>

export const PAGE = 100

/** What the list is narrowed to (all optional). */
export type TrackFilters = {
  q?: string
  tag?: number[]
  year_from?: number
  year_to?: number
  rating?: number
  played?: 'yes' | 'no'
  added_days?: number
  format?: string
  /** With lyrics (any words), synced (by the line or the word), by the word, or without. */
  lyrics?: 'yes' | 'synced' | 'word' | 'no'
  /** Only covers, no covers, or the originals of the library's covers. */
  covers?: 'only' | 'none' | 'originals'
}

function fetchTracks(libraryId: number, query: Query) {
  return unwrap(api.GET('/api/libraries/{library_id}/library/tracks', { params: { path: { library_id: libraryId }, query } }))
}

const trackKeys = {
  all: (libraryId: number) => ['servers', libraryId, 'library', 'tracks'] as const,
}

/** The pages with these rows in them (and always the first: it has the total and the file
 * types), keyed by page number. */
export function useTrackPages(
  libraryId: number,
  filters: TrackFilters,
  sort: TrackSort,
  desc: boolean,
  further: SortKey[],
  pages: number[],
) {
  const wanted = [...new Set([0, ...pages])]
  const then = further.map((k) => (k.desc ? `${k.sort}:desc` : k.sort))
  const results = useQueries({
    queries: wanted.map((page) => ({
      queryKey: [...trackKeys.all(libraryId), filters, sort, desc, then, page],
      queryFn: () => fetchTracks(libraryId, { ...filters, sort, desc, then, offset: page * PAGE, limit: PAGE }),
      staleTime: 60_000,
    })),
  })
  const loaded = new Map<number, TrackListPage>()
  wanted.forEach((page, i) => {
    const data = results[i].data
    if (data) loaded.set(page, data)
  })
  const first = results[0]
  // A new sort or filter on its way: the list as it was shows meanwhile (useQueries keeps no
  // previous data of its own), and says it's reloading.
  const [shown, setShown] = useState<{ pages: Map<number, TrackListPage>; first: TrackListPage } | null>(null)
  if (first.data && shown?.first !== first.data) setShown({ pages: loaded, first: first.data })
  if (!first.data && first.isPending && shown) {
    return { pages: shown.pages, first: shown.first, isPending: false, reloading: true, error: first.error }
  }
  return { pages: loaded, first: first.data, isPending: first.isPending, reloading: false, error: first.error }
}

/** The versions of the songs opened in the table (live, demo, remastered…), each without the
 * one listed: by the listed one's key. */
export function useTrackVersions(
  libraryId: number,
  ratingKeys: number[],
  filters: TrackFilters,
): { rows: Map<number, TrackRow[]>; loading: Set<number> } {
  const results = useQueries({
    queries: ratingKeys.map((key) => ({
      // (Under the list's filters: the ones its count counted.)
      queryKey: [...trackKeys.all(libraryId), 'versions', key, filters],
      queryFn: () => fetchTracks(libraryId, { ...filters, versions_of: key, limit: 200 }),
      staleTime: 60_000,
    })),
  })
  const out = new Map<number, TrackRow[]>()
  const loading = new Set<number>()
  ratingKeys.forEach((key, i) => {
    const page = results[i]?.data
    if (page)
      out.set(
        key,
        page.items.filter((t) => t.rating_key !== key),
      )
    else if (results[i]?.isPending) loading.add(key)
  })
  return { rows: out, loading }
}
