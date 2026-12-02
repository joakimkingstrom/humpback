import type { RadioStation, StationRules, StationSpec } from '../api/radio'

/**
 * Words for stations, in one place (working names: rename them here).
 */

export const DJ_NAMES: Record<StationSpec['dj'], string> = { none: 'No DJ', bridge: 'The bridge', arc: 'Energy arc' }

export const DJ_ABOUT: Record<StationSpec['dj'], string> = {
  none: 'Each song mostly one that sounds like the last, and now and then one from anywhere.',
  bridge: 'As that, and when two songs are far apart a few lead the way between them: one or two when they’re fairly close, up to five when far.',
  arc: 'The energy builds for half an hour, then winds down for a quarter of one, and round again.',
}

export const SOURCE_NAMES: Record<StationSpec['source']['kind'], string> = {
  library: 'The whole library',
  rediscover: 'Songs you’ve forgotten',
  playlist: 'A playlist',
  artist: 'An artist',
  album: 'An album',
  song: 'A song',
}

/** The pictures' colours (a station's `picture` picks one). */
export const STATION_COLOURS = ['#3987e5', '#d95926', '#199e70', '#c98500', '#8b5cf6', '#e24a8d']

export const stationColour = (picture: number) => STATION_COLOURS[Math.abs(picture) % STATION_COLOURS.length]

/** What it plays from, in words. */
export function sourceText(spec: StationSpec): string {
  const s = spec.source
  if (s.kind === 'library' || s.kind === 'rediscover') return SOURCE_NAMES[s.kind]
  const name = s.name ?? SOURCE_NAMES[s.kind].replace(/^An? /, '')
  return s.kind === 'playlist' ? `The playlist ${name}` : `${name} and ${s.kind}s like ${s.kind === 'artist' ? 'them' : 'it'}`
}

/** The rules, in words (none when it's an ordinary radio). */
export function rulesText(rules: StationRules): string | null {
  const parts = [
    rules.queue === 'next' ? 'only the next song shows' : rules.queue === 'hidden' ? 'nothing ahead shows' : '',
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
  ].filter(Boolean)
  return [DJ_NAMES[st.dj], !st.rules.skip ? 'no skips' : '', ...lean].filter(Boolean).join(' · ')
}
