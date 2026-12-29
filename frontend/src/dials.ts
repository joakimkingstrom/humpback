import type { Schemas } from './api/client'
import { useSonicStatus } from './api/sonic'

/** The DJ dials (the playlist builder's, and a radio station's): each from -2 to 2, 0 no lean. */

export type DialValues = Required<Schemas['Dials']>
export const NO_DIALS: DialValues = { popularity: 0, crowd: 0, rating: 0, energy: 0, heavy: 0 }

export type DialName = keyof DialValues
export type DialInfo = { name: DialName; label: string; positions: [string, string, string, string, string] }

/** Each dial's five positions, -2 to 2, as words. The two ends are the dial's own until the
 * owner gives them others (Sonic analysis: `withWords`). */
export const DIALS: DialInfo[] = [
  // (Energy is how fast and driven, not how loud.)
  { name: 'energy', label: 'Energy', positions: ['Zen', 'Sunday morning', 'Any', 'Third espresso', 'Techno Viking'] },
  { name: 'heavy', label: 'Heaviness', positions: ['Elevator music', 'Dinner party', 'Any', 'Neighbours knocking', 'Melt my face'] },
  {
    name: 'popularity',
    label: 'Popularity',
    positions: ['B-sides need love too', 'Crate digging', 'Any', 'Radio friendly', 'All the hits'],
  },
  // (How well known the artist is, by the size of the gigs they'd play.)
  { name: 'crowd', label: 'Crowd size', positions: ['Buskers', 'Will play for a pint', 'Any', 'Sells out the club', 'Arena rockers'] },
  { name: 'rating', label: 'Your rating', positions: ['Torture chamber', 'Second chances', 'Any', 'Old favourites', 'Simply the best'] },
]

export type DialWords = { low?: string | null; high?: string | null }

/** A dial's positions with the words the owner gave its two ends, where they gave any. */
export function withWords<P extends string[]>(positions: P, words: DialWords | undefined): P {
  const [low, ...rest] = positions
  const high = rest.pop()!
  return [words?.low || low, ...rest, words?.high || high] as P
}

export function sameDials(a: Partial<DialValues>, b: Partial<DialValues>): boolean {
  return DIALS.every((d) => (a[d.name] ?? 0) === (b[d.name] ?? 0))
}

/** The dials to show, and whether Energy goes by the tracks' own sound yet. Heaviness has only
 * our own analysis of the tracks to go on, so it shows once that's in use (or when it's
 * already turned, so it can be turned back). */
export function useDials(libraryId: number | undefined, value: Partial<DialValues>): { dials: DialInfo[]; bySound: boolean } {
  const status = useSonicStatus(libraryId).data
  const taught = status?.dials ?? []
  const words = status?.dial_words ?? {}
  return {
    dials: DIALS.filter((d) => d.name !== 'heavy' || taught.includes('heavy') || (value.heavy ?? 0) !== 0).map((d) => ({
      ...d,
      positions: withWords(d.positions, words[d.name]),
    })),
    bySound: taught.includes('energy'),
  }
}

/** The dials the owner has left off the DJ button (a playing station's dials): fixed ones by
 * name, the server's own by slug. One that's turned still shows, so it can be turned back. */
export function useTunerHidden(libraryId: number | undefined): string[] {
  return useSonicStatus(libraryId).data?.tuner_hidden ?? []
}

export type OwnDialInfo = { slug: string; label: string; positions: string[] }

/** The ready-made dials (every library has them), in words of their own. */
export const PRESETS: Record<string, Omit<OwnDialInfo, 'slug'>> = {
  bright: { label: 'Brightness', positions: ['I don’t like the sun', 'Overcast', 'Any', 'Sunny spells', 'First day of summer'] },
  electronic: { label: 'Electronic', positions: ['Fingers on strings', 'Campfire', 'Any', 'Synths welcome', 'Programmed, please'] },
  happy: { label: 'Mood', positions: ['Music is my therapist', 'Rainy day', 'Any', 'Spring in my step', 'Walking on clouds'] },
}

/** One of the server's own dials, in words: the ready-made ones' own, else from its two ends'
 * names. */
export function ownDialInfo(d: { slug: string; low: string; high: string; preset?: boolean }): OwnDialInfo {
  if (d.preset && PRESETS[d.slug]) return { slug: d.slug, ...PRESETS[d.slug] }
  const [l, h] = [d.low.toLowerCase(), d.high.toLowerCase()]
  return { slug: d.slug, label: `${d.low} to ${h}`, positions: [`Very ${l}`, `More ${l}`, 'Any', `More ${h}`, `Very ${h}`] }
}

/** The dials beside the fixed ones that are in use, as dials to turn: the ready-made ones, and
 * the server's own (made on the Sonic page), each from its two ends' names. */
export function useOwnDials(libraryId: number | undefined): OwnDialInfo[] {
  const status = useSonicStatus(libraryId).data
  const words = status?.dial_words ?? {}
  return (status?.own_dials ?? []).map((d) => {
    const info = ownDialInfo(d)
    return { ...info, positions: withWords(info.positions, words[d.slug]) }
  })
}

/** Whether the server's own dials are turned the same way (one at 0 is one not turned). */
export function sameOwnDials(a: Record<string, number> | undefined, b: Record<string, number> | undefined): boolean {
  const slugs = new Set([...Object.keys(a ?? {}), ...Object.keys(b ?? {})])
  return [...slugs].every((slug) => (a?.[slug] ?? 0) === (b?.[slug] ?? 0))
}

/** Only those that are turned (what's saved and sent). */
export const turnedOwnDials = (own: Record<string, number> | undefined) =>
  Object.fromEntries(Object.entries(own ?? {}).filter(([, turn]) => turn))

/** The grid the dials sit in, by how many there are. */
export const dialGrid = (count: number) => (count > 3 ? 'grid gap-4 sm:grid-cols-2' : 'grid gap-4 sm:grid-cols-3')
