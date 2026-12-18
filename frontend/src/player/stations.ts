import type { GuestDj, RadioStation, StationRules, StationSpec } from '../api/radio'

/**
 * Words for stations, in one place (working names: rename them here).
 */

/** The DJs on what's playing (not a station: the energy arc needs a station, it picks by
 * energy), in the DJ menu's order. Named after the people around a band. */
export const GUEST_DJS: GuestDj[] = ['bridge', 'stretch', 'freeze', 'contempo', 'twofer', 'groupie', 'friends']

export const GUEST_DJ_NAMES: Record<GuestDj, string> = {
  bridge: 'The Roadie',
  stretch: 'The Stagehand',
  freeze: 'The Residency',
  contempo: 'The Revival Night',
  twofer: 'The Encore',
  groupie: 'The Groupie',
  friends: 'The Plus One',
}

/** What each does, in the DJ menu (on what's playing: there's no "as that" before it). */
export const GUEST_DJ_ABOUT: Record<GuestDj, string> = {
  bridge: 'Between tracks that are far apart, adds one to five that bridge the gap.',
  stretch: 'Between tracks that are far apart, adds one from halfway between them.',
  freeze: 'After each of your tracks, adds one that sounds like it.',
  contempo: 'After each of your tracks, adds one from the same few years.',
  twofer: 'After each of your tracks, adds another by the same artist.',
  groupie: 'After each of your tracks, adds one by an artist in their circle: similar artists, band members, and members’ other bands.',
  friends: 'After each of your tracks, adds one from your friends’ libraries.',
}

export const DJ_NAMES: Record<StationSpec['dj'], string> = {
  none: 'No DJ',
  ...GUEST_DJ_NAMES,
  arc: 'Energy arc',
}

export const DJ_ABOUT: Record<StationSpec['dj'], string> = {
  none: 'Each track usually sounds like the one before, with the occasional surprise from anywhere in the library.',
  bridge: 'As above, and between tracks that are very different it adds one to five tracks to bridge the gap.',
  stretch: 'As above, and between tracks that are very different it adds one from halfway between them.',
  freeze: 'As above, and after each track it adds one that sounds like it.',
  contempo: 'As above, and after each track it adds one from the same few years.',
  twofer: 'As above, and after each track it adds another by the same artist.',
  groupie:
    'As above, and after each track it adds one by an artist in their circle: similar artists, band members, and members’ other bands.',
  friends: 'As above, and after each track it adds one from your friends’ libraries.',
  arc: 'The energy builds for 30 minutes, then winds down for 15, and repeats.',
}

/** A station's DJs: any of them. */
export const OUR_DJS: StationSpec['dj'][] = ['none', ...GUEST_DJS, 'arc']

/** The DJs to choose from for a station: the Plus One only while friends' libraries are shown
 * (or it's the one it has). */
export function stationDjs(friends: boolean, current: StationSpec['dj']): StationSpec['dj'][] {
  return OUR_DJS.filter((dj) => dj !== 'friends' || friends || current === 'friends')
}

/** A station's DJ that plays along as on anything else (its tracks asked for as each of the
 * station's starts); null for none, and for the Roadie and the energy arc, which the radio
 * does itself as it picks. */
/** Said as a station starts while the sound analysis isn't available, when it has a DJ or
 * anything else that goes by the sound. */
export const NO_ANALYSIS_NOTE = 'Sound analysis isn’t available yet, so this station plays without its DJ and sound dials for now'
/** Why the DJs and the sound dials are greyed out. */
export const NO_ANALYSIS_ABOUT =
  'The DJs and the sound dials need Humpback’s sound analysis, which isn’t available yet. Your choices are kept and used again once it is.'

/** Whether a station goes by the sound analysis: a DJ, Heaviness or the server's own dials
 * turned, an instrument, or instruments left out. (Energy has the tracks' genres to go on too,
 * and the other dials don't need the sound.) Without the analysis those are left out. */
export function usesSound(spec: StationSpec): boolean {
  return (
    spec.dj !== 'none' ||
    (spec.dials.heavy ?? 0) !== 0 ||
    Object.values(spec.own_dials ?? {}).some((v) => v) ||
    Boolean(spec.instrument) ||
    (spec.without ?? []).length > 0
  )
}

export function playsAlong(dj: StationSpec['dj']): GuestDj | null {
  return dj === 'none' || dj === 'bridge' || dj === 'arc' ? null : dj
}

/** A DJ on what's playing, or null when it isn't one (kept in the browser from before). */
export function guestDjOf(value: string | null): GuestDj | null {
  return GUEST_DJS.find((dj) => dj === value) ?? null
}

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
