import { keepPreviousData, useQueries } from '@tanstack/react-query'
import { api, unwrap } from './client'
import type { components, operations } from './schema'

/** Play's Tracks page: every track, a page (of PAGE rows) at a time, as they scroll into view. */

export type TrackRow = components['schemas']['TrackRow']
export type TrackListPage = components['schemas']['TrackListPage']
export type TracksView = components['schemas']['TracksView']
export type ColumnId = components['schemas']['TracksColumn']['id']
type Query = NonNullable<operations['list_tracks_api_servers__server_id__library_tracks_get']['parameters']['query']>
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
}

function fetchTracks(serverId: number, query: Query) {
  return unwrap(api.GET('/api/servers/{server_id}/library/tracks', { params: { path: { server_id: serverId }, query } }))
}

const trackKeys = {
  all: (serverId: number) => ['servers', serverId, 'library', 'tracks'] as const,
}

/** The pages with these rows in them (and always the first: it has the total and the file
 * types), keyed by page number. */
export function useTrackPages(serverId: number, filters: TrackFilters, sort: TrackSort, desc: boolean, pages: number[]) {
  const wanted = [...new Set([0, ...pages])]
  const results = useQueries({
    queries: wanted.map((page) => ({
      queryKey: [...trackKeys.all(serverId), filters, sort, desc, page],
      queryFn: () => fetchTracks(serverId, { ...filters, sort, desc, offset: page * PAGE, limit: PAGE }),
      staleTime: 60_000,
      // (The first page stays while a new sort or filter loads: the total doesn't jump to 0.)
      placeholderData: page === 0 ? keepPreviousData : undefined,
    })),
  })
  const loaded = new Map<number, TrackListPage>()
  wanted.forEach((page, i) => {
    const data = results[i].data
    if (data) loaded.set(page, data)
  })
  const first = results[0]
  return { pages: loaded, first: first.data, isPending: first.isPending, error: first.error }
}

/** The versions of the songs opened in the table (live, demo, remastered…), each without the
 * one listed: by the listed one's key. */
export function useTrackVersions(serverId: number, ratingKeys: number[]): Map<number, TrackRow[]> {
  const results = useQueries({
    queries: ratingKeys.map((key) => ({
      queryKey: [...trackKeys.all(serverId), 'versions', key],
      queryFn: () => fetchTracks(serverId, { versions_of: key, limit: 200 }),
      staleTime: 60_000,
    })),
  })
  const out = new Map<number, TrackRow[]>()
  ratingKeys.forEach((key, i) => {
    const page = results[i]?.data
    if (page) out.set(key, page.items.filter((t) => t.rating_key !== key))
  })
  return out
}

