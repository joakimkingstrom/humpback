import { useEffect, useState } from 'react'
import type { ArtStyle } from './api/playlistArt'

type Background = ArtStyle['background']

export const BACKGROUNDS: [Background, string][] = [
  ['solid', 'Solid'],
  ['gradient', 'Gradient'],
  ['radial', 'Glow'],
  ['pattern', 'Pattern'],
  ['covers', 'Album covers'],
  ['artist', 'Artist photo'],
]
/** Which of a style's colours its background uses (none for photos and album covers). */
export function coloursUsed(style: ArtStyle): number {
  if (style.background === 'solid') return 1
  if (style.background === 'pattern') return 2
  if (style.background === 'covers' || style.background === 'artist') return 0
  return 3
}

/** A value that settles a moment after it stops changing (so previews aren't drawn per key).
 * Give it text or a number: a new object each render never settles. */
export function useSettled<T>(value: T, ms = 350): T {
  const [settled, setSettled] = useState(value)
  useEffect(() => {
    const timer = window.setTimeout(() => setSettled(value), ms)
    return () => window.clearTimeout(timer)
  }, [value, ms])
  return settled
}

/** "2 rows, letters 132 px of 1000", or the warning for a name too long to read. */
export function fitText(preview: { fits: boolean; rows: number; font_px: number; shown: string }): string {
  if (!preview.fits) return `Too long to read: the image would say “${preview.shown}”.`
  return `${preview.rows === 1 ? 'One row' : `${preview.rows} rows`}, letters ${preview.font_px} px tall of 1000`
}
