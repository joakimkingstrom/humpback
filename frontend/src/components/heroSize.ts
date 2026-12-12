/** How tall an artist's picture is at the top of their page in Play (px), by the window's
 * width: as `h-[clamp(12rem,30vw,21rem)]`. */
export function heroBase(windowWidth: number, rem = 16): number {
  return Math.min(21 * rem, Math.max(12 * rem, windowWidth * 0.3))
}

/** The middle size: this much taller than the usual one. */
const LARGER = 1.5

/**
 * The heights the picture can be shown at, smallest first: the usual one, half as tall again
 * when the whole picture is taller still, and the whole picture. When the whole picture is no
 * taller than that, just the usual one and the whole; when it's no taller than the usual one,
 * only that.
 */
export function heroSteps(width: number, base: number, natural: { w: number; h: number }): number[] {
  const whole = Math.round((width * natural.h) / natural.w)
  // (A few pixels more isn't another size.)
  if (whole <= base + 8) return [base]
  if (whole <= base * LARGER + 8) return [base, whole]
  return [base, Math.round(base * LARGER), whole]
}

/**
 * How far down the room left over a header's picture is shown (per cent, as CSS's
 * `object-position` has it), for a picture `pictureHeight` tall at the header's width, in a
 * header `shownHeight` tall. `spot` is which part the owner chose: how far down the picture
 * the middle of the header's usual size is (0 to 1). A taller header grows from the same
 * spot, equally up and down, and past an edge of the picture only the other way. With no
 * spot: nearer the top than the middle, as it always was.
 */
export function heroPosition(pictureHeight: number, shownHeight: number, spot: number | null | undefined): number {
  const slack = pictureHeight - shownHeight
  if (slack <= 0) return 50
  if (spot === null || spot === undefined) return 30
  return (Math.min(Math.max(spot * pictureHeight - shownHeight / 2, 0), slack) / slack) * 100
}

/** How tall an artist's logo may be in the header (px, at the header's full width), by the
 * size chosen in Settings. */
export const HERO_LOGO = { small: 64, standard: 96, large: 144 } as const

/** A header's picture is never taller for its width than this (as the library's own are). */
export const HERO_WIDE = 16 / 9

/** The size a step is, to remember (the middle one is "large"). */
export function heroSizeOf(steps: number[], at: number): HeroSize {
  return at === 0 ? 'standard' : at === steps.length - 1 ? 'whole' : 'large'
}

export type HeroSize = 'standard' | 'large' | 'whole'

/** Where a page starts, from the size chosen in Settings (the nearest the picture allows). */
export function heroStart(steps: number[], size: HeroSize): number {
  if (size === 'standard') return 0
  if (size === 'large') return Math.min(1, steps.length - 1)
  return steps.length - 1
}
