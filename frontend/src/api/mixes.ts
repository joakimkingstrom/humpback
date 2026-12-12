import { useQuery } from '@tanstack/react-query'
import { api, unwrap, type Schemas } from './client'

/** Mix tapes and CDs kept to come back to, and songs found for them. */

export type Mix = Schemas['MixOut']
export type MixDetail = Schemas['MixDetail']
export type MixIn = Schemas['MixIn']

export const mixKeys = {
  all: (libraryId: number) => ['servers', libraryId, 'mixes'] as const,
  one: (libraryId: number, id: number) => ['servers', libraryId, 'mixes', id] as const,
  search: (libraryId: number, q: string) => ['servers', libraryId, 'mixes', 'search', q] as const,
}

export function useMixes(libraryId: number) {
  return useQuery({
    queryKey: mixKeys.all(libraryId),
    queryFn: () => unwrap(api.GET('/api/libraries/{library_id}/mixes', { params: { path: { library_id: libraryId } } })),
  })
}

export function useMix(libraryId: number, id: number | null) {
  return useQuery({
    queryKey: mixKeys.one(libraryId, id ?? 0),
    queryFn: () =>
      unwrap(api.GET('/api/libraries/{library_id}/mixes/{mix_id}', { params: { path: { library_id: libraryId, mix_id: id! } } })),
    enabled: id !== null,
  })
}

/** Keep a mix (new), or keep its changes. */
export function keepMix(libraryId: number, body: MixIn, id: number | null): Promise<MixDetail> {
  return id === null
    ? unwrap(api.POST('/api/libraries/{library_id}/mixes', { params: { path: { library_id: libraryId } }, body }))
    : unwrap(api.PUT('/api/libraries/{library_id}/mixes/{mix_id}', { params: { path: { library_id: libraryId, mix_id: id } }, body }))
}

export function deleteMix(libraryId: number, id: number): Promise<unknown> {
  return unwrap(api.DELETE('/api/libraries/{library_id}/mixes/{mix_id}', { params: { path: { library_id: libraryId, mix_id: id } } }))
}

/** Songs to put on a mix, by title or artist (with their lengths). */
export function useMixSearch(libraryId: number, q: string) {
  return useQuery({
    queryKey: mixKeys.search(libraryId, q),
    queryFn: () =>
      unwrap(api.GET('/api/libraries/{library_id}/mixes/search', { params: { path: { library_id: libraryId }, query: { q } } })),
    enabled: q.trim().length >= 2,
    staleTime: 60_000,
  })
}

export const mixPicture = (libraryId: number, id: number) => `/api/libraries/${libraryId}/mixes/${id}/picture`
