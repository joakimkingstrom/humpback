import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, unwrap, type Schemas } from './client'

export type MusicRequest = Schemas['RequestOut']
export type MusicPermission = Schemas['MusicPermission']
export type RequestSearchResult = Schemas['SearchResultOut']

const keys = {
  me: ['requests', 'me'] as const,
  all: (which: string) => ['requests', 'all', which] as const,
  permissions: ['admin', 'music-permissions'] as const,
}

/** What you may do (request, add, or nothing), what you've added this period, your requests. */
export function useMyRequests() {
  return useQuery({ queryKey: keys.me, queryFn: () => unwrap(api.GET('/api/requests/me')), staleTime: 60_000 })
}

/** Ask for an album or artist (added straight away for someone who may add it). */
export function useAskForMusic() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: Schemas['RequestIn']) => unwrap(api.POST('/api/requests', { body })),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['requests'] })
      qc.invalidateQueries({ queryKey: ['lidarr'] })
    },
  })
}

export function useCancelRequest() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (id: number) => unwrap(api.DELETE('/api/requests/{request_id}', { params: { path: { request_id: id } } })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['requests'] }),
  })
}

/** Albums and artists to ask for. */
export function useRequestSearch(q: string) {
  return useQuery({
    queryKey: ['requests', 'search', q] as const,
    queryFn: () => unwrap(api.GET('/api/requests/search', { params: { query: { q } } })),
    enabled: q.trim().length >= 2,
    placeholderData: keepPreviousData,
    staleTime: 10 * 60_000,
  })
}

/** Admins: the requests waiting, or those decided. */
export function useAllRequests(which: 'waiting' | 'decided', enabled: boolean) {
  return useQuery({
    queryKey: keys.all(which),
    queryFn: () => unwrap(api.GET('/api/requests', { params: { query: { which } } })),
    enabled,
  })
}

export function useDecideRequest() {
  const qc = useQueryClient()
  const done = () => {
    qc.invalidateQueries({ queryKey: ['requests'] })
    qc.invalidateQueries({ queryKey: ['notifications'] })
  }
  return {
    approve: useMutation({
      mutationFn: ({ id, monitor }: { id: number; monitor?: Schemas['ApproveIn']['monitor'] }) =>
        unwrap(api.POST('/api/requests/{request_id}/approve', { params: { path: { request_id: id } }, body: { monitor: monitor ?? 'future' } })),
      onSuccess: done,
    }),
    decline: useMutation({
      mutationFn: ({ id, reason }: { id: number; reason: string }) =>
        unwrap(api.POST('/api/requests/{request_id}/decline', { params: { path: { request_id: id } }, body: { reason } })),
      onSuccess: done,
    }),
  }
}

/** Admins: the default permission and each person's own. */
export function useMusicPermissions(enabled: boolean) {
  return useQuery({ queryKey: keys.permissions, queryFn: () => unwrap(api.GET('/api/admin/music-permissions')), enabled })
}

export function useSetMusicPermissions() {
  const qc = useQueryClient()
  const onSuccess = (data: Schemas['MusicPermissionsOut']) => {
    qc.setQueryData(keys.permissions, data)
    qc.invalidateQueries({ queryKey: keys.me })
  }
  return {
    setDefault: useMutation({
      mutationFn: (body: MusicPermission) => unwrap(api.PUT('/api/admin/music-permissions/default', { body })),
      onSuccess,
    }),
    setOwn: useMutation({
      mutationFn: ({ id, own }: { id: number; own: MusicPermission | null }) =>
        unwrap(api.PUT('/api/admin/music-permissions/people/{user_id}', { params: { path: { user_id: id } }, body: { own } })),
      onSuccess,
    }),
  }
}

/** "1 of 5 albums, 12 of 100 tracks this month", what's left of someone's limits. */
export function limitsText(me: Schemas['MyRequestsOut']): string | null {
  const limits: Partial<Schemas['Limits']> = me.permission.limits ?? {}
  const parts = [
    limits.albums != null && `${me.usage.albums} of ${limits.albums} albums`,
    limits.tracks != null && `${me.usage.tracks} of ${limits.tracks} tracks`,
    limits.gigabytes != null && `${me.usage.gigabytes} of ${limits.gigabytes} GB`,
  ].filter(Boolean)
  return parts.length ? `${parts.join(', ')} this ${me.usage.period}` : null
}
