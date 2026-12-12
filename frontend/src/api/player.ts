import { useQuery } from '@tanstack/react-query'
import { api, unwrap, type Schemas } from './client'

export type QueueItem = Schemas['QueueItemOut']
export type Queue = Schemas['QueueOut']
/** What to play (`shuffle` defaults to false). */
export type QueueSource = Omit<Schemas['QueueCreate'], 'shuffle'> & { shuffle?: boolean }
type TimelineState = Schemas['TimelineIn']['state']

const PLAYER_KEY = 'humpback-player-id'

/** This browser's player id: Plex sees each browser as a player of its own. */
function playerId(): string {
  let id = localStorage.getItem(PLAYER_KEY)
  if (!id || !/^[A-Za-z0-9-]{8,64}$/.test(id)) {
    id = globalThis.crypto?.randomUUID?.() ?? `p-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`
    localStorage.setItem(PLAYER_KEY, id)
  }
  return id
}

const headers = () => ({ 'x-humpback-player': playerId() })

/** Where the audio element gets a track from (through Humpback, with seeking): the file as
 * it is, or converted to `target` (the person's quality, or a format the browser can't play). */
export function streamUrl(libraryId: number, ratingKey: number, target: string | null = null): string {
  return `/api/libraries/${libraryId}/player/tracks/${ratingKey}/stream?player=${encodeURIComponent(playerId())}${target ? `&t=${target}` : ''}`
}

/** Where an Apple TV gets the person's tracks as now-playing screens (a signed key, for 12
 * hours): {base}/{rating_key}.mp4. */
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

export function addToQueue(libraryId: number, queueId: number, ratingKeys: number[], afterItemId: number | null): Promise<Queue> {
  return unwrap(
    api.POST('/api/libraries/{library_id}/player/queues/{queue_id}/items', {
      params: { path: { library_id: libraryId, queue_id: queueId }, header: headers() },
      body: { rating_keys: ratingKeys, after_item_id: afterItemId },
    }),
  )
}

export function sendTimeline(
  libraryId: number,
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
    api.POST('/api/libraries/{library_id}/player/timeline', {
      params: { path: { library_id: libraryId }, header: headers() },
      body,
    }),
  ).then(() => undefined)
}

/** The artist's album after (or before) this one, by release date (null: none). */
export async function fetchAlbumNeighbour(
  libraryId: number,
  ratingKey: number,
  direction: 'next' | 'previous',
  wrap = false,
): Promise<Schemas['AlbumNeighbourOut'] | null> {
  const { data } = await api.GET('/api/libraries/{library_id}/player/albums/{rating_key}/neighbour', {
    params: { path: { library_id: libraryId, rating_key: ratingKey }, query: { direction, wrap } },
  })
  return data ?? null
}

export type Lyrics = Schemas['LyricsOut']

/** A song's loudness along it (dB), from Plex's analysis; empty when it has none. */
function fetchLevels(libraryId: number, ratingKey: number): Promise<number[]> {
  return unwrap(
    api.GET('/api/libraries/{library_id}/player/tracks/{rating_key}/levels', {
      params: { path: { library_id: libraryId, rating_key: ratingKey } },
    }),
  ).then((r) => r.levels)
}

/** A song's loudness curve, for the progress lines (none while it loads, or when Plex has
 * none). */
export function useLevels(libraryId: number | null, ratingKey: number | undefined) {
  return useQuery({
    queryKey: ['player', libraryId, 'levels', ratingKey],
    queryFn: () => fetchLevels(libraryId!, ratingKey!),
    enabled: ratingKey !== undefined && libraryId !== null,
    staleTime: Infinity,
    retry: false,
  })
}

/** A song's lyrics (timed by the word or the line, plain, or none). */
export function fetchLyrics(libraryId: number, ratingKey: number): Promise<Lyrics> {
  return unwrap(
    api.GET('/api/libraries/{library_id}/player/tracks/{rating_key}/lyrics', {
      params: { path: { library_id: libraryId, rating_key: ratingKey } },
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

/** The song MOAR! adds after this one (by the person's MOAR! settings); 404: nothing new. */
export function fetchMoar(libraryId: number, ratingKey: number, exclude: number[]): Promise<MoarPick> {
  return unwrap(
    api.POST('/api/libraries/{library_id}/player/moar', {
      params: { path: { library_id: libraryId } },
      body: { rating_key: ratingKey, exclude: exclude.slice(0, 500) },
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
