import type { Schemas } from './api/client'

/** The DJ dials (the playlist builder's, and a radio station's): each from -2 to 2, 0 no lean. */

export type DialValues = Required<Schemas['Dials']>
export const NO_DIALS: DialValues = { popularity: 0, rating: 0, energy: 0 }

export type DialName = keyof DialValues

/** Each dial's five positions, -2 to 2, as words. */
export const DIALS: { name: DialName; label: string; positions: [string, string, string, string, string] }[] = [
  { name: 'energy', label: 'Energy', positions: ['Very calm', 'Calmer', 'Any', 'Livelier', 'Loud as hell'] },
  { name: 'popularity', label: 'Popularity', positions: ['Deep cuts', 'More deep cuts', 'Even', 'More hits', 'The hits'] },
  { name: 'rating', label: 'Your rating', positions: ['Lower rated', 'Lean lower', 'Even', 'Lean higher', 'Your favourites'] },
]

