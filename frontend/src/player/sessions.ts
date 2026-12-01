import { deleteSession, postSession, type SavedSession } from '../api/sessions'
import { current, getPlayerState, playingSource, resumeSession, stop } from './engine'

/**
 * Sessions (Play): "Save this session" keeps what's playing for later (a week): Plex's queue,
 * the song and the place in it, and the songs from there on. The music stops. Resuming carries
 * on Plex's queue if Plex still has it (a radio goes on), or plays the saved songs.
 */

const KEEP_SONGS = 50

/** Save what's playing, and stop. */
export async function saveThisSession(): Promise<SavedSession> {
  const s = getPlayerState()
  const item = current()
  if (!item || s.serverId === null || s.queueId === null) throw new Error('Nothing is playing.')
  const source = playingSource()
  const saved = await postSession(s.serverId, {
    label: s.label,
    source: source && { ...source, shuffle: source.shuffle ?? false },
    queue_id: s.queueId,
    item_id: item.item_id,
    position: Math.floor(s.position),
    songs: s.items.slice(s.index, s.index + KEEP_SONGS).map((x) => ({ rating_key: x.rating_key, title: x.title, artist: x.artist, thumb: x.thumb })),
  })
  stop()
  return saved
}

/** Carry on where it was (and forget it: it's what's playing now). */
export async function resumeSaved(serverId: number, saved: SavedSession): Promise<void> {
  await resumeSession(serverId, {
    queueId: saved.queue_id,
    itemId: saved.item_id,
    position: saved.position,
    label: saved.label ?? null,
    source: saved.source ?? null,
    songs: saved.songs.map((x) => x.rating_key),
  })
  await deleteSession(serverId, saved.id).catch(() => undefined)
}

/** What it was, in a word or two: "Radio", "An album"… */
export function sessionKind(saved: Pick<SavedSession, 'source'>): string {
  switch (saved.source?.kind) {
    case 'station':
      return 'A radio'
    case 'album':
      return 'An album'
    case 'playlist':
      return 'A playlist'
    case 'artist':
      return 'An artist'
    default:
      return 'Songs'
  }
}

const stampFormat = new Intl.DateTimeFormat(undefined, { weekday: 'short', day: 'numeric', month: 'short' })
const timeFormat = new Intl.DateTimeFormat(undefined, { hour: '2-digit', minute: '2-digit' })

/** "Tue 1 Dec · 23:40": the day, then the time. */
export function sessionStamp(iso: string): string {
  const d = new Date(iso)
  return `${stampFormat.format(d).replace(',', '')} · ${timeFormat.format(d)}`
}
