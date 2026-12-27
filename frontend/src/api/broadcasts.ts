import { useQuery } from '@tanstack/react-query'
import { api, unwrap, type Schemas } from './client'
import { playerHeaders } from './player'
import { useSharing } from './sharing'

/** Broadcasts: yours (start, change, stop), and what a listener's page asks for (no login). */

export type Broadcast = Schemas['BroadcastOut']
export type BroadcastStart = Omit<Schemas['BroadcastIn'], 'player'>
export type OnAir = Schemas['OnAirOut']
export type OnAirTrack = Schemas['OnAirTrack']
export type OnAirAbout = Schemas['OnAirAbout']

/** Whether an admin allows broadcasts. */
export function useCanBroadcast(): boolean {
  return useSharing().data?.broadcasts === true
}

export const broadcastKey = (libraryId: number) => ['broadcast', libraryId] as const

/** Your broadcast (null: none on). Asked again now and then while one's on, for how many
 * listen. */
export function useBroadcast(libraryId: number, enabled: boolean) {
  return useQuery({
    queryKey: broadcastKey(libraryId),
    queryFn: () => unwrap(api.GET('/api/libraries/{library_id}/broadcast', { params: { path: { library_id: libraryId } } })),
    enabled,
    refetchInterval: (q) => (q.state.data ? 5_000 : 60_000),
  })
}

/** `player`: another of yours, when that's the one to broadcast. */
export function startBroadcast(libraryId: number, body: BroadcastStart, player: string | null): Promise<Broadcast> {
  return unwrap(
    api.POST('/api/libraries/{library_id}/broadcast', {
      params: { path: { library_id: libraryId }, header: playerHeaders() },
      body: { ...body, player },
    }),
  )
}

export function changeBroadcast(libraryId: number, body: Schemas['BroadcastChange']): Promise<Broadcast> {
  return unwrap(api.PATCH('/api/libraries/{library_id}/broadcast', { params: { path: { library_id: libraryId } }, body }))
}

export function stopBroadcast(libraryId: number): Promise<void> {
  return unwrap(api.DELETE('/api/libraries/{library_id}/broadcast', { params: { path: { library_id: libraryId } } })).then(() => undefined)
}

export const liveUrl = (address: string, token: string) => `${address.replace(/\/$/, '')}/live/${token}`

// --- a listener's page ------------------------------------------------------------------------

const at = (token: string) => `/api/broadcast/${encodeURIComponent(token)}`

export function onAirStream(token: string, item: number, listener: string, convert = false): string {
  return `${at(token)}/tracks/${item}/stream?listener=${encodeURIComponent(listener)}${convert ? '&convert=true' : ''}`
}
export const onAirCover = (token: string, item: number, size = 1000) => `${at(token)}/tracks/${item}/cover?size=${size}`
export const onAirArtist = (token: string, item: number) => `${at(token)}/tracks/${item}/artist?size=900`

const path = (token: string, item: number) => ({ params: { path: { token, item } } })
const kept = { staleTime: Infinity, retry: false } as const

export function useOnAirLevels(token: string, item: number) {
  return useQuery({
    queryKey: ['on-air', token, 'levels', item],
    queryFn: () => unwrap(api.GET('/api/broadcast/{token}/tracks/{item}/levels', path(token, item))),
    ...kept,
  })
}

export function useOnAirLyrics(token: string, item: number) {
  return useQuery({
    queryKey: ['on-air', token, 'lyrics', item],
    queryFn: () => unwrap(api.GET('/api/broadcast/{token}/tracks/{item}/lyrics', path(token, item))),
    ...kept,
  })
}

export function useOnAirAbout(token: string, item: number) {
  return useQuery({
    queryKey: ['on-air', token, 'about', item],
    queryFn: () => unwrap(api.GET('/api/broadcast/{token}/tracks/{item}/about', path(token, item))),
    ...kept,
  })
}

/** A listener's line (server-sent events). `back`: who they were, to keep their place. */
export function openOnAirLine(token: string, back: string | null, signal: AbortSignal): Promise<Response> {
  return fetch(`${globalThis.location?.origin ?? ''}${at(token)}/line${back ? `?back=${encodeURIComponent(back)}` : ''}`, {
    headers: { accept: 'text/event-stream' },
    credentials: 'same-origin',
    cache: 'no-store',
    signal,
  })
}
