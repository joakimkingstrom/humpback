import { useQuery } from '@tanstack/react-query'
import { api, unwrap, type Schemas } from './client'

export type PlexCollection = Schemas['CollectionOut']

/** Plex's collections in the music libraries in use (made and changed in Plex). */
export function usePlexCollections(serverId: number) {
  return useQuery({
    queryKey: ['servers', serverId, 'library', 'collections'],
    enabled: serverId > 0,
    queryFn: () => unwrap(api.GET('/api/servers/{server_id}/library/collections', { params: { path: { server_id: serverId } } })),
    staleTime: 5 * 60_000,
  })
}

/** One collection, and what's in it. */
export function usePlexCollection(serverId: number, key: number) {
  return useQuery({
    queryKey: ['servers', serverId, 'library', 'collections', key],
    enabled: serverId > 0 && key > 0,
    queryFn: () =>
      unwrap(
        api.GET('/api/servers/{server_id}/library/collections/{rating_key}', {
          params: { path: { server_id: serverId, rating_key: key } },
        }),
      ),
    staleTime: 5 * 60_000,
  })
}
