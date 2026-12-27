import { useQuery } from '@tanstack/react-query'
import { api, unwrap, type Schemas } from './client'

export type QueueItem = Schemas['QueueItemOut']
export type Queue = Schemas['QueueOut']
/** What to play (`shuffle` defaults to false). */
export type QueueSource = Omit<Schemas['QueueCreate'], 'shuffle'> & { shuffle?: boolean }

const PLAYER_KEY = 'humpback-player-id'

/** This browser's player id: each browser is a player of its own. */
function playerId(): string {
  let id = localStorage.getItem(PLAYER_KEY)
  if (!id || !/^[A-Za-z0-9-]{8,64}$/.test(id)) {
    id = globalThis.crypto?.randomUUID?.() ?? `p-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`
    localStorage.setItem(PLAYER_KEY, id)
  }
  return id
}

const headers = () => ({ 'x-humpback-player': playerId() })

/** The same, for calls made outside this file; and this player's own id. */
export const playerHeaders = headers
export const thisPlayer = playerId

/** Where the audio element gets a track from (through Humpback, with seeking): the file as
 * it is, or converted to `target` (the person's quality, or a format the browser can't play). */
export function streamUrl(libraryId: number, itemKey: number, target: string | null = null): string {
  return `/api/libraries/${libraryId}/player/tracks/${itemKey}/stream?player=${encodeURIComponent(playerId())}${target ? `&t=${target}` : ''}`
}

/** Where an Apple TV gets the person's tracks as now-playing screens (a signed key, for 12
 * hours): {base}/{item_key}.mp4. */
export function airplayBase(libraryId: number): Promise<string> {
  return unwrap(api.POST('/api/libraries/{library_id}/airplay', { params: { path: { library_id: libraryId } } })).then((r) => r.base)
}

export function createQueue(libraryId: number, source: QueueSource): Promise<Queue> {
  return unwrap(
    api.POST('/api/libraries/{library_id}/player/queues', {
      params: { path: { library_id: libraryId }, header: headers() },
      body: { ...source, shuffle: source.shuffle ?? false },
    }),
  )
}

/** Another of the person's players (the iPhone app, another browser) and where it is. */
export type Elsewhere = Schemas['ElsewhereOut']

/** What the person's other players are playing, or were last (for a day), the latest first. */
export function fetchElsewhere(libraryId: number): Promise<Elsewhere[]> {
  return unwrap(api.GET('/api/libraries/{library_id}/player/elsewhere', { params: { path: { library_id: libraryId }, header: headers() } }))
}

export function fetchQueue(libraryId: number, queueId: number, center?: number, window = 30): Promise<Queue> {
  return unwrap(
    api.GET('/api/libraries/{library_id}/player/queues/{queue_id}', {
      params: { path: { library_id: libraryId, queue_id: queueId }, query: { center, window }, header: headers() },
    }),
  )
}

export function shuffleQueue(libraryId: number, queueId: number, shuffle: boolean): Promise<Queue> {
  return unwrap(
    api.POST('/api/libraries/{library_id}/player/queues/{queue_id}/shuffle', {
      params: { path: { library_id: libraryId, queue_id: queueId }, header: headers() },
      body: { shuffle },
    }),
  )
}

export function addToQueue(libraryId: number, queueId: number, itemKeys: number[], afterItemId: number | null): Promise<Queue> {
  return unwrap(
    api.POST('/api/libraries/{library_id}/player/queues/{queue_id}/items', {
      params: { path: { library_id: libraryId, queue_id: queueId }, header: headers() },
      body: { item_keys: itemKeys, after_item_id: afterItemId },
    }),
  )
}

/** What this player is doing: for counting plays, and for the person's other players (their
 * remotes show it). */
export type Timeline = Schemas['TimelineIn']

export function sendTimeline(libraryId: number, body: Timeline): Promise<Schemas['TimelineOut']> {
  return unwrap(
    api.POST('/api/libraries/{library_id}/player/timeline', {
      params: { path: { library_id: libraryId }, header: headers() },
      body,
    }),
  )
}

/** Something this player is told to do by another of yours, or a script with a token (see
 * player/commands.ts). */
export type PlayerCommand = Schemas['PlayerCommandOut']

/** Another of the person's players, as its line says: what it is, whether it's open, what it
 * plays and how loud. */
export type OtherPlayer = Schemas['PlayerOut']

/** A command this player sent has been done by the other (or couldn't be: `failed`): the
 * server's CommandAnswerOut, which comes only down the line (so isn't among the API's). */
export type CommandAnswer = { id: number; player: string; command: PlayerCommand['command']; failed: string | null }

/** Tell another of your players what to do (it has to be open: 409 if not). Its answer comes
 * down this player's line. */
export function sendCommand(libraryId: number, player: string, command: Schemas['PlayerCommandIn']): Promise<PlayerCommand> {
  return unwrap(
    api.POST('/api/libraries/{library_id}/player/players/{player}/commands', {
      params: { path: { library_id: libraryId, player }, header: headers() },
      body: command,
    }),
  )
}

/** This player carries on from `player` (another of yours): it pauses now, and stops once
 * this one plays. */
export function takeOver(libraryId: number, player: string): Promise<void> {
  return unwrap(
    api.POST('/api/libraries/{library_id}/player/take-over', {
      params: { path: { library_id: libraryId }, header: headers() },
      body: { player },
    }),
  ).then(() => undefined)
}

/** This player's line (server-sent events, see player/commands.ts): open, it's one the
 * person's other players can choose. `canStart`: whether it can start sound without a click. */
export function openLine(libraryId: number, canStart: boolean, signal: AbortSignal): Promise<Response> {
  return fetch(`${globalThis.location?.origin ?? ''}/api/libraries/${libraryId}/player/line?can_start=${canStart}`, {
    headers: { ...headers(), accept: 'text/event-stream' },
    credentials: 'same-origin',
    cache: 'no-store',
    signal,
  })
}

/** Done what it was told (or couldn't: `failed`, such as "needs a click"), with what it's
 * doing now: it isn't told again, and the player that asked hears. */
export function commandDone(libraryId: number, id: number, answer: { failed: string | null; timeline: Timeline | null }): Promise<void> {
  return unwrap(
    api.POST('/api/libraries/{library_id}/player/commands/{command_id}/done', {
      params: { path: { library_id: libraryId, command_id: id }, header: headers() },
      body: answer,
    }),
  ).then(() => undefined)
}

/** The artist's album after (or before) this one, by release date (null: none). */
export async function fetchAlbumNeighbour(
  libraryId: number,
  itemKey: number,
  direction: 'next' | 'previous',
  wrap = false,
): Promise<Schemas['AlbumNeighbourOut'] | null> {
  const { data } = await api.GET('/api/libraries/{library_id}/player/albums/{item_key}/neighbour', {
    params: { path: { library_id: libraryId, item_key: itemKey }, query: { direction, wrap } },
  })
  return data ?? null
}

export type Lyrics = Schemas['LyricsOut']

/** A song's loudness along it (dB), as measured; empty when it hasn't been. */
function fetchLevels(libraryId: number, itemKey: number): Promise<number[]> {
  return unwrap(
    api.GET('/api/libraries/{library_id}/player/tracks/{item_key}/levels', {
      params: { path: { library_id: libraryId, item_key: itemKey } },
    }),
  ).then((r) => r.levels)
}

/** How a song's intro rises and its ending falls (for smooth fades), as measured with its
 * levels; empty when they haven't been. */
export function fetchRamps(libraryId: number, itemKey: number): Promise<{ start: number[][]; end: number[][] }> {
  return unwrap(
    api.GET('/api/libraries/{library_id}/player/tracks/{item_key}/levels', {
      params: { path: { library_id: libraryId, item_key: itemKey } },
    }),
  ).then((r) => ({ start: r.start_ramp ?? [], end: r.end_ramp ?? [] }))
}

/** A song's loudness curve, for the progress lines (none while it loads, or when the track has
 * none). */
export function useLevels(libraryId: number | null, itemKey: number | undefined) {
  return useQuery({
    queryKey: ['player', libraryId, 'levels', itemKey],
    queryFn: () => fetchLevels(libraryId!, itemKey!),
    enabled: itemKey !== undefined && libraryId !== null,
    staleTime: Infinity,
    retry: false,
  })
}

/** A song's lyrics (timed by the word or the line, plain, or none). */
export function fetchLyrics(libraryId: number, itemKey: number): Promise<Lyrics> {
  return unwrap(
    api.GET('/api/libraries/{library_id}/player/tracks/{item_key}/lyrics', {
      params: { path: { library_id: libraryId, item_key: itemKey } },
    }),
  )
}

/** Look up a song's lyrics on LRCLIB now: what's found is kept for it. */
export function searchLyrics(libraryId: number, itemKey: number): Promise<Lyrics> {
  return unwrap(
    api.POST('/api/libraries/{library_id}/player/tracks/{item_key}/lyrics/search', {
      params: { path: { library_id: libraryId, item_key: itemKey } },
    }),
  )
}

/** Move an item to after another (null: to the start). */
export function moveInQueue(libraryId: number, queueId: number, itemId: number, afterItemId: number | null): Promise<Queue> {
  return unwrap(
    api.POST('/api/libraries/{library_id}/player/queues/{queue_id}/items/{item_id}/move', {
      params: { path: { library_id: libraryId, queue_id: queueId, item_id: itemId }, header: headers() },
      body: { after_item_id: afterItemId },
    }),
  )
}

/** Take an item out of the queue. */
export function removeFromQueue(libraryId: number, queueId: number, itemId: number): Promise<void> {
  return unwrap(
    api.DELETE('/api/libraries/{library_id}/player/queues/{queue_id}/items/{item_id}', {
      params: { path: { library_id: libraryId, queue_id: queueId, item_id: itemId }, header: headers() },
    }),
  ).then(() => undefined)
}

export type MoarPick = Schemas['MoarOut']

/** MOAR!: one more track like the playing one (by the person's MOAR! settings), put in by the
 * server right after it and MOAR!'s before it. 404: nothing new to add. */
export function queueMoar(libraryId: number, queueId: number): Promise<{ queue: Queue; added: MoarPick }> {
  return unwrap(
    api.POST('/api/libraries/{library_id}/player/queues/{queue_id}/moar', {
      params: { path: { library_id: libraryId, queue_id: queueId }, header: headers() },
    }),
  )
}

/** The DJ on what's playing (kept for the person): the server takes out the last one's tracks
 * still to come, and puts the new one's in after the playing track. */
export function setQueueDj(libraryId: number, queueId: number, dj: Schemas['QueueDjIn']['dj']): Promise<Queue> {
  return unwrap(
    api.PUT('/api/libraries/{library_id}/player/queues/{queue_id}/dj', {
      params: { path: { library_id: libraryId, queue_id: queueId }, header: headers() },
      body: { dj },
    }),
  )
}

/** The playing station's dials or DJ, turned (only what's sent changes; nothing sent: just
 * more of it). With the dials, the tracks it picked after the next one go, and new ones come;
 * with just the DJ, only the last DJ's tracks go. */
export function tuneQueueStation(libraryId: number, queueId: number, turned: Schemas['StationTune']): Promise<Queue> {
  return unwrap(
    api.POST('/api/libraries/{library_id}/player/queues/{queue_id}/station', {
      params: { path: { library_id: libraryId, queue_id: queueId }, header: headers() },
      body: turned,
    }),
  )
}

export function fetchMoarSeen(libraryId: number): Promise<number> {
  return unwrap(api.GET('/api/libraries/{library_id}/player/moar/seen', { params: { path: { library_id: libraryId } } })).then(
    (r) => r.count,
  )
}

export function forgetMoar(libraryId: number): Promise<void> {
  return unwrap(api.DELETE('/api/libraries/{library_id}/player/moar/seen', { params: { path: { library_id: libraryId } } })).then(
    () => undefined,
  )
}
