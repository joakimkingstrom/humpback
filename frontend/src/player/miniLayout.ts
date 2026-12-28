/**
 * The mini window's layout, by its size: just the cover when it's small, Now playing as on the
 * iPhone (upright, or on its side) in between, and the whole Now playing screen, with its
 * sidebar, when it's large. (As tuned in the mockup.)
 */
export type MiniLayout = 'small' | 'tall' | 'wide' | 'large'

export function miniLayout(w: number, h: number): MiniLayout {
  if (w < 260 || h < 200) return 'small'
  if (w >= 900 && h >= 480) return 'large'
  return w / h > 1.2 ? 'wide' : 'tall'
}

/** Under the cover, upright, from the top: the names, the curve, the buttons, and the least room
 * between the rows. Then the two that go when there isn't room: the rating, and the last row. */
const ROWS = 65 + 58 + 56
const GAP = 14
const STARS = 34
const EXTRAS = 28

/** Upright: how large the cover is, and which rows there's room for. The cover keeps a good part
 * of the width: first the rating goes for it, then the row of small buttons. */
export function tallLayout(w: number, h: number): { cover: number; stars: boolean; extras: boolean } {
  const left = (stars: boolean, extras: boolean) => h - ROWS - (stars ? STARS : 0) - (extras ? EXTRAS : 0) - 6 * GAP
  const most = w - 40
  const stars = left(true, true) >= w * 0.62
  const extras = stars || left(false, true) >= w * 0.5
  return { cover: Math.max(80, Math.min(most, left(stars, extras))), stars, extras }
}

/** On its side: the cover's size, and which rows fit beside it. */
export function wideLayout(w: number, h: number): { cover: number; stars: boolean; extras: boolean } {
  const cover = Math.min(h - 36, w * 0.46)
  return { cover, stars: w - cover - 64 >= 290, extras: h >= 240 }
}
