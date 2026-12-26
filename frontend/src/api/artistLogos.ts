import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { api, postRaw, unwrap, type Schemas } from './client'
import { libraryKeys } from './library'
import { pluginPictures, type PluginTab } from './plugins'

/** The two pictures of an artist's header. */
export type HeaderPicture = 'background' | 'logo'

const key = (libraryId: number, artist: number, kind: HeaderPicture) => ['artist-header', libraryId, artist, kind] as const
const path = (libraryId: number, artist: number, kind: HeaderPicture) => ({
  params: { path: { library_id: libraryId, item_key: artist, kind } },
})

/** An artist's header pictures or logos to choose from (fanart.tv's; logos only with a
 * see-through background), and which is chosen. The server's owner only. */
export function useHeaderChoices(libraryId: number, artist: number, kind: HeaderPicture) {
  return useQuery({
    queryKey: key(libraryId, artist, kind),
    queryFn: () =>
      unwrap(api.GET('/api/libraries/{library_id}/library/artists/{item_key}/fanart/{kind}/choices', path(libraryId, artist, kind))),
  })
}

/** Pictures from the image search for a header: of the artist, or what `q` asks for.
 * Header pictures: only ones wide enough, wide and big ones first. Logos: only ones with a
 * see-through background (each one looked at: slow the first time). */
export function useHeaderSearch(libraryId: number, artist: number, kind: HeaderPicture, q: string, enabled: boolean) {
  return useQuery({
    queryKey: [...key(libraryId, artist, kind), 'search', q],
    enabled,
    staleTime: 10 * 60_000,
    queryFn: () => {
      const params = { params: { path: { library_id: libraryId, item_key: artist }, query: { q: q || undefined } } }
      return unwrap(
        kind === 'logo'
          ? api.GET('/api/libraries/{library_id}/library/artists/{item_key}/fanart/logo/search', params)
          : api.GET('/api/libraries/{library_id}/library/artists/{item_key}/fanart/background/search', params),
      )
    },
  })
}

/** A picture plugin's header pictures or logos for the artist (asked when its tab opens). */
export function useHeaderPlugin(libraryId: number, artist: number, kind: HeaderPicture, tab: PluginTab) {
  return useQuery({
    queryKey: [...key(libraryId, artist, kind), 'plugin', tab],
    staleTime: 10 * 60_000,
    queryFn: () => pluginPictures(libraryId, tab, { artist }),
  })
}

/** How a header logo is adjusted (nothing changed: the logo as it was chosen). */
export type LogoAdjust = Schemas['LogoAdjust']

/** The pictures or logos chosen for an artist here, kept, newest first, and which it has now
 * (null: none chosen, it's picked by itself). The server's owner only. */
export function useHeaderVersions(libraryId: number, artist: number, kind: HeaderPicture) {
  return useQuery({
    queryKey: [...key(libraryId, artist, kind), 'versions'],
    queryFn: () =>
      unwrap(api.GET('/api/libraries/{library_id}/library/artists/{item_key}/fanart/{kind}/versions', path(libraryId, artist, kind))),
  })
}

export type HeaderVersion = Schemas['VersionOut']

/** What's shown of a header picture: how far down the middle of the usual size is (null: as
 * it is by itself), how far it's zoomed in, and how far across its middle is. */
export type HeaderView = { spot: number | null; zoom: number; across: number }

/** A header picture or logo to be: one listed (an id), one the search found (its token,
 * with the small copy to show), an upload, one chosen before (a version, with the part of it
 * that showed), or null: unlocked, picked by itself. */
export type HeaderChoice =
  string | File | { token: string; thumb: string } | { version: number; view: HeaderView | null } | { text: Schemas['TextLogo'] } | null

/** Everything chosen in the editor, kept in one go: the logo and how it's adjusted, the
 * picture, then which part of the picture shows. What's undefined stays as it is. */
export function useSaveHeader(libraryId: number, artist: number) {
  const qc = useQueryClient()
  const put = async (kind: HeaderPicture, picture: HeaderChoice) => {
    if (picture === null)
      await unwrap(api.DELETE('/api/libraries/{library_id}/library/artists/{item_key}/fanart/{kind}', path(libraryId, artist, kind)))
    else if (picture instanceof File)
      await postRaw<null>(
        `/api/libraries/${libraryId}/library/artists/${artist}/fanart/${kind}`,
        picture,
        picture.type || 'application/octet-stream',
      )
    else if (typeof picture === 'object' && 'text' in picture && !(picture instanceof File))
      await unwrap(
        api.PUT('/api/libraries/{library_id}/library/artists/{item_key}/fanart/{kind}', {
          ...path(libraryId, artist, kind),
          body: { text: picture.text },
        }),
      )
    else if (typeof picture === 'object' && 'version' in picture)
      await unwrap(
        api.POST('/api/libraries/{library_id}/library/artists/{item_key}/fanart/{kind}/versions/{version_id}/use', {
          params: { path: { library_id: libraryId, item_key: artist, kind, version_id: picture.version } },
        }),
      )
    else
      await unwrap(
        api.PUT('/api/libraries/{library_id}/library/artists/{item_key}/fanart/{kind}', {
          ...path(libraryId, artist, kind),
          body: typeof picture === 'string' ? { id: picture } : { token: (picture as { token: string }).token },
        }),
      )
  }
  return useMutation({
    mutationFn: async (to: { logo?: HeaderChoice; background?: HeaderChoice; view?: HeaderView; adjust?: LogoAdjust }) => {
      if (to.logo !== undefined) await put('logo', to.logo)
      // (After the logo: it's adjusted from how it was chosen.)
      if (to.adjust !== undefined)
        await unwrap(
          api.PUT('/api/libraries/{library_id}/library/artists/{item_key}/fanart/logo/adjust', {
            params: { path: { library_id: libraryId, item_key: artist } },
            body: to.adjust,
          }),
        )
      if (to.background !== undefined) await put('background', to.background)
      if (to.view !== undefined)
        await unwrap(
          api.PUT('/api/libraries/{library_id}/library/artists/{item_key}/fanart/background/spot', {
            params: { path: { library_id: libraryId, item_key: artist } },
            body: to.view,
          }),
        )
    },
    onSettled: () => {
      void qc.invalidateQueries({ queryKey: key(libraryId, artist, 'background') })
      void qc.invalidateQueries({ queryKey: key(libraryId, artist, 'logo') })
      // (The artist's page says what its header has.)
      void qc.invalidateQueries({ queryKey: libraryKeys.library(libraryId) })
    },
  })
}

/** Pick the artist's header picture and logo again at random, where nobody here chose them. */
export function usePickHeaderAgain(libraryId: number, artist: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () =>
      unwrap(
        api.POST('/api/libraries/{library_id}/library/artists/{item_key}/fanart/pick-again', {
          params: { path: { library_id: libraryId, item_key: artist } },
        }),
      ),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['artist-header', libraryId, artist] })
      void qc.invalidateQueries({ queryKey: libraryKeys.library(libraryId) })
    },
  })
}

/** A text logo as it would be, as an address to show it from (null: none yet). Asked for a
 * moment after the last change. */
export function useTextLogoUrl(libraryId: number, artist: number, spec: Schemas['TextLogo'] | null) {
  const [url, setUrl] = useState<string | null>(null)
  const wanted = spec ? JSON.stringify(spec) : null
  useEffect(() => {
    if (!wanted) return
    let gone = false
    let made: string | null = null
    const timer = window.setTimeout(async () => {
      const got = await fetch(`/api/libraries/${libraryId}/library/artists/${artist}/fanart/text-logo`, {
        method: 'POST',
        headers: { 'content-type': 'application/json', 'X-Humpback': '1' },
        body: wanted,
      })
      if (gone || !got.ok || typeof URL.createObjectURL !== 'function') return
      made = URL.createObjectURL(await got.blob())
      setUrl(made)
    }, 300)
    return () => {
      gone = true
      window.clearTimeout(timer)
      if (made) URL.revokeObjectURL(made)
    }
  }, [libraryId, artist, wanted])
  return wanted ? url : null
}
