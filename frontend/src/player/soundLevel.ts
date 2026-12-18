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
