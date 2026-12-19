import { useQuery } from '@tanstack/react-query'
import { api, unwrap, type Schemas } from './client'

/** Public links (Share a link): the settings, your links, and a link's page (no login). */

export type Sharing = Schemas['SharingOut']
export type SharingSettings = Schemas['SharingSettings']
export type ShareLink = Schemas['ShareLinkOut']
export type PublicShare = Schemas['PublicShareOut']
export type Expiry = Schemas['ShareLinkIn']['expiry']
export type ShareKind = Schemas['ShareLinkIn']['kind']

/** What a link shares, in words. */
export const SHARE_KINDS: Record<ShareKind, string> = {
  album: 'An album',
  song: 'A track',
  tape: 'A mix tape',
  cd: 'A CD',
  soniverse: 'The soniverse',
}

export const sharingKeys = { settings: ['sharing'] as const, links: (all: boolean) => ['sharing', 'links', all] as const }

export const EXPIRIES: { value: NonNullable<Expiry>; label: string }[] = [
  { value: 'never', label: 'Until it’s revoked' },
  { value: '1', label: 'A day' },
  { value: '7', label: 'A week' },
  { value: '30', label: 'A month' },
]

export function useSharing() {
  return useQuery({ queryKey: sharingKeys.settings, queryFn: () => unwrap(api.GET('/api/sharing')), staleTime: 5 * 60_000 })
}

export function saveSharing(body: SharingSettings): Promise<Sharing> {
  return unwrap(api.PUT('/api/admin/sharing', { body }))
}

export function useShareLinks(all = false) {
  return useQuery({ queryKey: sharingKeys.links(all), queryFn: () => unwrap(api.GET('/api/shares', { params: { query: { all } } })) })
}

/** What a mix tape or a CD has (made from a playlist: its id is the link's rating key). */
export type MixParts = { songs: number[]; look: Schemas['MixLook']; picture: string | null }

export function makeShareLink(
  libraryId: number,
  kind: ShareKind,
  itemKey: number,
  expiry: NonNullable<Expiry>,
  mix?: MixParts,
): Promise<ShareLink> {
  return unwrap(
    api.POST('/api/libraries/{library_id}/shares', {
      params: { path: { library_id: libraryId } },
      body: { kind, item_key: itemKey, expiry, ...mix },
    }),
  )
}

/** What a soniverse's link shows besides the map: artist names, how many tracks each has. */
export type SoniverseShows = Schemas['SoniverseShareOptions']

/** A link to the library's soniverse, to look around (nothing on it plays). */
export function makeSoniverseLink(libraryId: number, expiry: NonNullable<Expiry>, shows: SoniverseShows): Promise<ShareLink> {
  return unwrap(
    api.POST('/api/libraries/{library_id}/shares', {
      params: { path: { library_id: libraryId } },
      body: { kind: 'soniverse', item_key: 0, expiry, soniverse: shows },
    }),
  )
}

/** What a soniverse's link shows, changed: the same link. */
export function changeSoniverseLink(id: number, shows: SoniverseShows): Promise<ShareLink> {
  return unwrap(api.PATCH('/api/shares/{share_id}', { params: { path: { share_id: id } }, body: shows }))
}

export function revokeShareLink(id: number): Promise<void> {
  return unwrap(api.DELETE('/api/shares/{share_id}', { params: { path: { share_id: id } } })).then(() => undefined)
}

/** A link's page, at an address (the same link at each of the app's https addresses). */
export const shareUrl = (address: string, token: string) => `${address.replace(/\/$/, '')}/s/${token}`

/** Tell a link's maker it was listened to for a while (at most a minute at a time). */
export function reportListened(token: string, seconds: number, leaving = false): void {
  if (leaving) {
    // (The page is going: a request that outlives it.)
    void fetch(`/api/s/${encodeURIComponent(token)}/listened`, {
      method: 'POST',
      keepalive: true,
      headers: { 'Content-Type': 'application/json', 'X-Humpback': '1' },
      body: JSON.stringify({ seconds }),
    }).catch(() => undefined)
    return
  }
  void api.POST('/api/s/{token}/listened', { params: { path: { token } }, body: { seconds } }).catch(() => undefined)
}

export function fetchPublicShare(token: string): Promise<PublicShare> {
  return unwrap(api.GET('/api/s/{token}', { params: { path: { token } } }))
}

export const publicCover = (token: string, size = 800) => `/api/s/${encodeURIComponent(token)}/cover?size=${size}`
export const publicStream = (token: string, n: number) => `/api/s/${encodeURIComponent(token)}/tracks/${n}/stream`

/** A soniverse's link: the map, with only what the link shows. */
export function fetchPublicSoniverse(token: string) {
  return unwrap(api.GET('/api/s/{token}/soniverse', { params: { path: { token } } }))
}
