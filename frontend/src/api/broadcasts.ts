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
export type OnAirRequest = Schemas['OnAirRequest']
export type BroadcastRequest = Schemas['BroadcastRequestOut']
export type BroadcastAdded = Schemas['BroadcastAddedOut']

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

/** What to do with a listener's request: put it in the queue, take it away, or take no more
 * from whoever asked. */
export function answerRequest(libraryId: number, id: number, what: 'add' | 'remove' | 'block'): Promise<Broadcast> {
  const params = { params: { path: { library_id: libraryId, request_id: id } } }
  if (what === 'remove') return unwrap(api.DELETE('/api/libraries/{library_id}/broadcast/requests/{request_id}', params))
  if (what === 'block') return unwrap(api.POST('/api/libraries/{library_id}/broadcast/requests/{request_id}/block', params))
  return unwrap(api.POST('/api/libraries/{library_id}/broadcast/requests/{request_id}/add', params))
}

/** What to do with a track a listener added: take it out of the queue, or all of theirs and
 * take no more. */
export function answerAdded(libraryId: number, item: number, what: 'remove' | 'block'): Promise<Broadcast> {
  const params = { params: { path: { library_id: libraryId, item_id: item } } }
  if (what === 'block') return unwrap(api.POST('/api/libraries/{library_id}/broadcast/added/{item_id}/block', params))
  return unwrap(api.DELETE('/api/libraries/{library_id}/broadcast/added/{item_id}', params))
}

export const liveUrl = (address: string, token: string) => `${address.replace(/\/$/, '')}/live/${token}`

// --- a listener's page ------------------------------------------------------------------------

const at = (token: string) => `/api/broadcast/${encodeURIComponent(token)}`

export function onAirStream(token: string, item: number, listener: string, quality: OnAir['quality'], convert = false): string {
  return `${at(token)}/tracks/${item}/stream?listener=${encodeURIComponent(listener)}&quality=${quality}${convert ? '&convert=true' : ''}`
}
export const onAirCover = (token: string, item: number, size = 1000) => `${at(token)}/tracks/${item}/cover?size=${size}`
export const onAirArtist = (token: string, item: number) => `${at(token)}/tracks/${item}/artist?size=900`

export const onAirFoundCover = (token: string, key: number) => `${at(token)}/found/${key}/cover?size=128`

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

/** Tracks to ask for. `on`: what's playing and next, as the answers say what's coming up. */
export function useOnAirSearch(token: string, listener: string, q: string, on: string) {
  return useQuery({
    queryKey: ['on-air', token, 'search', q, on],
    enabled: q.length > 0,
    placeholderData: (last) => last,
    retry: false,
    queryFn: () => unwrap(api.GET('/api/broadcast/{token}/search', { params: { path: { token }, query: { listener, q } } })),
  })
}

export function askOnAir(token: string, listener: string, key: number, name: string): Promise<unknown> {
  return unwrap(
    api.POST('/api/broadcast/{token}/requests', { params: { path: { token } }, body: { listener, key, name: name.trim() || null } }),
  )
}

export function voteOnAir(token: string, listener: string, id: number, on: boolean): Promise<unknown> {
  return unwrap(
    api.PUT('/api/broadcast/{token}/requests/{request_id}/vote', {
      params: { path: { token, request_id: id } },
      body: { listener, on },
    }),
  )
}

/** This browser, by an id made up here and kept: so its votes are its own after the page is
 * opened again. (Not kept when the browser won't: then for as long as the page is open.) */
let visitor: string | null = null
function thisVisitor(): string {
  if (visitor) return visitor
  const made = Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, '0')).join('')
  try {
    visitor = localStorage.getItem('humpback-live-visitor') ?? made
    localStorage.setItem('humpback-live-visitor', visitor)
  } catch {
    visitor = made
  }
  return visitor
}

/** A listener's line (server-sent events). `back`: who they were, to keep their place. */
export function openOnAirLine(token: string, back: string | null, signal: AbortSignal): Promise<Response> {
  const who = new URLSearchParams({ visitor: thisVisitor(), ...(back ? { back } : {}) })
  return fetch(`${globalThis.location?.origin ?? ''}${at(token)}/line?${who}`, {
    headers: { accept: 'text/event-stream' },
    credentials: 'same-origin',
    cache: 'no-store',
    signal,
  })
}
