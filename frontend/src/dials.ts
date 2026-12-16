import type { Schemas } from './api/client'
import { useSonicStatus } from './api/sonic'

/** The DJ dials (the playlist builder's, and a radio station's): each from -2 to 2, 0 no lean. */

export type DialValues = Required<Schemas['Dials']>
export const NO_DIALS: DialValues = { popularity: 0, rating: 0, energy: 0, heavy: 0 }

export type DialName = keyof DialValues
export type DialInfo = { name: DialName; label: string; positions: [string, string, string, string, string] }

/** Each dial's five positions, -2 to 2, as words. */
export const DIALS: DialInfo[] = [
  { name: 'energy', label: 'Energy', positions: ['Very calm', 'Calmer', 'Any', 'Livelier', 'Loud as hell'] },
  { name: 'heavy', label: 'Heaviness', positions: ['Very soft', 'Softer', 'Any', 'Heavier', 'Heavy as hell'] },
  { name: 'popularity', label: 'Popularity', positions: ['Deep cuts', 'More deep cuts', 'Even', 'More hits', 'The hits'] },
  { name: 'rating', label: 'Your rating', positions: ['Lower rated', 'Lean lower', 'Even', 'Lean higher', 'Your favourites'] },
]

export function sameDials(a: Partial<DialValues>, b: Partial<DialValues>): boolean {
  return DIALS.every((d) => (a[d.name] ?? 0) === (b[d.name] ?? 0))
}

/** The dials to show, and whether Energy goes by the tracks' own sound yet. Heaviness has only
 * our own analysis of the tracks to go on, so it shows once that's in use (or when it's
 * already turned, so it can be turned back). */
export function useDials(libraryId: number | undefined, value: Partial<DialValues>): { dials: DialInfo[]; bySound: boolean } {
  const taught = useSonicStatus(libraryId).data?.dials ?? []
  return {
    dials: DIALS.filter((d) => d.name !== 'heavy' || taught.includes('heavy') || (value.heavy ?? 0) !== 0),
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
const PRESETS: Record<string, Omit<OwnDialInfo, 'slug'>> = {
  bright: { label: 'Brightness', positions: ['Very dark', 'Darker', 'Any', 'Brighter', 'Very bright'] },
  electronic: { label: 'Electronic', positions: ['Very acoustic', 'More acoustic', 'Any', 'More electronic', 'Very electronic'] },
  happy: { label: 'Mood', positions: ['Very sad', 'Sadder', 'Any', 'Happier', 'Very happy'] },
}

/** The dials beside the fixed ones that are in use, as dials to turn: the ready-made ones, and
 * the server's own (made on the Sonic page), each from its two ends' names. */
export function useOwnDials(libraryId: number | undefined): OwnDialInfo[] {
  const made = useSonicStatus(libraryId).data?.own_dials ?? []
  return made.map((d) => {
    if (d.preset && PRESETS[d.slug]) return { slug: d.slug, ...PRESETS[d.slug] }
    const [l, h] = [d.low.toLowerCase(), d.high.toLowerCase()]
    return { slug: d.slug, label: `${d.low} to ${h}`, positions: [`Very ${l}`, `More ${l}`, 'Any', `More ${h}`, `Very ${h}`] }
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
