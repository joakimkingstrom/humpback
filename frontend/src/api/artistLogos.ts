import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, postRaw, unwrap } from './client'
import { libraryKeys } from './library'

/** The two pictures of an artist's header. */
export type HeaderPicture = 'background' | 'logo'

const key = (serverId: number, artist: number, kind: HeaderPicture) => ['artist-header', serverId, artist, kind] as const
const path = (serverId: number, artist: number, kind: HeaderPicture) => ({
  params: { path: { server_id: serverId, rating_key: artist, kind } },
})

/** An artist's header pictures or logos to choose from (fanart.tv's; logos only with a
 * see-through background), and which is chosen. The server's owner only. */
export function useHeaderChoices(serverId: number, artist: number, kind: HeaderPicture) {
  return useQuery({
    queryKey: key(serverId, artist, kind),
    queryFn: () =>
      unwrap(api.GET('/api/servers/{server_id}/library/artists/{rating_key}/fanart/{kind}/choices', path(serverId, artist, kind))),
  })
}

/** Choose one of the pictures listed (an id), upload one (a file), or go back to the most liked (null). */
export function useSetHeaderPicture(serverId: number, artist: number, kind: HeaderPicture) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (picture: string | File | null) => {
      if (picture === null)
        await unwrap(api.DELETE('/api/servers/{server_id}/library/artists/{rating_key}/fanart/{kind}', path(serverId, artist, kind)))
      else if (typeof picture === 'string')
        await unwrap(
          api.PUT('/api/servers/{server_id}/library/artists/{rating_key}/fanart/{kind}', {
            ...path(serverId, artist, kind),
            body: { id: picture },
          }),
        )
      else
        await postRaw<null>(
          `/api/servers/${serverId}/library/artists/${artist}/fanart/${kind}`,
          picture,
          picture.type || 'application/octet-stream',
        )
    },
    onSettled: () => {
      void qc.invalidateQueries({ queryKey: key(serverId, artist, kind) })
      // (The artist's page says what its header has.)
      void qc.invalidateQueries({ queryKey: libraryKeys.library(serverId) })
    },
  })
}
