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
export function useDials(serverId: number | undefined, value: Partial<DialValues>): { dials: DialInfo[]; bySound: boolean } {
  const taught = useSonicStatus(serverId).data?.dials ?? []
  return {
    dials: DIALS.filter((d) => d.name !== 'heavy' || taught.includes('heavy') || (value.heavy ?? 0) !== 0),
    bySound: taught.includes('energy'),
  }
}

/** The grid the dials sit in, by how many there are. */
export const dialGrid = (count: number) => (count > 3 ? 'grid gap-4 sm:grid-cols-2' : 'grid gap-4 sm:grid-cols-3')
