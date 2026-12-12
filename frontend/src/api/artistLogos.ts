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

/** Pictures from the image search for a header: of the artist, or what `q` asks for. Only
 * ones wide enough, wide and big ones first. */
export function useHeaderSearch(serverId: number, artist: number, q: string, enabled: boolean) {
  return useQuery({
    queryKey: [...key(serverId, artist, 'background'), 'search', q],
    enabled,
    staleTime: 10 * 60_000,
    queryFn: () =>
      unwrap(
        api.GET('/api/servers/{server_id}/library/artists/{rating_key}/fanart/background/search', {
          params: { path: { server_id: serverId, rating_key: artist }, query: { q: q || undefined } },
        }),
      ),
  })
}

/** What's shown of a header picture: how far down the middle of the usual size is (null: as
 * it is by itself), how far it's zoomed in, and how far across its middle is. */
export type HeaderView = { spot: number | null; zoom: number; across: number }

/** A header picture or logo to be: one listed (an id), one the search found (its token,
 * with the small copy to show), an upload, or null: back to the most liked. */
export type HeaderChoice = string | File | { token: string; thumb: string } | null

/** Everything chosen in the editor, kept in one go: the logo, the picture, then which part
 * of the picture shows. What's undefined stays as it is. */
export function useSaveHeader(serverId: number, artist: number) {
  const qc = useQueryClient()
  const put = async (kind: HeaderPicture, picture: HeaderChoice) => {
    if (picture === null)
      await unwrap(api.DELETE('/api/servers/{server_id}/library/artists/{rating_key}/fanart/{kind}', path(serverId, artist, kind)))
    else if (picture instanceof File)
      await postRaw<null>(
        `/api/servers/${serverId}/library/artists/${artist}/fanart/${kind}`,
        picture,
        picture.type || 'application/octet-stream',
      )
    else
      await unwrap(
        api.PUT('/api/servers/{server_id}/library/artists/{rating_key}/fanart/{kind}', {
          ...path(serverId, artist, kind),
          body: typeof picture === 'string' ? { id: picture } : { token: picture.token },
        }),
      )
  }
  return useMutation({
    mutationFn: async (to: { logo?: HeaderChoice; background?: HeaderChoice; view?: HeaderView }) => {
      if (to.logo !== undefined) await put('logo', to.logo)
      if (to.background !== undefined) await put('background', to.background)
      if (to.view !== undefined)
        await unwrap(
          api.PUT('/api/servers/{server_id}/library/artists/{rating_key}/fanart/background/spot', {
            params: { path: { server_id: serverId, rating_key: artist } },
            body: to.view,
          }),
        )
    },
    onSettled: () => {
      void qc.invalidateQueries({ queryKey: key(serverId, artist, 'background') })
      void qc.invalidateQueries({ queryKey: key(serverId, artist, 'logo') })
      // (The artist's page says what its header has.)
      void qc.invalidateQueries({ queryKey: libraryKeys.library(serverId) })
    },
  })
}
