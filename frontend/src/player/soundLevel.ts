/** The sound level panel's sums (see SoundLevelPanel). */

/** dB, one decimal, with a real minus sign. */
export const decibels = (db: number) => `${db < 0 ? '−' : ''}${Math.abs(db).toFixed(1)} dB`

/** A track's whole loudness (dB), from its levels along it: the mean of their power, as the
 * server takes it for the ramps. None without levels. */
export function wholeLevel(levels: number[] | undefined): number | null {
  if (!levels?.length) return null
  const power = levels.reduce((sum, db) => sum + 10 ** (db / 10), 0) / levels.length
  return power > 0 ? 10 * Math.log10(power) : null
}

// --- the live meter ---------------------------------------------------------------------------

/** The live meter's range (dB, full scale). */
export const METER_LOW_DB = -60
/** How long a peak is held before it falls (ms), and how fast the bars fall (dB a second). */
export const HOLD_MS = 1500
export const FALL_DB_PER_S = 24

/** A bar as it's drawn: up at once, down at FALL_DB_PER_S (as a meter's needle falls). */
export function fallTo(shown: number, now: number, ms: number): number {
  return now >= shown ? now : Math.max(now, shown - (FALL_DB_PER_S * ms) / 1000)
}

/** The peak held: a higher one at once; the same for HOLD_MS, then falling. */
export type Held = { db: number; since: number }
export function hold(held: Held, peak: number, at: number, ms: number): Held {
  if (peak >= held.db) return { db: peak, since: at }
  if (at - held.since < HOLD_MS) return held
  return { db: fallTo(held.db, peak, ms), since: held.since }
}

/** Where a level is along the meter (0 to 1). */
export const along = (db: number) => Math.min(1, Math.max(0, (db - METER_LOW_DB) / -METER_LOW_DB))

// --- where the panel is -----------------------------------------------------------------------

export type Spot = { x: number; y: number }

/** A panel moved to `spot` (its top left), kept inside the window with a margin. */
export function within(spot: Spot, size: { width: number; height: number }, view: { width: number; height: number }, margin = 8): Spot {
  const most = (room: number, length: number) => Math.max(margin, room - length - margin)
  return {
    x: Math.round(Math.min(Math.max(spot.x, margin), most(view.width, size.width))),
    y: Math.round(Math.min(Math.max(spot.y, margin), most(view.height, size.height))),
  }
}
