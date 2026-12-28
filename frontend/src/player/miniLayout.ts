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

/** On its side, beside the cover: a line of text ("Playing from…"), a row of pills, and the least
 * and most room between the rows, which stay together, level with the cover's middle. */
const LINE = 18
const PILLS = 24
const LEAST = 5
const MOST = 16
/** No wider than this beside the cover, as in Now playing. */
const WIDEST = 520

export type WideLayout = {
  cover: number
  /** The rows beside the cover: how wide, and the room between them. */
  width: number
  gap: number
  stars: boolean
  extras: boolean
  /** "Playing from…", over the names. */
  from: boolean
  /** The rows of pills there's room for: the lyrics and the format, and whose song it is, when
   * it's a cover (`covers`), which goes first. */
  pills: boolean
  /** The stars go with the pills (else beside the buttons). */
  together: boolean
  coverNote: boolean
}

/** On its side: the cover's size, and which rows fit beside it. */
export function wideLayout(w: number, h: number, covers = false): WideLayout {
  const cover = Math.min(h - 36, w * 0.46)
  const width = Math.min(WIDEST, w - cover - 62)
  const extras = h >= 240
  let [tall, rows] = [ROWS + (extras ? EXTRAS : 0), extras ? 4 : 3]
  const add = (row: number) => {
    if (!extras || tall + row + rows * LEAST > h - 24) return false
    tall += row
    rows++
    return true
  }
  const from = add(LINE)
  const coverNote = covers && add(PILLS)
  const pills = width >= 230 && add(PILLS)
  const gap = Math.max(0, Math.min(MOST, Math.floor((h - 24 - tall) / (rows - 1))))
  return { cover, width, gap, stars: width >= 290, extras, from, pills, together: pills && width >= 350, coverNote }
}
