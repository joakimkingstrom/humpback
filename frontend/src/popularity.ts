import { formatCompact } from './format'

const AMONG = {
  artist: 'the artist’s tracks',
  track: 'the library’s tracks',
  album: 'the library’s albums',
  // (Theirs is their top tracks’ listeners added up.)
  person: 'the library’s artists',
}

export type Among = keyof typeof AMONG

const listeners = (n: number) => `${formatCompact(n)} ${n === 1 ? 'listener' : 'listeners'}`

/** What a popularity bar says, in words: where it is among the rest, then who counted how many. */
export function describePopularity(
  value: number | null | undefined,
  among: Among,
  { lastfm, listenbrainz }: { lastfm?: number | null; listenbrainz?: number | null } = {},
): string {
  const share = Math.floor(value ?? 0)
  const where =
    value == null
      ? null
      : share < 1
        ? `Among the least popular of ${AMONG[among]}`
        : `More popular than about ${Math.min(99, share)}% of ${AMONG[among]}`
  const added = among === 'person' || among === 'album' ? ', top tracks added up' : ''
  return [where, lastfm ? `Last.fm: ${listeners(lastfm)}${added}` : null, listenbrainz ? `ListenBrainz: ${listeners(listenbrainz)}` : null]
    .filter(Boolean)
    .join('\n')
}
