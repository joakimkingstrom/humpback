import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, unwrap, type Schemas } from './client'

/** Other Humpback servers this one is paired with (Settings → Other servers, admins). */

const key = ['federation'] as const

export type Peer = Schemas['PeerOut']

export function useFederation() {
  return useQuery({ queryKey: key, queryFn: () => unwrap(api.GET('/api/federation')) })
}

function useChange<A, R>(run: (arg: A) => Promise<R>) {
  const qc = useQueryClient()
  return useMutation({ mutationFn: run, onSettled: () => qc.invalidateQueries({ queryKey: key }) })
}

export const useRenameServer = () => useChange((name: string) => unwrap(api.PUT('/api/federation/name', { body: { name } })))

/** A link for another server to pair with this one: it's in the answer, and nowhere after. */
export const useMakePeerInvite = () =>
  useChange((note: string) => unwrap(api.POST('/api/federation/invites', { body: { note: note || null } })))

export const useRemovePeerInvite = () =>
  useChange((id: number) => unwrap(api.DELETE('/api/federation/invites/{invite_id}', { params: { path: { invite_id: id } } })))

/** Pair with the server a link came from. */
export const usePairWith = () => useChange((link: string) => unwrap(api.POST('/api/federation/pairings', { body: { link } })))

export const useEndPairing = () =>
  useChange((id: number) => unwrap(api.DELETE('/api/federation/pairings/{peer_id}', { params: { path: { peer_id: id } } })))

export const useLimitPairing = () =>
  useChange(({ id, perHour }: { id: number; perHour: number }) =>
    unwrap(api.PATCH('/api/federation/pairings/{peer_id}', { params: { path: { peer_id: id } }, body: { requests_per_hour: perHour } })),
  )

/** Ask a paired server whether it still knows this one. */
export const useSayHello = () =>
  useChange((id: number) => unwrap(api.POST('/api/federation/pairings/{peer_id}/hello', { params: { path: { peer_id: id } } })))

/** A new key for this server; the paired servers are told. */
export const useChangeKey = () => useChange(() => unwrap(api.POST('/api/federation/key')))
