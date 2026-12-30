import type { CSSProperties } from 'react'

/** How tall an artist's picture is at the top of their page in Play (px), by the window's
 * width. (From the top of the page, behind the link back, and its foot fades away: so taller
 * than what's seen clearly.) */
export function heroBase(windowWidth: number, rem = 16): number {
  return Math.min(27 * rem, Math.max(18 * rem, windowWidth * 0.32))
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

/** Which part of a picture shows when the owner chose none (per cent). */
export const HERO_PART = 52

/**
 * How far down the room left over a header's picture is shown (per cent, as CSS's
 * `object-position` has it), for a picture `pictureHeight` tall at the header's width, in a
 * header `shownHeight` tall. `spot` is which part the owner chose: how far down the picture
 * the middle of the header's usual size is (0 to 1). A taller header grows from the same
 * spot, equally up and down, and past an edge of the picture only the other way. With no
 * spot: about the middle.
 */
export function heroPosition(pictureHeight: number, shownHeight: number, spot: number | null | undefined): number {
  const slack = pictureHeight - shownHeight
  if (slack <= 0) return 50
  if (spot === null || spot === undefined) return HERO_PART
  return (Math.min(Math.max(spot * pictureHeight - shownHeight / 2, 0), slack) / slack) * 100
}

/** How tall an artist's logo may be in the header (px, at the header's full width), by the
 * size chosen in Settings. */
export const HERO_LOGO = { small: 64, standard: 80, large: 144 } as const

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

/** A header picture is at least this wide (px): found ones, and what's left when zoomed in. */
export const HERO_MIN_WIDTH = 1000

/** The size a chosen picture is kept whole at, at most (px). */
export const HERO_WHOLE = 3840

/** How far a picture this wide can be zoomed into. */
export function heroMostZoom(width: number): number {
  return Math.max(1, Math.floor((Math.min(width, HERO_WHOLE) / HERO_MIN_WIDTH) * 100) / 100)
}

/**
 * The part of the whole picture a header is cut from (px of the picture): `zoom` times
 * closer, round `across` and `spot` as far as the edges allow, never taller for its width
 * than a header's picture may be. With no spot: nearer the top than the middle. (The
 * server cuts the same way: artist_art.window.)
 */
export function heroWindow(
  width: number,
  height: number,
  spot: number | null,
  zoom = 1,
  across = 0.5,
): { left: number; top: number; width: number; height: number } {
  const wide = Math.min(width, Math.max(1, width / Math.max(zoom, 1)))
  const left = Math.min(Math.max(across * width - wide / 2, 0), width - wide)
  const kept = Math.min(height, wide / HERO_WIDE)
  const slack = height - kept
  const top = spot === null ? slack * 0.3 : Math.min(Math.max(spot * height - kept / 2, 0), slack)
  return { left, top, width: wide, height: kept }
}

/** A soft shade round the name and the buttons on a header's picture, and nowhere else: put in
 *  an `isolate relative` box round them. (Not over the whole foot: that made a dark band.) */
export const HERO_SHADE = 'pointer-events-none absolute -inset-x-3 -top-3 bottom-0 -z-10 rounded-[2rem] bg-black/34 blur-[39px]'

/** How far below an artist's picture its mirrored copy carries on behind the page, fading out
 *  (px). */
export const HERO_REACH = 445
/** Where the picture's foot starts blurring, and where it starts fading (of its height). */
export const FOOT_BLUR = 0.65
const FOOT_FADE = 0.8

/** A mask from clear to solid (or `out`, solid to clear) between two heights, eased so there's
 *  no line where it starts. */
export function fade(from: string, to: string, out: boolean): CSSProperties {
  const stops = Array.from({ length: 9 }, (_, i) => {
    const t = i / 8
    const eased = t * t * (3 - 2 * t)
    return `rgb(0 0 0 / ${(out ? 1 - eased : eased).toFixed(3)}) calc(${from} + (${to} - ${from}) * ${t})`
  })
  return { maskImage: `linear-gradient(to bottom, ${stops.join(', ')})` }
}

/** The mirrored copy fading out below the picture, down to nothing: whatever is behind the page
 *  (its colour, the cover's colours, or covers) shows through, so there's no line where it ends.
 *  A tenth fainter over the first 60 px, then evenly less, on top of the eased fade. */
export const heroReach: CSSProperties = (() => {
  const steps = 16
  const settles = 60
  const stops = Array.from({ length: steps + 1 }, (_, i) => {
    const t = i / steps
    const y = t * HERO_REACH
    const eased = 1 - t * t * (3 - 2 * t)
    const less = y < settles ? (0.1 * y) / settles : 0.1 + (0.9 * (y - settles)) / (HERO_REACH - settles)
    return `rgb(0 0 0 / ${(eased * (1 - less)).toFixed(3)}) calc(100% - ${Math.round(HERO_REACH - y)}px)`
  })
  return { maskImage: `linear-gradient(to bottom, ${stops.join(', ')})` }
})()

/** The foot of a header's picture fading into what's behind it. */
export const heroFoot = fade(`${FOOT_FADE * 100}%`, '100%', true)
