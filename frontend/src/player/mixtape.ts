import type { Schemas } from '../api/client'

/**
 * Mix tapes and burned CDs (as in the Play mockup): made from a playlist, as many tracks as
 * a 90-minute cassette (45 minutes a side, side A filled first) or a 74-minute CD-R holds;
 * written on by hand, in the colours picked. The same rules as the server's
 * (plekstender.sharing), and the look's choices, named here in one place.
 */

export type MixKind = 'tape' | 'cd'
export type MixLook = Schemas['MixLook']

export const SIDE_S = 45 * 60
export const CD_S = 74 * 60

/** The cassette's shell: its face, and its edges. */
export const SHELLS: Record<MixLook['shell'], [string, string, string]> = {
  clear: ['#d9dde3', '#a9b0ba', 'Clear'],
  cream: ['#e9e1cf', '#b8ad96', 'Cream'],
  black: ['#1d1d20', '#3b3b42', 'Black'],
  smoke: ['#5b6068', '#33363c', 'Smoke'],
  red: ['#b83a32', '#7e221d', 'Red'],
  blue: ['#2f5f9e', '#1d3f6c', 'Blue'],
}
export const DISCS: Record<MixLook['disc'], [string, string]> = {
  silver: ['#d4d8dd', 'Silver'],
  gold: ['#d9bf74', 'Gold'],
  white: ['#eeede8', 'White'],
}
/** The papers and pens to pick from (a colour of one's own is kept as #rrggbb). */
export const PAPERS: Record<string, [string, string]> = {
  white: ['#f6f4ee', 'White'],
  cream: ['#efe3c6', 'Cream'],
  kraft: ['#c9a878', 'Kraft'],
  blue: ['#dbe6ee', 'Blue'],
  rose: ['#f0d9d8', 'Rose'],
}
export const INKS: Record<string, [string, string]> = {
  black: ['#22222a', 'Black'],
  blue: ['#1f3a93', 'Blue'],
  red: ['#b3261e', 'Red'],
  green: ['#1e6b45', 'Green'],
  purple: ['#5b2a86', 'Purple'],
}
const isHex = (v: string) => /^#[0-9a-f]{6}$/i.test(v)
/** The paper's colour: a named one, or one's own. */
export const paperOf = (paper: string) => (isHex(paper) ? paper : (PAPERS[paper] ?? PAPERS.cream)[0])
/** The pen's colour: a named one, or one's own. */
export const inkOf = (ink: string) => (isHex(ink) ? ink : (INKS[ink] ?? INKS.blue)[0])
/** The handwritings that come with the app: the font, its name, its size and weight. */
export const HANDS: Record<string, [string, string, number, number]> = {
  caveat: ['Caveat', 'Caveat', 27, 600],
  marker: ['Permanent Marker', 'Marker', 20, 400],
  apple: ['Homemade Apple', 'Homemade Apple', 17, 400],
  indie: ['Indie Flower', 'Indie Flower', 22, 400],
  shadows: ['Shadows Into Light', 'Shadows Into Light', 24, 400],
  reenie: ['Reenie Beanie', 'Reenie Beanie', 30, 400],
}
/** A font offered in Settings as a handwriting: `font:<family>`. */
export const OWN_HAND = 'font:'
/** The note's handwriting (one of the app's, or a font offered in Settings): the font, its
 * name, its size and weight. */
export function handOf(hand: string): [string, string, number, number] {
  if (hand.startsWith(OWN_HAND)) {
    const family = hand.slice(OWN_HAND.length)
    return [family, family, 24, 400]
  }
  return HANDS[hand] ?? HANDS.caveat
}

const loaded = new Set<string>()
/** A font offered in Settings, from this server (`url`), for the browser to draw with. */
export function loadHand(family: string, url: string) {
  if (loaded.has(family) || typeof FontFace === 'undefined' || !document.fonts) return
  loaded.add(family)
  const face = new FontFace(family, `url("${url}")`)
  document.fonts.add(face)
  void face.load().catch(() => loaded.delete(family))
}

/** How a tape sounds (see tapeSound.ts). */
export const TAPE_SOUNDS: Record<MixLook['sound'], [string, string]> = {
  chrome: ['A new chrome tape', 'Clean, a little warm; barely a wobble'],
  played: ['Played a lot', 'Warmer, a softer top, the pitch drifting a little'],
  loved: ['A well-loved one', 'Fuzzy, wobbly, hissy; the odd dropout'],
}

export const DEFAULT_LOOK: MixLook = {
  title: '',
  note: '',
  message: '',
  hand: 'caveat',
  shell: 'cream',
  disc: 'silver',
  paper: 'cream',
  ink: 'blue',
  cover: 'half',
  sound: 'played',
}

/** How many songs go on side A: as many as the maker put there (`sideA`), or (a mix made
 * before the sides were chosen) as many as fit in its 45 minutes. */
export function sideSplit(seconds: number[], sideA: number | null = null): number {
  if (sideA !== null) return Math.max(0, Math.min(sideA, seconds.length))
  let total = 0
  for (let i = 0; i < seconds.length; i++) {
    if (total + seconds[i] > SIDE_S) return i
    total += seconds[i]
  }
  return seconds.length
}

const sum = (xs: number[]) => xs.reduce((a, x) => a + x, 0)

/** Whether the songs fit on the tape (each side 45 minutes) or the CD (74 minutes). */
export function fits(kind: MixKind, seconds: number[]): boolean {
  if (kind === 'cd') return sum(seconds) <= CD_S
  return sum(seconds.slice(sideSplit(seconds))) <= SIDE_S
}

/** What's left: on side B (a tape), or on the CD. */
export function room(kind: MixKind, seconds: number[]): number {
  return kind === 'cd' ? CD_S - sum(seconds) : SIDE_S - sum(seconds.slice(sideSplit(seconds)))
}

/** As many of a playlist's songs as fit, in its order (a tape: side A first, then side B). */
export function fill<T>(songs: T[], kind: MixKind, seconds: (song: T) => number): T[] {
  const out: T[] = []
  for (const song of songs) {
    if (!fits(kind, [...out, song].map(seconds))) break
    out.push(song)
  }
  return out
}

/** A tape's tracks with `sideA` of them on side A: how long each side is. */
export function sideLengths(seconds: number[], sideA: number): [number, number] {
  return [sum(seconds.slice(0, sideA)), sum(seconds.slice(sideA))]
}

/** `song` moved to place `at` (counted among all the tracks) on `to`'s side: the other
 * tracks keep their sides. Returns the tracks and how many are on side A. */
export function moveSide<T>(list: T[], sideA: number, song: T, at: number, to: 'A' | 'B'): { list: T[]; sideA: number } {
  const from = list.indexOf(song)
  if (from < 0) return { list, sideA }
  const rest = list.filter((x) => x !== song)
  let a = from < sideA ? sideA - 1 : sideA
  const where = to === 'A' ? Math.max(0, Math.min(at, a)) : Math.max(a, Math.min(at, rest.length))
  if (to === 'A') a += 1
  return { list: [...rest.slice(0, where), song, ...rest.slice(where)], sideA: a }
}

/** A tape's songs on one side: each with its place on the whole tape, and where it starts on
 * the side (in seconds). */
export function side(seconds: number[], which: 'A' | 'B', sideA: number | null = null): { n: number; start: number; length: number }[] {
  const k = sideSplit(seconds, sideA)
  const range = which === 'A' ? [0, k] : [k, seconds.length]
  let start = 0
  const out = []
  for (let n = range[0]; n < range[1]; n++) {
    out.push({ n, start, length: seconds[n] })
    start += seconds[n]
  }
  return out
}

/** Where on a side the tape is: which song, and how far into it (null: past the last song, the
 * blank tape to the end of the side). */
export function where(seconds: number[], which: 'A' | 'B', pos: number, sideA: number | null = null): { n: number; at: number } | null {
  for (const s of side(seconds, which, sideA)) if (pos < s.start + s.length) return { n: s.n, at: Math.max(0, pos - s.start) }
  return null
}

/** The tape's counter: mm:ss. */
export function counter(pos: number): string {
  const s = Math.max(0, Math.floor(pos))
  return `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`
}

/** m:ss. */
export function minutes(seconds: number): string {
  const s = Math.max(0, Math.round(seconds))
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`
}
