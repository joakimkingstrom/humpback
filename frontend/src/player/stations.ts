import type { GuestDj, RadioStation, StationRules, StationSpec } from '../api/radio'

/**
 * Words for stations, in one place (working names: rename them here).
 */

export const DJ_NAMES: Record<StationSpec['dj'], string> = {
  none: 'No DJ',
  bridge: 'The bridge',
  arc: 'Energy arc',
}

export const DJ_ABOUT: Record<StationSpec['dj'], string> = {
  none: 'Each track usually sounds like the one before, with the occasional surprise from anywhere in the library.',
  bridge: 'As above, and between tracks that are very different it adds one to five tracks to bridge the gap.',
  arc: 'The energy builds for 30 minutes, then winds down for 15, and repeats.',
}

/** The bridge on what's playing (not a station: there's no "as that" before it). */
export const GUEST_BRIDGE_ABOUT = 'Between tracks that are far apart, the DJ adds one to five that bridge the gap.'

/** A station's DJs. */
export const OUR_DJS: StationSpec['dj'][] = ['none', 'bridge', 'arc']
/** A DJ on what's playing (not a station): the energy arc needs a station, it picks by energy. */
export const GUEST_DJS: GuestDj[] = ['bridge']

export const SOURCE_NAMES: Record<StationSpec['source']['kind'], string> = {
  library: 'The whole library',
  rediscover: 'Tracks you’ve forgotten',
  unheard: 'Tracks not heard in ten years',
  playlist: 'A playlist',
  artist: 'An artist',
  album: 'An album',
  song: 'A track',
}

/** What each source is, for its tooltip. */
export const SOURCE_ABOUT: Record<StationSpec['source']['kind'], string> = {
  library: 'Everything in your library, with the DJ going from track to track.',
  rediscover: 'Tracks you’ve rated 4½ stars or more but haven’t played for a year or more.',
  unheard: 'Tracks you last played ten years ago or more.',
  playlist: 'One of your playlists, with the DJ continuing from its tracks.',
  artist: 'An artist, then artists who sound like them.',
  album: 'An album, then albums like it.',
  song: 'A track, then tracks like it.',
}

/** What it plays from, in words. */
export function sourceText(spec: StationSpec): string {
  const s = spec.source
  if (s.kind === 'library' || s.kind === 'rediscover' || s.kind === 'unheard') return SOURCE_NAMES[s.kind]
  const name = s.name ?? SOURCE_NAMES[s.kind].replace(/^An? /, '')
  return s.kind === 'playlist' ? `The playlist ${name}` : `${name} and ${s.kind}s like ${s.kind === 'artist' ? 'them' : 'it'}`
}

/** The rules, in words (none when it's an ordinary radio). */
export function rulesText(rules: StationRules): string | null {
  const parts = [
    rules.queue === 'next' ? 'only the next track is shown' : rules.queue === 'hidden' ? 'nothing ahead is shown' : '',
    !rules.skip ? 'no skipping' : '',
    !rules.back ? 'no going back' : '',
  ].filter(Boolean)
  return parts.length ? parts.join(', ').replace(/^./, (c) => c.toUpperCase()) : null
}

/** A station in one line, for its tile: the DJ, the rules, which way it leans. */
export function stationLine(st: RadioStation): string {
  const lean = [
    st.dials.popularity < 0 ? 'deep cuts' : st.dials.popularity > 0 ? 'the hits' : '',
    (st.dials.rating ?? 0) > 0 ? 'favourites' : '',
    (st.dials.energy ?? 0) < 0 ? 'calm' : (st.dials.energy ?? 0) > 0 ? 'lively' : '',
    (st.dials.heavy ?? 0) < 0 ? 'soft' : (st.dials.heavy ?? 0) > 0 ? 'heavy' : '',
  ].filter(Boolean)
  return [st.instrument?.name ?? '', DJ_NAMES[st.dj], !st.rules.skip ? 'no skips' : '', ...lean].filter(Boolean).join(' · ')
}
