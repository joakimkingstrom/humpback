import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, unwrap, type Schemas } from './client'

export type SonicKind = 'effnet_track' | 'effnet' | 'clap'
export type SonicTrack = Schemas['SonicRoundTrackOut']
export type FollowRound = Schemas['SonicFollowRoundOut']
export type HeavierRound = Schemas['SonicHeavierRoundOut']

/** How much of the library our own sonic analysis covers. */
export function useSonicStatus(serverId: number | undefined) {
  return useQuery({
    queryKey: ['sonic', serverId, 'status'],
    queryFn: () => unwrap(api.GET('/api/servers/{server_id}/sonic', { params: { path: { server_id: serverId! } } })),
    enabled: serverId !== undefined,
  })
}

/** Of Plex's nearest tracks, how many are ours too (worked out when asked: it takes a moment). */
export function useSonicCompare(serverId: number | undefined, by: SonicKind, enabled: boolean) {
  return useQuery({
    queryKey: ['sonic', serverId, 'compare', by],
    queryFn: () => unwrap(api.GET('/api/servers/{server_id}/sonic/compare', { params: { path: { server_id: serverId! }, query: { by } } })),
    enabled: enabled && serverId !== undefined,
    staleTime: 10 * 60_000,
  })
}

export function useFollowResults(serverId: number | undefined, enabled: boolean) {
  return useQuery({
    queryKey: ['sonic', serverId, 'follow'],
    queryFn: () => unwrap(api.GET('/api/servers/{server_id}/sonic/follow', { params: { path: { server_id: serverId! } } })),
    enabled: enabled && serverId !== undefined,
  })
}

/** A new "which sounds more like it?" round (in the code: a follow round) (null: nothing to ask about). */
export function useNextFollow(serverId: number) {
  return useMutation({
    mutationFn: (by: SonicKind) =>
      unwrap(api.POST('/api/servers/{server_id}/sonic/follow/next', { params: { path: { server_id: serverId }, query: { by } } })),
  })
}

/** Answer a round; the answer says which of the two was ours. */
export function useAnswerFollow(serverId: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ id, pick, odd }: { id: number; pick: Schemas['SonicFollowPickIn']['pick']; odd: ('first' | 'second')[] }) =>
      unwrap(
        api.POST('/api/servers/{server_id}/sonic/follow/{round_id}', {
          params: { path: { server_id: serverId, round_id: id } },
          body: { pick, odd },
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['sonic', serverId, 'follow'] }),
  })
}

/** Throw away the answers to one of the listening tests, to start it over. */
export function useStartOver(serverId: number, test: 'follow' | 'heavier') {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () => unwrap(api.DELETE(`/api/servers/{server_id}/sonic/${test}`, { params: { path: { server_id: serverId } } })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['sonic', serverId, test] }),
  })
}

export function useHeavierResults(serverId: number | undefined, enabled: boolean) {
  return useQuery({
    queryKey: ['sonic', serverId, 'heavier'],
    queryFn: () => unwrap(api.GET('/api/servers/{server_id}/sonic/heavier', { params: { path: { server_id: serverId! } } })),
    enabled: enabled && serverId !== undefined,
  })
}

/** A new "which is heavier?" pair (null: fewer than two analysed tracks). */
export function useNextHeavier(serverId: number) {
  return useMutation({
    mutationFn: () => unwrap(api.POST('/api/servers/{server_id}/sonic/heavier/next', { params: { path: { server_id: serverId } } })),
  })
}

export function useAnswerHeavier(serverId: number) {
  return useMutation({
    mutationFn: ({ id, pick }: { id: number; pick: Schemas['SonicHeavierPickIn']['pick'] }) =>
      unwrap(
        api.POST('/api/servers/{server_id}/sonic/heavier/{round_id}', {
          params: { path: { server_id: serverId, round_id: id } },
          body: { pick },
        }),
      ),
  })
}
