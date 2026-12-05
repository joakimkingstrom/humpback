import { useQuery } from '@tanstack/react-query'
import { api, unwrap, type Schemas } from './client'

export type QueueItem = Schemas['QueueItemOut']
export type Queue = Schemas['QueueOut']
/** What to play (`shuffle` defaults to false). */
export type QueueSource = Omit<Schemas['QueueCreate'], 'shuffle'> & { shuffle?: boolean }
type TimelineState = Schemas['TimelineIn']['state']

const PLAYER_KEY = 'plekstender-player-id'

/** This browser's player id: Plex sees each browser as a player of its own. */
function playerId(): string {
  let id = localStorage.getItem(PLAYER_KEY)
  if (!id || !/^[A-Za-z0-9-]{8,64}$/.test(id)) {
    id = globalThis.crypto?.randomUUID?.() ?? `p-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`
    localStorage.setItem(PLAYER_KEY, id)
  }
  return id
}

const headers = () => ({ 'x-plekstender-player': playerId() })

/** Where the audio element gets a track from (through Plekstender, with seeking): the file as
 * it is, or converted to `target` (the person's quality, or a format the browser can't play). */
export function streamUrl(serverId: number, ratingKey: number, target: string | null = null): string {
  return `/api/servers/${serverId}/player/tracks/${ratingKey}/stream?player=${encodeURIComponent(playerId())}${target ? `&t=${target}` : ''}`
}

/** Where an Apple TV gets the person's tracks as now-playing screens (a signed key, for 12
 * hours): {base}/{rating_key}.mp4. */
export function airplayBase(serverId: number): Promise<string> {
  return unwrap(api.POST('/api/servers/{server_id}/airplay', { params: { path: { server_id: serverId } } })).then((r) => r.base)
}

export function createQueue(serverId: number, source: QueueSource): Promise<Queue> {
  return unwrap(
    api.POST('/api/servers/{server_id}/player/queues', {
      params: { path: { server_id: serverId }, header: headers() },
      body: { ...source, shuffle: source.shuffle ?? false },
    }),
  )
}

export function fetchQueue(serverId: number, queueId: number, center?: number, window = 30): Promise<Queue> {
  return unwrap(
    api.GET('/api/servers/{server_id}/player/queues/{queue_id}', {
      params: { path: { server_id: serverId, queue_id: queueId }, query: { center, window }, header: headers() },
    }),
  )
}

export function shuffleQueue(serverId: number, queueId: number, shuffle: boolean): Promise<Queue> {
  return unwrap(
    api.POST('/api/servers/{server_id}/player/queues/{queue_id}/shuffle', {
      params: { path: { server_id: serverId, queue_id: queueId }, header: headers() },
      body: { shuffle },
    }),
  )
}

export function addToQueue(serverId: number, queueId: number, ratingKeys: number[], afterItemId: number | null): Promise<Queue> {
  return unwrap(
    api.POST('/api/servers/{server_id}/player/queues/{queue_id}/items', {
      params: { path: { server_id: serverId, queue_id: queueId }, header: headers() },
      body: { rating_keys: ratingKeys, after_item_id: afterItemId },
    }),
  )
}

export function sendTimeline(
  serverId: number,
  body: {
    queue_id: number
    item_id: number
    rating_key: number
    queue_version: number
    state: TimelineState
    time_ms: number
    duration_ms: number
  },
): Promise<void> {
  return unwrap(
    api.POST('/api/servers/{server_id}/player/timeline', {
      params: { path: { server_id: serverId }, header: headers() },
      body,
    }),
  ).then(() => undefined)
}

export type Station = Schemas['StationOut']

/** The library's radio stations (Library Radio, Deep Cuts, …). */
export function fetchStations(serverId: number): Promise<Station[]> {
  return unwrap(api.GET('/api/servers/{server_id}/player/stations', { params: { path: { server_id: serverId } } }))
}

/** An artist's, an album's or a song's radio: the station Plex keeps for it. */
/** The artist's album after (or before) this one, by release date (null: none). */
export async function fetchAlbumNeighbour(
  serverId: number,
  ratingKey: number,
  direction: 'next' | 'previous',
  wrap = false,
): Promise<Schemas['AlbumNeighbourOut'] | null> {
  const { data } = await api.GET('/api/servers/{server_id}/player/albums/{rating_key}/neighbour', {
    params: { path: { server_id: serverId, rating_key: ratingKey }, query: { direction, wrap } },
  })
  return data ?? null
}

export function fetchItemRadio(serverId: number, ratingKey: number): Promise<Station> {
  return unwrap(
    api.GET('/api/servers/{server_id}/player/radio/{rating_key}', { params: { path: { server_id: serverId, rating_key: ratingKey } } }),
  )
}

export type Lyrics = Schemas['LyricsOut']

/** A song's loudness along it (dB), from Plex's analysis; empty when it has none. */
function fetchLevels(serverId: number, ratingKey: number): Promise<number[]> {
  return unwrap(
    api.GET('/api/servers/{server_id}/player/tracks/{rating_key}/levels', {
      params: { path: { server_id: serverId, rating_key: ratingKey } },
    }),
  ).then((r) => r.levels)
}

/** A song's loudness curve, for the progress lines (none while it loads, or when Plex has
 * none). */
export function useLevels(serverId: number | null, ratingKey: number | undefined) {
  return useQuery({
    queryKey: ['player', serverId, 'levels', ratingKey],
    queryFn: () => fetchLevels(serverId!, ratingKey!),
    enabled: ratingKey !== undefined && serverId !== null,
    staleTime: Infinity,
    retry: false,
  })
}

/** A song's lyrics (timed by the word or the line, plain, or none). */
export function fetchLyrics(serverId: number, ratingKey: number): Promise<Lyrics> {
  return unwrap(
    api.GET('/api/servers/{server_id}/player/tracks/{rating_key}/lyrics', {
      params: { path: { server_id: serverId, rating_key: ratingKey } },
    }),
  )
}

/** Move an item to after another (null: to the start). */
export function moveInQueue(serverId: number, queueId: number, itemId: number, afterItemId: number | null): Promise<Queue> {
  return unwrap(
    api.POST('/api/servers/{server_id}/player/queues/{queue_id}/items/{item_id}/move', {
      params: { path: { server_id: serverId, queue_id: queueId, item_id: itemId }, header: headers() },
      body: { after_item_id: afterItemId },
    }),
  )
}

/** Take an item out of the queue. */
export function removeFromQueue(serverId: number, queueId: number, itemId: number): Promise<void> {
  return unwrap(
    api.DELETE('/api/servers/{server_id}/player/queues/{queue_id}/items/{item_id}', {
      params: { path: { server_id: serverId, queue_id: queueId, item_id: itemId }, header: headers() },
    }),
  ).then(() => undefined)
}

export type MoarPick = Schemas['MoarOut']

/** The song MOAR! adds after this one (by the person's MOAR! settings); 404: nothing new. */
export function fetchMoar(serverId: number, ratingKey: number, exclude: number[]): Promise<MoarPick> {
  return unwrap(
    api.POST('/api/servers/{server_id}/player/moar', {
      params: { path: { server_id: serverId } },
      body: { rating_key: ratingKey, exclude: exclude.slice(0, 500) },
    }),
  )
}

export function fetchMoarSeen(serverId: number): Promise<number> {
  return unwrap(api.GET('/api/servers/{server_id}/player/moar/seen', { params: { path: { server_id: serverId } } })).then((r) => r.count)
}

export function forgetMoar(serverId: number): Promise<void> {
  return unwrap(api.DELETE('/api/servers/{server_id}/player/moar/seen', { params: { path: { server_id: serverId } } })).then(
    () => undefined,
  )
}

export type PlexMix = Schemas['PlexMixOut']

/** Plex's own mixes for the library ("Mixes for you", as in Plexamp). */
export function usePlexMixes(serverId: number) {
  return useQuery({
    queryKey: ['player', serverId, 'mixes'],
    queryFn: () => unwrap(api.GET('/api/servers/{server_id}/player/mixes', { params: { path: { server_id: serverId } } })),
    staleTime: 10 * 60_000,
  })
}

/** A Plex mix's tracks, in order (to keep it as a playlist). */
export function fetchMixTracks(serverId: number, key: string): Promise<number[]> {
  return unwrap(api.GET('/api/servers/{server_id}/player/mixes/tracks', { params: { path: { server_id: serverId }, query: { key } } }))
}
