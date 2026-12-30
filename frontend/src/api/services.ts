import { useIsMutating, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect } from 'react'
import { api, unwrap, type Schemas } from './client'

export type Service = Schemas['ServiceOut']
/** The outside services an admin can switch off with their keys kept (Settings → Services). */
export type ServiceId =
  | 'fanart'
  | 'tidal'
  | 'spotify'
  | 'setlistfm'
  | 'ticketmaster'
  | 'jambase'
  | 'datathistle'
  | 'unsplash'
  | 'acoustid'
  | 'lastfm'
  | 'lrclib'
  | 'listenbrainz'

const KEY = ['admin', 'services'] as const

/** Each service: whether something's set for it, and whether it's on. Asked again whenever
 * something on the page has been saved (a key added or removed changes the answer). */
export function useServices() {
  const found = useQuery({ queryKey: KEY, queryFn: () => unwrap(api.GET('/api/admin/services')) })
  const saving = useIsMutating()
  const { refetch } = found
  useEffect(() => {
    if (saving === 0) void refetch()
  }, [saving, refetch])
  return found
}

/** Switch a service off (its key stays, nothing uses it) or on again. */
export function useSetService() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ id, enabled }: { id: ServiceId; enabled: boolean }) =>
      unwrap(api.PUT('/api/admin/services/{service}', { params: { path: { service: id } }, body: { enabled } })),
    onSuccess: (data) => {
      qc.setQueryData(KEY, data)
      // What a service offers is asked in many places (sources, statuses): ask them all again.
      void qc.invalidateQueries({ predicate: (q) => q.queryKey[0] !== 'admin' || q.queryKey[1] !== 'services' })
    },
  })
}

/** How much this server asked of each outside service in the last 30 days, by the names
 * the server gives them (musicbrainz, fanart, wikipedia…). Looked at again every minute. */
export function useServiceUse() {
  return useQuery({
    queryKey: ['admin', 'service-use'],
    queryFn: () => unwrap(api.GET('/api/admin/services/use')),
    refetchInterval: 60_000,
    select: (rows) => new Map(rows.map((row) => [row.service, row])),
  })
}
