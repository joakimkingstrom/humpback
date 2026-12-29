import { keepPreviousData, useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { api, postRaw, unwrap, type Schemas } from './client'
import { libraryKeys } from './library'
import { isPluginTab, pluginPictures, type PluginTab } from './plugins'

export type ArtworkStatus = Schemas['ArtworkStatusIn']['status']
export type CandidateSource = 'fanart' | 'search' | PluginTab
export type SourceSpec = Schemas['SourceSpec']
export type Transform = Schemas['Transform']

/** A round picture to be: made from a source (`id`: fanart.tv's, `file`: the upload, for the
 * header to have the same logo), one made before, or unlocked (the library's own again). */
export type RoundPick = { source: SourceSpec; id?: string | null; file?: File } | { version: number } | { unlock: true }

const PAGE = 60

export const artworkKeys = {
  all: (libraryId: number) => ['servers', libraryId, 'artwork'] as const,
  artists: (libraryId: number, q: string, status: ArtworkStatus | null, sort: ArtistSort = 'name') =>
    ['servers', libraryId, 'artwork', 'artists', { q, status, sort }] as const,
  artist: (libraryId: number, key: number) => ['servers', libraryId, 'artwork', 'artist', key] as const,
  candidates: (libraryId: number, key: number, source: CandidateSource) =>
    ['servers', libraryId, 'artwork', 'candidates', key, source] as const,
  fonts: ['artwork', 'fonts'] as const,
  fanartKey: ['admin', 'fanart'] as const,
}

export type ArtistSort = 'name' | 'added' | 'changed'

export function useArtworkArtists(libraryId: number, q: string, status: ArtworkStatus | null, sort: ArtistSort = 'name') {
  return useInfiniteQuery({
    queryKey: artworkKeys.artists(libraryId, q, status, sort),
    initialPageParam: 0,
    queryFn: ({ pageParam }) =>
      unwrap(
        api.GET('/api/libraries/{library_id}/artwork/artists', {
          params: {
            path: { library_id: libraryId },
            query: { offset: pageParam, limit: PAGE, sort, ...(q ? { q } : {}), ...(status ? { status } : {}) },
          },
        }),
      ),
    getNextPageParam: (last, pages) => {
      const loaded = pages.reduce((n, p) => n + p.items.length, 0)
      return loaded < last.total ? loaded : undefined
    },
    placeholderData: keepPreviousData,
  })
}

/** One artist and their artwork: for changing their picture from their own page. */
export function useArtworkArtist(libraryId: number, key: number) {
  return useQuery({
    queryKey: artworkKeys.artist(libraryId, key),
    queryFn: () =>
      unwrap(
        api.GET('/api/libraries/{library_id}/artwork/artists/{item_key}', {
          params: { path: { library_id: libraryId, item_key: key } },
        }),
      ),
  })
}

export function useCandidates(libraryId: number, key: number, source: CandidateSource, enabled: boolean) {
  return useQuery({
    queryKey: artworkKeys.candidates(libraryId, key, source),
    enabled,
    staleTime: 10 * 60_000,
    queryFn: () =>
      isPluginTab(source)
        ? pluginPictures(libraryId, source, { artist: key })
        : unwrap(
            api.GET('/api/libraries/{library_id}/artwork/artists/{item_key}/candidates', {
              params: { path: { library_id: libraryId, item_key: key }, query: { source } },
            }),
          ),
  })
}

export function useFonts() {
  return useQuery({ queryKey: artworkKeys.fonts, queryFn: () => unwrap(api.GET('/api/artwork/fonts')), staleTime: Infinity })
}

export type FontGroupName = Schemas['FontIn']['group']

/** Admin: change which Google Fonts the text logo offers. */
export function useEditFonts() {
  const qc = useQueryClient()
  const onSuccess = (data: Schemas['FontGroup'][]) => {
    qc.setQueryData(artworkKeys.fonts, data)
    // The catalogue marks what's offered: look again.
    void qc.invalidateQueries({ queryKey: ['admin', 'font-catalogue'] })
  }
  const add = useMutation({
    mutationFn: (name: string) => unwrap(api.POST('/api/admin/fonts', { body: { name } })),
    onSuccess,
  })
  const remove = useMutation({
    mutationFn: (name: string) => unwrap(api.DELETE('/api/admin/fonts/{name}', { params: { path: { name } } })),
    onSuccess,
  })
  const reset = useMutation({ mutationFn: () => unwrap(api.DELETE('/api/admin/fonts')), onSuccess })
  return { add, remove, reset }
}

/** Google Fonts to choose from (admins): most used first, filtered by name and group. */
export function useFontCatalogue(q: string, group: FontGroupName | null, limit: number) {
  return useQuery({
    queryKey: ['admin', 'font-catalogue', q, group, limit],
    queryFn: () =>
      unwrap(
        api.GET('/api/admin/fonts/catalogue', {
          params: { query: { q: q || undefined, group: group ?? undefined, limit } },
        }),
      ),
    placeholderData: keepPreviousData,
    staleTime: 60_000,
  })
}

/** A line of text in a font, as an image (dark ink; the .font-preview class lightens it in
 * the dark theme). */
export function fontPreviewUrl(family: string, text?: string) {
  const params = new URLSearchParams({ family })
  if (text?.trim()) params.set('text', text.trim().slice(0, 40))
  return `/api/artwork/fonts/preview.png?${params}`
}

export function useSetArtworkStatus(libraryId: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ key, status }: { key: number; status: ArtworkStatus }) =>
      unwrap(
        api.PUT('/api/libraries/{library_id}/artwork/artists/{item_key}/status', {
          params: { path: { library_id: libraryId, item_key: key } },
          body: { status },
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: artworkKeys.all(libraryId) }),
  })
}

/** Mark every "To do" artist as done or custom. */
export function useBulkArtworkStatus(libraryId: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (status: Schemas['ArtworkBulkStatusIn']['status']) =>
      unwrap(
        api.POST('/api/libraries/{library_id}/artwork/artists/bulk-status', {
          params: { path: { library_id: libraryId } },
          body: { status },
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: artworkKeys.all(libraryId) }),
  })
}

export function useUploadImage(libraryId: number) {
  return useMutation({
    mutationFn: (file: File) =>
      postRaw<Schemas['UploadOut']>(`/api/libraries/${libraryId}/artwork/uploads`, file, file.type || 'application/octet-stream'),
  })
}

export function useApplyArtwork(libraryId: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ key, source, transform }: { key: number; source: SourceSpec; transform: Transform }) =>
      unwrap(
        api.POST('/api/libraries/{library_id}/artwork/artists/{item_key}/apply', {
          params: { path: { library_id: libraryId, item_key: key } },
          body: { source, transform },
        }),
      ),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: artworkKeys.all(libraryId) })
      void qc.invalidateQueries({ queryKey: libraryKeys.library(libraryId) })
    },
  })
}

/**
 * A preview of the poster for the current source and settings, as an object URL.
 * Requests are debounced while sliders move, and stale ones are dropped.
 */
export function usePreview(libraryId: number, key: number, source: SourceSpec | null, transform: Transform) {
  const [state, setState] = useState<{ url: string | null; loading: boolean; error: string | null }>({
    url: null,
    loading: false,
    error: null,
  })
  const body = source ? JSON.stringify({ source, transform }) : null

  useEffect(() => {
    if (!body) return
    let cancelled = false
    let objectUrl: string | null = null
    const timer = window.setTimeout(async () => {
      setState((s) => ({ ...s, loading: true, error: null }))
      try {
        const res = await fetch(`/api/libraries/${libraryId}/artwork/artists/${key}/preview`, {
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
        setState({ url: objectUrl, loading: false, error: null })
      } catch (e) {
        if (!cancelled) setState({ url: null, loading: false, error: e instanceof Error ? e.message : 'Preview failed' })
      }
    }, 250)
    return () => {
      cancelled = true
      window.clearTimeout(timer)
      if (objectUrl) URL.revokeObjectURL(objectUrl)
    }
  }, [libraryId, key, body])

  return body ? state : { url: null, loading: false, error: null }
}

export function useFanartKey(enabled: boolean) {
  return useQuery({ queryKey: artworkKeys.fanartKey, enabled, queryFn: () => unwrap(api.GET('/api/admin/fanart')) })
}

export function useSetFanartKey() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (apiKey: string | null) => unwrap(api.PUT('/api/admin/fanart', { body: { api_key: apiKey } })),
    onSuccess: (data) => {
      qc.setQueryData(artworkKeys.fanartKey, data)
      void qc.invalidateQueries({ queryKey: ['servers'] })
    },
  })
}

export type ArtworkJob = Schemas['ArtworkJobOut']

/** Recent artwork jobs; polls while one is queued or running, and refreshes the list after. */
export function useArtworkJobs(libraryId: number, enabled = true) {
  const qc = useQueryClient()
  return useQuery({
    queryKey: [...artworkKeys.all(libraryId), 'jobs'],
    enabled,
    queryFn: async () => {
      const jobs = await unwrap(api.GET('/api/libraries/{library_id}/artwork/jobs', { params: { path: { library_id: libraryId } } }))
      const previous = qc.getQueryData<ArtworkJob[]>([...artworkKeys.all(libraryId), 'jobs'])
      const wasActive = previous?.some((j) => j.status === 'queued' || j.status === 'running')
      if (wasActive && !jobs.some((j) => j.status === 'queued' || j.status === 'running')) {
        void qc.invalidateQueries({ queryKey: [...artworkKeys.all(libraryId), 'artists'] })
        void qc.invalidateQueries({ queryKey: [...artworkKeys.all(libraryId), 'albums'] })
        void qc.invalidateQueries({ queryKey: libraryKeys.library(libraryId) })
      }
      return jobs
    },
    refetchInterval: (query) => (query.state.data?.some((j) => j.status === 'queued' || j.status === 'running') ? 2000 : false),
  })
}

export function useStartFanartJob(libraryId: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: Schemas['FanartJobIn']) =>
      unwrap(api.POST('/api/libraries/{library_id}/artwork/jobs/fanart', { params: { path: { library_id: libraryId } }, body })),
    onSuccess: () => qc.invalidateQueries({ queryKey: [...artworkKeys.all(libraryId), 'jobs'] }),
  })
}

/** Text logos of their names for many artists (one font and colour, or a random pick). */
export function useStartTextJob(libraryId: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: Schemas['TextJobIn']) =>
      unwrap(api.POST('/api/libraries/{library_id}/artwork/jobs/text', { params: { path: { library_id: libraryId } }, body })),
    onSuccess: () => qc.invalidateQueries({ queryKey: [...artworkKeys.all(libraryId), 'jobs'] }),
  })
}

export function useFolderSettings(libraryId: number) {
  return useQuery({
    queryKey: [...artworkKeys.all(libraryId), 'folder'],
    queryFn: () => unwrap(api.GET('/api/libraries/{library_id}/artwork/folder', { params: { path: { library_id: libraryId } } })),
    // The worker checks the mapping: look again until it has.
    refetchInterval: (query) => (query.state.data?.checking ? 1500 : false),
  })
}

export function useSetFolderSettings(libraryId: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: Schemas['FolderSettingsIn']) =>
      unwrap(api.PUT('/api/libraries/{library_id}/artwork/folder', { params: { path: { library_id: libraryId } }, body })),
    onSuccess: (data) => qc.setQueryData([...artworkKeys.all(libraryId), 'folder'], data),
  })
}

export function useStartExport(libraryId: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () => unwrap(api.POST('/api/libraries/{library_id}/artwork/jobs/export', { params: { path: { library_id: libraryId } } })),
    onSuccess: () => qc.invalidateQueries({ queryKey: [...artworkKeys.all(libraryId), 'jobs'] }),
  })
}

export function useUploadPack(libraryId: number) {
  return useMutation({
    mutationFn: (file: File) =>
      postRaw<Schemas['ImportPreviewOut']>(`/api/libraries/${libraryId}/artwork/imports`, file, 'application/zip'),
  })
}

export function useApplyPack(libraryId: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ importId, items }: { importId: string; items: Schemas['ImportItemIn'][] }) =>
      unwrap(
        api.POST('/api/libraries/{library_id}/artwork/imports/{import_id}/apply', {
          params: { path: { library_id: libraryId, import_id: importId } },
          body: { items },
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: [...artworkKeys.all(libraryId), 'jobs'] }),
  })
}

/** The round pictures made for an artist here, kept, newest first, and which it has now (null:
 * none locked). */
export function useRoundVersions(libraryId: number, key: number, enabled = true) {
  return useQuery({
    queryKey: [...artworkKeys.all(libraryId), 'versions', key],
    enabled,
    queryFn: () =>
      unwrap(
        api.GET('/api/libraries/{library_id}/artwork/artists/{item_key}/versions', {
          params: { path: { library_id: libraryId, item_key: key } },
        }),
      ),
  })
}

export const roundVersionUrl = (libraryId: number, key: number, id: number, small = true) =>
  `/api/libraries/${libraryId}/artwork/artists/${key}/versions/${id}${small ? '?small=true' : ''}`

/** Save what was picked for an artist's round picture. */
export function useSaveRound(libraryId: number, key: number) {
  const apply = useApplyArtwork(libraryId)
  const use = useUseRoundVersion(libraryId)
  const unlock = useUnlockArtist(libraryId)
  return useMutation({
    mutationFn: async ({ pick, transform }: { pick: RoundPick; transform: Transform }) => {
      if ('source' in pick) await apply.mutateAsync({ key, source: pick.source, transform })
      else if ('version' in pick) await use.mutateAsync({ key, id: pick.version })
      else await unlock.mutateAsync(key)
    },
  })
}

/** One of the artist's round pictures again, locked. */
export function useUseRoundVersion(libraryId: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ key, id }: { key: number; id: number }) =>
      unwrap(
        api.POST('/api/libraries/{library_id}/artwork/artists/{item_key}/versions/{version_id}/use', {
          params: { path: { library_id: libraryId, item_key: key, version_id: id } },
        }),
      ),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: artworkKeys.all(libraryId) })
      void qc.invalidateQueries({ queryKey: libraryKeys.library(libraryId) })
    },
  })
}

/** Unlock an artist's round picture: the library's is shown again. */
export function useUnlockArtist(libraryId: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (key: number) =>
      unwrap(
        api.DELETE('/api/libraries/{library_id}/artwork/artists/{item_key}/chosen', {
          params: { path: { library_id: libraryId, item_key: key } },
        }),
      ),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: artworkKeys.all(libraryId) })
      void qc.invalidateQueries({ queryKey: libraryKeys.library(libraryId) })
    },
  })
}

/** Pick an artist's round picture again, when it was picked by itself. */
export function usePickRoundAgain(libraryId: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (key: number) =>
      unwrap(
        api.POST('/api/libraries/{library_id}/artwork/artists/{item_key}/pick-again', {
          params: { path: { library_id: libraryId, item_key: key } },
        }),
      ),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: artworkKeys.all(libraryId) })
      void qc.invalidateQueries({ queryKey: libraryKeys.library(libraryId) })
    },
  })
}
