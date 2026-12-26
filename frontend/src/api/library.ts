import { keepPreviousData, useInfiniteQuery, useMutation, useQueries, useQuery, useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api, unwrap, type Schemas } from './client'
import { useLibraries } from './hooks'
import { localTimeZone } from './stats'

export type ArtistSort = 'title' | 'popularity' | 'plays' | 'rating' | 'added' | 'country'
export type AlbumSort = 'artist' | 'title' | 'newest' | 'oldest' | 'added' | 'rating' | 'plays' | 'popularity'
export type TagKind = 'genre' | 'mood' | 'style' | 'country'
export type TagSort = 'plays' | 'rating' | 'year' | 'name'

export const libraryKeys = {
  sync: (libraryId: number) => ['servers', libraryId, 'sync'] as const,
  library: (libraryId: number) => ['servers', libraryId, 'library'] as const,
  artists: (libraryId: number, q: string, sort: ArtistSort, tag: number | null) =>
    ['servers', libraryId, 'library', 'artists', { q, sort, tag }] as const,
  albums: (libraryId: number, q: string, sort: AlbumSort, tag: number | null, type: string | null) =>
    ['servers', libraryId, 'library', 'albums', { q, sort, tag, type }] as const,
  tags: (libraryId: number, kind: TagKind) => ['servers', libraryId, 'library', 'tags', kind] as const,
  tag: (libraryId: number, id: number, sort: TagSort) => ['servers', libraryId, 'library', 'tag', id, sort] as const,
  artist: (libraryId: number, key: number) => ['servers', libraryId, 'library', 'artist', key] as const,
  album: (libraryId: number, key: number) => ['servers', libraryId, 'library', 'album', key] as const,
}

/** Whether a Plex server is connected at all (Plex's own settings show only then). */
export function usePlexConnected() {
  return (useLibraries().data ?? []).some((s) => s.kind !== 'own')
}

/** The library the pages show: Humpback's own (a music folder). A Plex server that's still
 * connected is only there to bring things over from, and is never it. */
export function useActiveLibrary() {
  const servers = useLibraries()
  const active = (servers.data ?? []).find((s) => s.kind === 'own') ?? null
  return { servers, active }
}

/** The library's pictures, through the backend. */
export function imageUrl(libraryId: number, path: string | null | undefined, size = 256) {
  if (!path) return null
  const params = new URLSearchParams({ path, size: String(size) })
  return `/api/libraries/${libraryId}/image?${params}`
}

export function useSyncStatus(libraryId: number | null) {
  const qc = useQueryClient()
  return useQuery({
    queryKey: libraryKeys.sync(libraryId ?? 0),
    enabled: libraryId !== null,
    queryFn: async () => {
      const data = await unwrap(api.GET('/api/libraries/{library_id}/sync', { params: { path: { library_id: libraryId! } } }))
      // A sync just finished: library data may have changed.
      const previous = qc.getQueryData<Schemas['SyncStatusOut']>(libraryKeys.sync(libraryId!))
      if (previous?.active && !data.active) {
        void qc.invalidateQueries({ queryKey: libraryKeys.library(libraryId!) })
      }
      return data
    },
    // Poll quickly while a sync runs, slowly otherwise (scheduled syncs happen too).
    refetchInterval: (query) => (query.state.data?.active ? 2000 : 60_000),
  })
}

export function useStartSync(libraryId: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (kind: 'full' | 'incremental') =>
      unwrap(
        api.POST('/api/libraries/{library_id}/sync', {
          params: { path: { library_id: libraryId } },
          body: { kind },
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: libraryKeys.sync(libraryId) }),
  })
}

const PAGE = 60

export function useArtists(libraryId: number, q: string, sort: ArtistSort, tag: number | null) {
  return useInfiniteQuery({
    queryKey: libraryKeys.artists(libraryId, q, sort, tag),
    initialPageParam: 0,
    queryFn: ({ pageParam }) =>
      unwrap(
        api.GET('/api/libraries/{library_id}/library/artists', {
          params: {
            path: { library_id: libraryId },
            query: { q: q || undefined, sort, tag: tag ?? undefined, offset: pageParam, limit: PAGE },
          },
        }),
      ),
    getNextPageParam: (last) => (last.offset + last.items.length < last.total ? last.offset + last.items.length : undefined),
    placeholderData: keepPreviousData,
  })
}

/** Every album with its artist (Library → Albums), a page at a time, with how many of each
 * release type the other filters leave. */
export function useLibraryAlbums(libraryId: number, q: string, sort: AlbumSort, tag: number | null, type: string | null) {
  return useInfiniteQuery({
    queryKey: libraryKeys.albums(libraryId, q, sort, tag, type),
    initialPageParam: 0,
    staleTime: WINDOW_STALE,
    queryFn: ({ pageParam }) =>
      unwrap(
        api.GET('/api/libraries/{library_id}/library/albums', {
          params: {
            path: { library_id: libraryId },
            query: { q: q || undefined, sort, tag: tag ?? undefined, release_type: type ?? undefined, offset: pageParam, limit: PAGE },
          },
        }),
      ),
    getNextPageParam: (last) => (last.offset + last.items.length < last.total ? last.offset + last.items.length : undefined),
    placeholderData: keepPreviousData,
  })
}

/** Where each letter (by artist or title) or decade (newest or oldest) starts in Library → Albums,
 * for the same search, filters and sort: for jumping there. Empty for the other sorts. */
export function useAlbumIndex(libraryId: number, q: string, sort: AlbumSort, tag: number | null, type: string | null, enabled = true) {
  return useQuery({
    queryKey: [...libraryKeys.albums(libraryId, q, sort, tag, type), 'index'] as const,
    enabled,
    staleTime: 5 * 60_000,
    queryFn: () =>
      unwrap(
        api.GET('/api/libraries/{library_id}/library/albums/index', {
          params: {
            path: { library_id: libraryId },
            query: { q: q || undefined, sort, tag: tag ?? undefined, release_type: type ?? undefined },
          },
        }),
      ),
  })
}

type AlbumPage = Schemas['AlbumListPage']
type AlbumItem = AlbumPage['items'][number]

/** How long a page of albums is kept as fresh (the Stage and crate come back to it). */
const WINDOW_STALE = 60_000
/** After the albums in view stop moving for this long, the pages they're on are fetched (so
 * sweeping the slider across the library doesn't fetch every page it passes). */
const WINDOW_SETTLE = 120

/** The albums of Library → Albums for the Stage and the crate, by position: a list as long as
 * the library's albums, the ones on pages fetched so far filled in (the rest `null`). The first
 * page is the list's own (`first`); `initial` are positions to have the pages of right away
 * (where it was last left); `want(from, to)` is the positions now in view: their pages are
 * fetched once they've been in view for a moment. Pages are fetched by offset, so a far-off
 * position takes one request, not one for every page before it. */
export function useAlbumWindow(
  libraryId: number,
  q: string,
  sort: AlbumSort,
  tag: number | null,
  type: string | null,
  first: AlbumPage | undefined,
  initial: number[] = [],
) {
  const { items, want } = useWindow<AlbumItem>(
    libraryKeys.albums(libraryId, q, sort, tag, type),
    (offset) =>
      unwrap(
        api.GET('/api/libraries/{library_id}/library/albums', {
          params: {
            path: { library_id: libraryId },
            query: { q: q || undefined, sort, tag: tag ?? undefined, release_type: type ?? undefined, offset, limit: PAGE },
          },
        }),
      ),
    first,
    initial,
  )
  return { albums: items, want }
}

type ArtistListPage = Schemas['ArtistPage']
type ArtistItem = ArtistListPage['items'][number]

/** The artists of Library → Artists by position, as `useAlbumWindow` has the albums. */
export function useArtistWindow(libraryId: number, q: string, sort: ArtistSort, tag: number | null, first: ArtistListPage | undefined) {
  return useWindow<ArtistItem>(
    libraryKeys.artists(libraryId, q, sort, tag),
    (offset) =>
      unwrap(
        api.GET('/api/libraries/{library_id}/library/artists', {
          params: { path: { library_id: libraryId }, query: { q: q || undefined, sort, tag: tag ?? undefined, offset, limit: PAGE } },
        }),
      ),
    first,
  )
}

/** Where each letter starts in Library → Artists by name, for the same search and filter.
 * Empty for the other sorts. */
export function useArtistIndex(libraryId: number, q: string, sort: ArtistSort, tag: number | null, enabled = true) {
  return useQuery({
    queryKey: [...libraryKeys.artists(libraryId, q, sort, tag), 'index'] as const,
    enabled,
    staleTime: 5 * 60_000,
    queryFn: () =>
      unwrap(
        api.GET('/api/libraries/{library_id}/library/artists/index', {
          params: { path: { library_id: libraryId }, query: { q: q || undefined, sort, tag: tag ?? undefined } },
        }),
      ),
  })
}

type WindowPage<T> = { items: T[]; offset: number; total: number }

/** A list by position: as long as the whole list, the items on pages fetched so far filled
 * in (the rest `null`). See `useAlbumWindow`. */
function useWindow<T>(
  key: readonly unknown[],
  fetchPage: (offset: number) => Promise<WindowPage<T>>,
  first: WindowPage<T> | undefined,
  initial: number[] = [],
) {
  const [pages, setPages] = useState<number[]>(() => [...new Set(initial.map((i) => Math.floor(i / PAGE)))].filter((p) => p > 0))
  const timer = useRef<number | undefined>(undefined)
  const want = useCallback((from: number, to: number) => {
    const needed: number[] = []
    for (let p = Math.floor(Math.max(0, from) / PAGE); p <= Math.floor(Math.max(0, to) / PAGE); p++) if (p > 0) needed.push(p)
    window.clearTimeout(timer.current)
    timer.current = window.setTimeout(
      () => setPages((have) => (needed.every((p) => have.includes(p)) ? have : [...new Set([...have, ...needed])])),
      WINDOW_SETTLE,
    )
  }, [])
  useEffect(() => () => window.clearTimeout(timer.current), [])
  const total = first?.total ?? 0
  const results = useQueries({
    queries: pages.map((p) => ({
      queryKey: [...key, 'page', p] as const,
      staleTime: WINDOW_STALE,
      queryFn: () => fetchPage(p * PAGE),
    })),
  })
  const version = results.map((r) => r.dataUpdatedAt).join()
  const items = useMemo(() => {
    const out: (T | null)[] = new Array(total).fill(null)
    for (const page of [first, ...results.map((r) => r.data)])
      page?.items.forEach((item, i) => {
        if (page.offset + i < out.length) out[page.offset + i] = item
      })
    return out
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [first, version])
  return { items, want }
}

export function useTags(libraryId: number, kind: TagKind) {
  return useQuery({
    queryKey: libraryKeys.tags(libraryId, kind),
    queryFn: () =>
      unwrap(
        api.GET('/api/libraries/{library_id}/library/tags', {
          params: { path: { library_id: libraryId }, query: { kind, limit: 40 } },
        }),
      ),
    staleTime: 5 * 60_000,
  })
}

/** The artists before and after one, by name (stepping through artist pages). */
export function useArtistNeighbours(libraryId: number, key: number) {
  return useQuery({
    queryKey: [...libraryKeys.artist(libraryId, key), 'neighbours'],
    staleTime: 5 * 60_000,
    queryFn: () =>
      unwrap(
        api.GET('/api/libraries/{library_id}/library/artists/{item_key}/neighbours', {
          params: { path: { library_id: libraryId, item_key: key } },
        }),
      ),
  })
}

/** Ask again every few seconds while what's written about it (or an artist's years) is being looked up (ten times at most). */
function whileLooking(query: {
  state: { data?: { about_looking?: boolean; years_looking?: boolean }; dataUpdateCount: number }
}): number | false {
  const data = query.state.data
  return (data?.about_looking || data?.years_looking) && query.state.dataUpdateCount < 10 ? 3000 : false
}

/** (A key of 0 asks for nothing: for when there's none.) */
export function useArtist(libraryId: number, key: number) {
  return useQuery({ enabled: key > 0, ...artistQuery(libraryId, key), refetchInterval: whileLooking })
}

function artistQuery(libraryId: number, key: number) {
  return {
    queryKey: libraryKeys.artist(libraryId, key),
    queryFn: () =>
      unwrap(
        api.GET('/api/libraries/{library_id}/library/artists/{item_key}', {
          params: { path: { library_id: libraryId, item_key: key }, query: { tz: localTimeZone() } },
        }),
      ),
  }
}

/** Fetch the artists a step away ahead of time, so the arrows open their pages at once. */
export function useArtistsAhead(libraryId: number, keys: (number | undefined)[]) {
  const qc = useQueryClient()
  const wanted = keys.filter((k): k is number => !!k).join(',')
  useEffect(() => {
    for (const key of wanted ? wanted.split(',').map(Number) : [])
      void qc.prefetchQuery({ ...artistQuery(libraryId, key), staleTime: 60_000 })
  }, [qc, libraryId, wanted])
}

/** Artists in the library that sound like this one, by the sound analysis. */
export function useArtistSoundsLike(libraryId: number, key: number) {
  return useQuery({
    queryKey: [...libraryKeys.artist(libraryId, key), 'sounds-like'],
    queryFn: () =>
      unwrap(
        api.GET('/api/libraries/{library_id}/library/artists/{item_key}/sounds-like', {
          params: { path: { library_id: libraryId, item_key: key } },
        }),
      ),
    staleTime: 60 * 60_000,
  })
}

/** Every release of a song by the same artist (remasters, live, demos…), oldest first. */
export function useSongVersions(libraryId: number, key: number | null) {
  return useQuery({
    queryKey: [...libraryKeys.library(libraryId), 'versions', key],
    enabled: key !== null,
    queryFn: () =>
      unwrap(
        api.GET('/api/libraries/{library_id}/library/tracks/{item_key}/versions', {
          params: { path: { library_id: libraryId, item_key: key! } },
        }),
      ),
  })
}

/** A band's members, current ones first (asked again every few seconds while the worker looks
 * them up). */
export function useArtistMembers(libraryId: number, key: number) {
  return useQuery({
    queryKey: [...libraryKeys.library(libraryId), 'artist-members', key],
    queryFn: () =>
      unwrap(
        api.GET('/api/libraries/{library_id}/library/artists/{item_key}/members', {
          params: { path: { library_id: libraryId, item_key: key } },
        }),
      ),
    refetchInterval: (query) => (query.state.data?.status === 'looking' ? 4000 : false),
  })
}

/** The artist's covers, and their songs others covered, in the library (Cover songs). */
export function useArtistCovers(libraryId: number, key: number) {
  return useQuery({
    queryKey: [...libraryKeys.library(libraryId), 'artist-covers', key],
    queryFn: () =>
      unwrap(
        api.GET('/api/libraries/{library_id}/library/artists/{item_key}/covers', {
          params: { path: { library_id: libraryId, item_key: key } },
        }),
      ),
  })
}

/** Others' albums the artist is on: compilations, and songs crediting them as a guest. */
export function useArtistAppearsOn(libraryId: number, key: number) {
  return useQuery({
    queryKey: [...libraryKeys.library(libraryId), 'artist-appears-on', key],
    queryFn: () =>
      unwrap(
        api.GET('/api/libraries/{library_id}/library/artists/{item_key}/appears-on', {
          params: { path: { library_id: libraryId, item_key: key } },
        }),
      ),
  })
}

/** For a cover: the library's songs with its song's title by other artists, to choose its
 * original from. */
export function useCoverOriginals(libraryId: number, key: number, enabled = true) {
  return useQuery({
    queryKey: [...libraryKeys.library(libraryId), 'originals', key],
    enabled,
    queryFn: () =>
      unwrap(
        api.GET('/api/libraries/{library_id}/library/tracks/{item_key}/originals', {
          params: { path: { library_id: libraryId, item_key: key } },
        }),
      ),
  })
}

/** Admins: what a track is, by hand, for everyone: a cover after all (its original not in the
 * library), not a cover, or forgotten (Cover songs look it up again). */
export function useMarkCover(libraryId: number, key: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (mark: 'cover' | 'not' | 'forget') => {
      const params = { path: { library_id: libraryId, item_key: key } }
      return unwrap(
        mark === 'forget'
          ? api.DELETE('/api/libraries/{library_id}/library/tracks/{item_key}/original', { params })
          : api.PUT('/api/libraries/{library_id}/library/tracks/{item_key}/original', {
              params,
              body: { item_key: null, cover: mark === 'cover' },
            }),
      )
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: libraryKeys.library(libraryId) }),
  })
}

/** Choose a cover's original among them (admins), or none. */
export function useChooseOriginal(libraryId: number, key: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (itemKey: number | null) =>
      unwrap(
        api.PUT('/api/libraries/{library_id}/library/tracks/{item_key}/original', {
          params: { path: { library_id: libraryId, item_key: key } },
          body: { item_key: itemKey, cover: true },
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: libraryKeys.library(libraryId) }),
  })
}

/** Artists, albums and songs whose names contain the text (the header's search). */
/** (shared: friends' libraries too, or not; left out, as the person's preference says.
 * whole: all of this server's, not only what's in My library.) */
export function useLibrarySearch(libraryId: number | null, q: string, shared?: boolean, whole = false) {
  return useQuery({
    queryKey: ['servers', libraryId, 'library', 'search', q, shared, whole],
    enabled: libraryId !== null && q.length > 0,
    placeholderData: (previous) => previous,
    queryFn: () =>
      unwrap(
        api.GET('/api/libraries/{library_id}/library/search', {
          params: { path: { library_id: libraryId! }, query: { q, shared, whole: whole || undefined } },
        }),
      ),
  })
}

/** (A key of 0 asks for nothing: for when there's none.) */
export function useAlbum(libraryId: number, key: number) {
  return useQuery({
    enabled: key > 0,
    queryKey: libraryKeys.album(libraryId, key),
    queryFn: () =>
      unwrap(
        api.GET('/api/libraries/{library_id}/library/albums/{item_key}', {
          params: { path: { library_id: libraryId, item_key: key }, query: { tz: localTimeZone() } },
        }),
      ),
    refetchInterval: whileLooking,
  })
}

/** A genre's, style's or mood's page: its artists and albums, and related tags. */
export function useTag(libraryId: number, id: number, sort: TagSort) {
  return useQuery({
    queryKey: libraryKeys.tag(libraryId, id, sort),
    queryFn: () =>
      unwrap(
        api.GET('/api/libraries/{library_id}/library/tags/{tag_id}', {
          params: { path: { library_id: libraryId, tag_id: id }, query: { sort } },
        }),
      ),
    placeholderData: keepPreviousData,
  })
}

/** Albums' track lists (for the backs of the sleeves in the crate), asked for in batches of
 * up to 60 albums; kept for the session. */
export function useTracklists(libraryId: number, batches: number[][]) {
  return useQueries({
    queries: batches.map((albums) => ({
      queryKey: [...libraryKeys.library(libraryId), 'tracklists', albums] as const,
      queryFn: () =>
        unwrap(
          api.GET('/api/libraries/{library_id}/library/tracklists', { params: { path: { library_id: libraryId }, query: { albums } } }),
        ),
      staleTime: Infinity,
    })),
  })
}
