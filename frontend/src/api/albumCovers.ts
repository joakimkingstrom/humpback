import { keepPreviousData, useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { api, unwrap, type Schemas } from './client'
import type { paths } from './schema'
import type { SourceSpec } from './artwork'
import { isPluginTab, pluginPictures, type PluginTab } from './plugins'

export type AlbumCover = Schemas['AlbumCoverOut']
// The list's filter, as the API defines it (`show`).
export type CoverFilter = NonNullable<
  NonNullable<paths['/api/libraries/{library_id}/artwork/albums']['get']['parameters']['query']>['show']
>
// Low resolution: under this many pixels on the shorter side.
export type LowPx = 600 | 1000 | 1500
export type CoverSort = 'name' | 'added' | 'changed' | 'smallest'
export type CoverSource = 'coverartarchive' | 'deezer' | 'itunes' | 'tidal' | 'fanart' | 'search' | 'servers' | PluginTab

const keys = {
  all: (libraryId: number) => ['servers', libraryId, 'artwork', 'albums'] as const,
  list: (libraryId: number, show: CoverFilter, q: string, lowPx: LowPx, sort: CoverSort | null) =>
    ['servers', libraryId, 'artwork', 'albums', 'list', { show, q, lowPx, sort }] as const,
  candidates: (libraryId: number, key: number, source: CoverSource, q: string) =>
    ['servers', libraryId, 'artwork', 'albums', 'candidates', key, source, q] as const,
  tidal: ['admin', 'tidal'] as const,
}

/** One album and its cover (owners), as the list has it: to change it from the album's page. */
export function useAlbumCover(libraryId: number, key: number, enabled = true) {
  return useQuery({
    queryKey: [...keys.all(libraryId), 'one', key],
    enabled,
    queryFn: () =>
      unwrap(
        api.GET('/api/libraries/{library_id}/artwork/albums/{item_key}', {
          params: { path: { library_id: libraryId, item_key: key } },
        }),
      ),
  })
}

/** Albums and their covers: by default the ones most in need of a better cover. */
export function useAlbumCovers(libraryId: number, show: CoverFilter, q: string, lowPx: LowPx = 600, sort: CoverSort | null = null) {
  return useInfiniteQuery({
    queryKey: keys.list(libraryId, show, q, lowPx, sort),
    initialPageParam: 0,
    placeholderData: keepPreviousData,
    queryFn: ({ pageParam }) =>
      unwrap(
        api.GET('/api/libraries/{library_id}/artwork/albums', {
          params: {
            path: { library_id: libraryId },
            query: { show, q: q || undefined, low_px: lowPx, sort: sort ?? undefined, offset: pageParam, limit: 60 },
          },
        }),
      ),
    getNextPageParam: (last, pages) => {
      const loaded = pages.reduce((n, p) => n + p.items.length, 0)
      return loaded < last.total ? loaded : undefined
    },
    // Covers still being measured: look again in a bit.
    refetchInterval: (query) => ((query.state.data?.pages[0]?.counts.unchecked ?? 0) > 0 ? 15_000 : false),
  })
}

/** The sources usable here (Tidal and fanart.tv once set up, web search while it answers). */
export function useCoverSources(libraryId: number) {
  return useQuery({
    queryKey: [...keys.all(libraryId), 'sources'],
    staleTime: 5 * 60_000,
    queryFn: () => unwrap(api.GET('/api/libraries/{library_id}/artwork/albums/sources', { params: { path: { library_id: libraryId } } })),
  })
}

export function useCoverCandidates(libraryId: number, key: number, source: CoverSource, q = '') {
  return useQuery({
    queryKey: keys.candidates(libraryId, key, source, q),
    staleTime: 10 * 60_000,
    queryFn: () =>
      isPluginTab(source)
        ? pluginPictures(libraryId, source, { album: key })
        : unwrap(
            api.GET('/api/libraries/{library_id}/artwork/albums/{item_key}/candidates', {
              params: { path: { library_id: libraryId, item_key: key }, query: { source, q: q || undefined } },
            }),
          ),
  })
}

type Preview = { url: string | null; width: number | null; height: number | null; loading: boolean; error: string | null }
const EMPTY: Preview = { url: null, width: null, height: null, loading: false, error: null }

/** The cover as it would be saved, with its size. */
export function useCoverPreview(libraryId: number, key: number, source: SourceSpec | null, square: boolean) {
  const [state, setState] = useState<Preview>(EMPTY)
  const body = source ? JSON.stringify({ source, square }) : null
  useEffect(() => {
    if (!body) return
    let cancelled = false
    let objectUrl: string | null = null
    const timer = window.setTimeout(async () => {
      setState((s) => ({ ...s, loading: true, error: null }))
      try {
        const res = await fetch(`/api/libraries/${libraryId}/artwork/albums/${key}/preview`, {
          method: 'POST',
          credentials: 'same-origin',
          headers: { 'content-type': 'application/json', 'X-Humpback': '1' },
          body,
        })
        if (!res.ok) {
          const detail = await res.json().catch(() => null)
          throw new Error(typeof detail?.detail === 'string' ? detail.detail : `Preview failed (${res.status})`)
        }
        const blob = await res.blob()
        if (cancelled) return
        objectUrl = URL.createObjectURL(blob)
        const size = (name: string) => Number(res.headers.get(name)) || null
        setState({ url: objectUrl, width: size('x-image-width'), height: size('x-image-height'), loading: false, error: null })
      } catch (e) {
        if (!cancelled) setState({ ...EMPTY, error: e instanceof Error ? e.message : 'Preview failed' })
      }
    }, 150)
    return () => {
      cancelled = true
      window.clearTimeout(timer)
      if (objectUrl) URL.revokeObjectURL(objectUrl)
    }
  }, [libraryId, key, body])
  return body ? state : EMPTY
}

export function useApplyCover(libraryId: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ key, source, square }: { key: number; source: SourceSpec; square: boolean }) =>
      unwrap(
        api.POST('/api/libraries/{library_id}/artwork/albums/{item_key}/apply', {
          params: { path: { library_id: libraryId, item_key: key } },
          body: { source, square },
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.all(libraryId) }),
  })
}

export type BestOutcome = Schemas['AlbumBestOut']
export type BestSource = NonNullable<Schemas['BestCoversJobIn']['sources']>[number]

/** The best match (this very album, at least 1000 × 1000) found and saved. */
export function useApplyBest(libraryId: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (key: number) =>
      unwrap(
        api.POST('/api/libraries/{library_id}/artwork/albums/{item_key}/best', {
          params: { path: { library_id: libraryId, item_key: key } },
        }),
      ),
    onSuccess: (out) => {
      if (out.outcome === 'applied') void qc.invalidateQueries({ queryKey: keys.all(libraryId) })
    },
  })
}

/** The best match for every album the list shows (a background artwork job). */
export function useStartBestCovers(libraryId: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: Schemas['BestCoversJobIn']) =>
      unwrap(api.POST('/api/libraries/{library_id}/artwork/albums/best', { params: { path: { library_id: libraryId } }, body })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['servers', libraryId, 'artwork', 'jobs'] }),
  })
}

export function useKeepCover(libraryId: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ key, kept }: { key: number; kept: boolean }) =>
      unwrap(
        api.PUT('/api/libraries/{library_id}/artwork/albums/{item_key}/keep', {
          params: { path: { library_id: libraryId, item_key: key } },
          body: { kept },
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.all(libraryId) }),
  })
}

export function useTidal(enabled: boolean) {
  return useQuery({ queryKey: keys.tidal, enabled, queryFn: () => unwrap(api.GET('/api/admin/tidal')) })
}

export function useSetTidal() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: Schemas['TidalIn']) => unwrap(api.PUT('/api/admin/tidal', { body })),
    onSuccess: (data) => qc.setQueryData(keys.tidal, data),
  })
}
