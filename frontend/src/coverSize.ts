import { useStoredChoice } from './storedChoice'

/** How big covers are in a grid (Releases, the library, an artist's albums). */
export type CoverSize = 'small' | 'medium' | 'large'

export const COVER_SIZES: [CoverSize, string][] = [
  ['small', 'S'],
  ['medium', 'M'],
  ['large', 'L'],
]

const SIZES = COVER_SIZES.map(([s]) => s)

/** Pixels asked of the server for a cover at each size (sharp on high-density screens). */
export const COVER_PIXELS: Record<CoverSize, number> = { small: 256, medium: 256, large: 512 }

/** A grid's cover size, remembered in this browser under `key` (each page its own). */
export function useCoverSize(key: string): [CoverSize, (size: CoverSize) => void] {
  return useStoredChoice(key, SIZES, 'medium')
}
