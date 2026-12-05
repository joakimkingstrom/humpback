/** How tall an artist's picture is at the top of their page in Play (px), by the window's
 * width: as `h-[clamp(12rem,30vw,21rem)]`. */
export function heroBase(windowWidth: number, rem = 16): number {
  return Math.min(21 * rem, Math.max(12 * rem, windowWidth * 0.3))
}

/** The middle size: this much taller than the usual one. */
export const LARGER = 1.5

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
