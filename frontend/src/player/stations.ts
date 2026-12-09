import type { GuestDj, RadioStation, StationRules, StationSpec } from '../api/radio'

/**
 * Words for stations, in one place (working names: rename them here).
 */

export const DJ_NAMES: Record<StationSpec['dj'], string> = {
  none: 'No DJ',
  bridge: 'The bridge',
  arc: 'Energy arc',
  stretch: 'DJ Stretch',
  gemini: 'DJ Gemini',
  freeze: 'DJ Freeze',
  contempo: 'DJ Contempo',
  groupie: 'DJ Groupie',
}

export const DJ_ABOUT: Record<StationSpec['dj'], string> = {
  none: 'Each track mostly one that sounds like the last, and now and then one from anywhere.',
  bridge:
    'As that, with an expanded DJ Stretch: between tracks that are far apart it puts one to five that lead the way, and keeps them more varied than Stretch can.',
  arc: 'The energy builds for half an hour, then winds down for a quarter of one, and round again.',
  stretch: 'Wanders further afield: a sonic path of one to three tracks leads to each next one.',
  gemini: 'After each track, the one that sounds most like it.',
  freeze: 'Holds the mood: after each track, two more that sound like it.',
  contempo: 'After each track, one from the same era (its album’s year, give or take two), by someone else.',
  groupie: 'After each track, another by the same artist.',
}

/** The bridge on what's playing (not a station: there's no "as that" before it). */
export const GUEST_BRIDGE_ABOUT =
  'Like an expanded DJ Stretch: between tracks that are far apart it puts one to five that lead the way, and keeps them more varied than Stretch can.'

/** The DJs, in their groups: Plekstender's own, and the Plex DJs (as Plexamp has them). */
export const OUR_DJS: StationSpec['dj'][] = ['none', 'bridge', 'arc']
export const PLEX_DJS: GuestDj[] = ['stretch', 'gemini', 'freeze', 'contempo', 'groupie']
/** A DJ on what's playing (not a station): the energy arc needs a station, it picks by energy. */
export const GUEST_DJS: GuestDj[] = ['bridge', ...PLEX_DJS]

export const SOURCE_NAMES: Record<StationSpec['source']['kind'], string> = {
  library: 'The whole library',
  rediscover: 'Tracks you’ve forgotten',
  unheard: 'Tracks not heard in 10 years',
  playlist: 'A playlist',
  artist: 'An artist',
  album: 'An album',
  song: 'A track',
}

/** What each source is, for its tooltip. */
export const SOURCE_ABOUT: Record<StationSpec['source']['kind'], string> = {
  library: 'Everything in your library, the DJ going from track to track.',
  rediscover: "Tracks you rated 4½ stars or more but haven't played for a year.",
  unheard: 'Tracks you last played ten years ago or more (your history, scrobbles included).',
  playlist: 'One of your playlists, the DJ going on from its tracks.',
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
    rules.queue === 'next' ? 'only the next track shows' : rules.queue === 'hidden' ? 'nothing ahead shows' : '',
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
