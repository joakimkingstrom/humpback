import { useQuery } from '@tanstack/react-query'
import { api, unwrap, type Schemas } from './client'

/** Mix tapes and CDs kept to come back to, and songs found for them. */

export type Mix = Schemas['MixOut']
export type MixDetail = Schemas['MixDetail']
export type MixIn = Schemas['MixIn']

export const mixKeys = {
  all: (serverId: number) => ['servers', serverId, 'mixes'] as const,
  one: (serverId: number, id: number) => ['servers', serverId, 'mixes', id] as const,
  search: (serverId: number, q: string) => ['servers', serverId, 'mixes', 'search', q] as const,
}

export function useMixes(serverId: number) {
  return useQuery({
    queryKey: mixKeys.all(serverId),
    queryFn: () => unwrap(api.GET('/api/servers/{server_id}/mixes', { params: { path: { server_id: serverId } } })),
  })
}

export function useMix(serverId: number, id: number | null) {
  return useQuery({
    queryKey: mixKeys.one(serverId, id ?? 0),
    queryFn: () => unwrap(api.GET('/api/servers/{server_id}/mixes/{mix_id}', { params: { path: { server_id: serverId, mix_id: id! } } })),
    enabled: id !== null,
  })
}

/** Keep a mix (new), or keep its changes. */
export function keepMix(serverId: number, body: MixIn, id: number | null): Promise<MixDetail> {
  return id === null
    ? unwrap(api.POST('/api/servers/{server_id}/mixes', { params: { path: { server_id: serverId } }, body }))
    : unwrap(api.PUT('/api/servers/{server_id}/mixes/{mix_id}', { params: { path: { server_id: serverId, mix_id: id } }, body }))
}

export function deleteMix(serverId: number, id: number): Promise<unknown> {
  return unwrap(api.DELETE('/api/servers/{server_id}/mixes/{mix_id}', { params: { path: { server_id: serverId, mix_id: id } } }))
}

/** Songs to put on a mix, by title or artist (with their lengths). */
export function useMixSearch(serverId: number, q: string) {
  return useQuery({
    queryKey: mixKeys.search(serverId, q),
    queryFn: () => unwrap(api.GET('/api/servers/{server_id}/mixes/search', { params: { path: { server_id: serverId }, query: { q } } })),
    enabled: q.trim().length >= 2,
    staleTime: 60_000,
  })
}

export const mixPicture = (serverId: number, id: number) => `/api/servers/${serverId}/mixes/${id}/picture`
