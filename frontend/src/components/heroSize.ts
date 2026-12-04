/** How tall an artist's picture is at the top of their page in Play (px), by the window's
 * width: as `h-[clamp(12rem,30vw,21rem)]`. */
export function heroBase(windowWidth: number, rem = 16): number {
  return Math.min(21 * rem, Math.max(12 * rem, windowWidth * 0.3))
}

/**
 * The heights the picture can be shown at, smallest first: today's, double that when the
 * whole picture is taller still, and the whole picture. When the whole picture is no taller
 * than double, just today's and the whole; when it's no taller than today's, only today's.
 */
export function heroSteps(width: number, base: number, natural: { w: number; h: number }): number[] {
  const whole = Math.round((width * natural.h) / natural.w)
  // (A few pixels more isn't another size.)
  if (whole <= base + 8) return [base]
  if (whole <= base * 2 + 8) return [base, whole]
  return [base, base * 2, whole]
}

export type HeroSize = 'standard' | 'large' | 'whole'

/** Where a page starts, from the size chosen in Settings (the nearest the picture allows). */
export function heroStart(steps: number[], size: HeroSize): number {
  if (size === 'standard') return 0
  if (size === 'large') return Math.min(1, steps.length - 1)
  return steps.length - 1
}
