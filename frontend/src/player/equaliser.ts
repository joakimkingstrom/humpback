import { useSyncExternalStore } from 'react'

/**
 * The equaliser: ten bands an octave apart and a preamp, in the player's own sound chain
 * (Web Audio, as loudness levelling is; see the engine).
 *
 * It's kept in this browser, not on the account: an equaliser is set for what the music comes
 * out of (this laptop's speakers, the headphones on that desk), and a browser is the nearest a
 * web page gets to that. (Which output is in use it can't tell without asking for the
 * microphone.)
 */

/** Each band's centre (Hz). */
export const BANDS = [31, 62, 125, 250, 500, 1000, 2000, 4000, 8000, 16000] as const
/** How far a band, or the preamp, goes either way (dB). */
export const RANGE = 12

export type Equaliser = { on: boolean; preamp: number; gains: number[] }
export const FLAT: Equaliser = { on: false, preamp: 0, gains: BANDS.map(() => 0) }

/** Curves to start from (dB per band, low to high). */
export const PRESETS: { id: string; name: string; gains: number[] }[] = [
  { id: 'flat', name: 'Flat', gains: [0, 0, 0, 0, 0, 0, 0, 0, 0, 0] },
  { id: 'bass', name: 'More bass', gains: [6, 5, 4, 2, 0, 0, 0, 0, 0, 0] },
  { id: 'less-bass', name: 'Less bass', gains: [-6, -5, -4, -2, 0, 0, 0, 0, 0, 0] },
  { id: 'treble', name: 'More treble', gains: [0, 0, 0, 0, 0, 0, 2, 4, 5, 6] },
  { id: 'voice', name: 'Voices forward', gains: [-3, -2, -1, 0, 2, 4, 4, 2, 0, -1] },
  { id: 'loudness', name: 'Quiet listening', gains: [6, 4, 2, 0, -1, -1, 0, 2, 4, 5] },
  { id: 'small', name: 'Small speakers', gains: [0, 4, 5, 3, 0, 0, 1, 2, 3, 2] },
]

const clamp = (n: unknown) => (typeof n === 'number' && Number.isFinite(n) ? Math.max(-RANGE, Math.min(RANGE, Math.round(n * 2) / 2)) : 0)

/** Whatever was kept, as an equaliser (anything odd in it is flat). */
export function cleaned(raw: unknown): Equaliser {
  const r = (raw ?? {}) as Partial<Equaliser>
  const gains = Array.isArray(r.gains) ? r.gains : []
  return { on: r.on === true, preamp: clamp(r.preamp), gains: BANDS.map((_, i) => clamp(gains[i])) }
}

/** The most it turns anything up (dB): its highest band, with the preamp. */
export const boost = (eq: Equaliser) => eq.preamp + Math.max(...eq.gains)

/** The preset a curve is, if it's one of them as it stands. */
export function presetOf(gains: number[]): string | null {
  return PRESETS.find((p) => p.gains.every((g, i) => g === gains[i]))?.id ?? null
}

const KEY = 'plekstender-equaliser'
function load(): Equaliser {
  try {
    return cleaned(JSON.parse(localStorage.getItem(KEY) ?? 'null'))
  } catch {
    return FLAT
  }
}

let now: Equaliser = typeof localStorage === 'undefined' ? FLAT : load()
const watchers = new Set<(eq: Equaliser) => void>()

export const currentEqualiser = () => now

/** Told of every change (the engine: it's what turns the bands). */
export function watchEqualiser(watcher: (eq: Equaliser) => void): () => void {
  watchers.add(watcher)
  return () => watchers.delete(watcher)
}

export function setEqualiser(next: Equaliser) {
  now = cleaned(next)
  try {
    localStorage.setItem(KEY, JSON.stringify(now))
  } catch {
    // (private browsing: it's as set until the page goes)
  }
  for (const w of watchers) w(now)
}

export function useEqualiser(): Equaliser {
  return useSyncExternalStore(
    (changed) => watchEqualiser(changed),
    () => now,
  )
}
