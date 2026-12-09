import { deleteSession, postSession, type SavedSession } from '../api/sessions'
import { NO_DIALS } from '../dials'
import { current, getPlayerState, playingSource, playingStation, resumeSession, stop, type StationSnapshot } from './engine'

/**
 * Sessions (Play): "Save this session" keeps what's playing for later (a week): Plex's queue,
 * the song and the place in it, and the songs from there on. The music stops. Resuming carries
 * on Plex's queue if Plex still has it (a radio goes on), or plays the saved songs; a station of
 * Plekstender's goes on from where it was.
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
    songs: s.items
      .slice(s.index, s.index + KEEP_SONGS)
      .map((x) => ({ rating_key: x.rating_key, title: x.title, artist: x.artist, thumb: x.thumb })),
    station: playingStation(),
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
    station: stationOf(saved.station),
  })
  await deleteSession(serverId, saved.id).catch(() => undefined)
}

/** A saved station, with what's left out filled in. */
function stationOf(st: SavedSession['station']): StationSnapshot | null {
  if (!st) return null
  return {
    id: st.id ?? null,
    name: st.name,
    spec: {
      source: { kind: 'library', ...st.spec.source },
      dj: st.spec.dj ?? 'bridge',
      left_out: st.spec.left_out ?? [],
      dials: { ...NO_DIALS, ...st.spec.dials },
      instrument: st.spec.instrument ?? null,
      without: st.spec.without ?? [],
    },
    rules: { queue: st.rules.queue ?? 'shown', skip: st.rules.skip ?? true, back: st.rules.back ?? true },
    played: st.played ?? [],
    elapsed_s: st.elapsed_s ?? 0,
  }
}

/** What it was, in a word or two: "Radio", "An album"… */
export function sessionKind(saved: Pick<SavedSession, 'source' | 'station'>): string {
  if (saved.station) return 'A station'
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
      return 'Tracks'
  }
}

const stampFormat = new Intl.DateTimeFormat(undefined, { weekday: 'short', day: 'numeric', month: 'short' })
const timeFormat = new Intl.DateTimeFormat(undefined, { hour: '2-digit', minute: '2-digit' })

/** "Tue 1 Dec · 23:40": the day, then the time. */
export function sessionStamp(iso: string): string {
  const d = new Date(iso)
  return `${stampFormat.format(d).replace(',', '')} · ${timeFormat.format(d)}`
}
