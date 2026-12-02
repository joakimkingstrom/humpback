import { useQuery } from '@tanstack/react-query'
import { api, unwrap, type Schemas } from './client'

/** Public links (Share a link): the settings, your links, and a link's page (no login). */

export type Sharing = Schemas['SharingOut']
export type SharingSettings = Schemas['SharingSettings']
export type ShareLink = Schemas['ShareLinkOut']
export type PublicShare = Schemas['PublicShareOut']
export type Expiry = Schemas['ShareLinkIn']['expiry']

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

export function makeShareLink(serverId: number, kind: 'album' | 'song', ratingKey: number, expiry: NonNullable<Expiry>): Promise<ShareLink> {
  return unwrap(api.POST('/api/servers/{server_id}/shares', { params: { path: { server_id: serverId } }, body: { kind, rating_key: ratingKey, expiry } }))
}

export function revokeShareLink(id: number): Promise<void> {
  return unwrap(api.DELETE('/api/shares/{share_id}', { params: { path: { share_id: id } } })).then(() => undefined)
}

/** A link's page, at an address (the same link at each of the app's https addresses). */
export const shareUrl = (address: string, token: string) => `${address.replace(/\/$/, '')}/s/${token}`

export function fetchPublicShare(token: string): Promise<PublicShare> {
  return unwrap(api.GET('/api/s/{token}', { params: { path: { token } } }))
}

export const publicCover = (token: string, size = 800) => `/api/s/${encodeURIComponent(token)}/cover?size=${size}`
export const publicStream = (token: string, n: number) => `/api/s/${encodeURIComponent(token)}/tracks/${n}/stream`
