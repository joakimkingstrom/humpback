import { useSyncExternalStore } from 'react'

/**
 * The equaliser: ten bands an octave apart and a preamp, in the player's own sound chain
 * (Web Audio, as loudness levelling is; see the engine).
 *
 * It's kept in this browser, not on the account: an equaliser is set for what the music comes
 * out of (this laptop's speakers, the headphones on that desk). Where the output's name is known
 * (in the desktop app; a browser only names them once the microphone's been allowed), each output
 * keeps its own: a new one starts from the browser's. Elsewhere it's one for the browser.
 */

/** Each band's centre (Hz). */
export const BANDS = [31, 62, 125, 250, 500, 1000, 2000, 4000, 8000, 16000] as const
/** How far a band, or the preamp, goes either way (dB). */
export const RANGE = 12

export type Equaliser = { on: boolean; preamp: number; gains: number[] }
export const FLAT: Equaliser = { on: false, preamp: 0, gains: BANDS.map(() => 0) }

/** Curves to start from (dB per band, low to high): flat, then by the music, then by what it
 * plays through. Starting points, kept within ±7 dB, to be moved to taste. */
export const PRESETS: { id: string; name: string; group?: string; gains: number[] }[] = [
  { id: 'flat', name: 'Flat', gains: [0, 0, 0, 0, 0, 0, 0, 0, 0, 0] },
  // By the music.
  { id: 'rock', name: 'Rock', group: 'Music', gains: [5, 4, 3, 1, -1, -1, 1, 3, 4, 4] },
  { id: 'metal', name: 'Metal', group: 'Music', gains: [4, 4, 2, -1, -3, -2, 1, 3, 4, 4] },
  { id: 'pop', name: 'Pop', group: 'Music', gains: [-1, 0, 2, 3, 4, 3, 2, 0, -1, -1] },
  { id: 'hip-hop', name: 'Hip-hop', group: 'Music', gains: [6, 5, 3, 1, -1, -1, 1, 1, 2, 3] },
  { id: 'rnb', name: 'R&B and soul', group: 'Music', gains: [4, 5, 4, 1, -1, -1, 1, 2, 3, 3] },
  { id: 'electronic', name: 'Electronic', group: 'Music', gains: [5, 4, 2, 0, -2, 0, 1, 3, 4, 5] },
  { id: 'jazz', name: 'Jazz', group: 'Music', gains: [3, 2, 1, 2, -1, -1, 0, 1, 2, 3] },
  { id: 'classical', name: 'Classical', group: 'Music', gains: [4, 3, 2, 1, -1, -1, 0, 2, 3, 4] },
  { id: 'acoustic', name: 'Acoustic and folk', group: 'Music', gains: [2, 2, 1, 1, 1, 1, 2, 3, 2, 1] },
  { id: 'country', name: 'Country', group: 'Music', gains: [2, 2, 1, 1, 0, 1, 2, 3, 3, 2] },
  { id: 'reggae', name: 'Reggae', group: 'Music', gains: [4, 4, 2, 0, -2, 0, 2, 3, 2, 1] },
  { id: 'spoken', name: 'Spoken word', group: 'Music', gains: [-4, -3, -1, 1, 3, 4, 4, 2, 0, -2] },
  // By what it plays through: low notes it can't play are left out (they'd only distort),
  // what it lacks is lifted, and what it overdoes is eased.
  { id: 'laptop', name: 'Laptop speakers', group: 'Speakers and headphones', gains: [-6, -3, 3, 3, 1, 0, 1, 2, 3, 2] },
  { id: 'phone', name: 'Phone or tablet speaker', group: 'Speakers and headphones', gains: [-7, -5, 1, 3, 2, 0, 1, 2, 2, 0] },
  { id: 'portable', name: 'Portable speaker', group: 'Speakers and headphones', gains: [-3, 0, 3, 3, 1, 0, 1, 2, 2, 1] },
  { id: 'smart', name: 'Smart speaker', group: 'Speakers and headphones', gains: [-2, -2, -1, 0, 0, 0, 1, 2, 2, 2] },
  { id: 'bookshelf', name: 'Bookshelf speakers', group: 'Speakers and headphones', gains: [0, 3, 3, 1, 0, 0, 0, 1, 1, 1] },
  { id: 'tv', name: 'TV or soundbar', group: 'Speakers and headphones', gains: [0, 3, 3, 1, -1, 1, 3, 3, 2, 1] },
  { id: 'car', name: 'Car', group: 'Speakers and headphones', gains: [2, 2, 0, -2, -2, 0, 1, 2, 2, 1] },
  { id: 'headphones', name: 'Over-ear headphones', group: 'Speakers and headphones', gains: [2, 2, 1, 0, -1, 0, 1, 1, 0, -1] },
  { id: 'earbuds', name: 'Earbuds', group: 'Speakers and headphones', gains: [4, 3, 1, 0, -1, 0, 1, 2, 0, -2] },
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

const KEY = 'humpback-equaliser'
/** Each output's own, by its name. */
const OUTPUTS_KEY = 'humpback-equaliser-outputs'
/** (Beyond this many outputs, the one set longest ago goes.) */
const MOST_OUTPUTS = 20

function read(key: string): unknown {
  try {
    return typeof localStorage === 'undefined' ? null : JSON.parse(localStorage.getItem(key) ?? 'null')
  } catch {
    return null
  }
}
function write(key: string, value: unknown) {
  try {
    localStorage.setItem(key, JSON.stringify(value))
  } catch {
    // (private browsing: it's as set until the page goes)
  }
}
function readOutputs(): Map<string, Equaliser> {
  const raw = read(OUTPUTS_KEY)
  const kept = new Map<string, Equaliser>()
  if (raw && typeof raw === 'object' && !Array.isArray(raw))
    for (const [name, eq] of Object.entries(raw)) if (name) kept.set(name, cleaned(eq))
  return kept
}

/** The browser's: for where the output isn't known, and where a new one starts. */
let general: Equaliser = cleaned(read(KEY))
let outputs = readOutputs()
/** The output the music comes out of, if its name is known. */
let output: string | null = null
let now: Equaliser = general
const watchers = new Set<(eq: Equaliser) => void>()
const outputWatchers = new Set<() => void>()

export const currentEqualiser = () => now
export const currentOutput = () => output

/** The output's own if it has one, otherwise the browser's. */
const pick = () => (output !== null && outputs.get(output)) || general

function changed(next: Equaliser) {
  if (next === now) return
  now = next
  for (const w of watchers) w(now)
}

/** Told of every change (the engine: it's what turns the bands). */
export function watchEqualiser(watcher: (eq: Equaliser) => void): () => void {
  watchers.add(watcher)
  return () => watchers.delete(watcher)
}

export function setEqualiser(next: Equaliser) {
  const eq = cleaned(next)
  if (output === null) {
    general = eq
    write(KEY, general)
  } else {
    // (Set last goes last: the first to go when there are too many.)
    outputs.delete(output)
    outputs.set(output, eq)
    while (outputs.size > MOST_OUTPUTS) outputs.delete(outputs.keys().next().value as string)
    write(OUTPUTS_KEY, Object.fromEntries(outputs))
  }
  now = eq
  for (const w of watchers) w(now)
}

/** The music's output changed (null: its name isn't known): its equaliser, from now on. */
export function setOutput(name: string | null) {
  output = name?.trim() || null
  // (Another tab may have set this output's since.)
  outputs = readOutputs()
  changed(pick())
  for (const w of outputWatchers) w()
}

export function useEqualiser(): Equaliser {
  return useSyncExternalStore(
    (changed) => watchEqualiser(changed),
    () => now,
  )
}

/** The output's name, if it's known (the card says whose equaliser it is). */
export function useOutput(): string | null {
  return useSyncExternalStore(
    (changed) => {
      outputWatchers.add(changed)
      return () => outputWatchers.delete(changed)
    },
    () => output,
  )
}
