import { useSyncExternalStore } from 'react'
import type { Lyrics } from '../api/player'

/**
 * Karaoke and sing-along (as in docs/mockups/karaoke.html): which is open, and the song's timed
 * lyrics made into what they show: each line's start and end, each word's (by the word), and
 * the gaps long enough to count the singer in or to call instrumental.
 */

export type KaraokeMode = 'karaoke' | 'sing'
type Word = { t: number; e: number; text: string }
export type Line = { t: number; e: number; text: string; words: Word[] }

/** A line's end, when nothing else says: about as long as it takes to sing (a line timed only
 * by its start; longer lines longer). Too long, and the line's last words fill late. */
const lineLength = (text: string) => Math.max(1.8, Math.min(6, text.length * 0.11))
/** A word's length when the file only says when it starts: about as long as it takes to sing,
 * not up to the next word (across a pause or a breath it would crawl, and lag). */
const wordLength = (text: string) => Math.max(0.3, Math.min(1.6, text.length * 0.17))
/** Gaps longer than these (seconds): the dots count the singer in; it's called instrumental. */
const COUNT_IN_GAP = 6
const INSTRUMENTAL_GAP = 8

/** The timed lines (seconds), from lyrics timed by the word or the line; none otherwise. An
 * empty line in the file marks where the singing stops (it isn't shown). */
export function timeline(lyrics: Pick<Lyrics, 'kind' | 'lines'> | undefined, length = Infinity): Line[] {
  if (!lyrics || (lyrics.kind !== 'word' && lyrics.kind !== 'synced')) return []
  const timed = lyrics.lines.filter((l) => l.time_ms !== null && l.time_ms !== undefined).map((l) => ({ ...l, t: l.time_ms! / 1000 }))
  timed.sort((a, b) => a.t - b.t)
  const out: Line[] = []
  timed.forEach((l, i) => {
    const text = l.text.trim()
    if (!text) return
    const next = timed[i + 1]?.t ?? length
    const starts = (l.words ?? []).map((w) => w.time_ms / 1000)
    let e: number
    if (starts.length) {
      // The last word lasts as long as the others did, on average (a second or so at most).
      const spans = starts.slice(1).map((s, k) => s - starts[k])
      const last = spans.length ? Math.min(1.2, spans.reduce((a, x) => a + x, 0) / spans.length) : 1
      // (Or where the file says the last word ends.)
      const said = l.words![l.words!.length - 1].end_ms
      e = Math.min(next, said !== null && said !== undefined ? said / 1000 : starts[starts.length - 1] + Math.max(0.4, last))
    } else e = Math.min(next, l.t + lineLength(text))
    // Each word from when it starts to when it ends: the file's end, where it has one, else as
    // long as it takes to sing (never past the next word's start, nor the line's end).
    const words = (l.words ?? [])
      .map((w, k) => {
        const t = w.time_ms / 1000
        const next = Math.min(e, (l.words![k + 1]?.time_ms ?? e * 1000) / 1000)
        // (Many files end each word where the next starts: that says nothing about a pause
        // between them, so it's taken as no end at all. An end before the next start is.)
        const nextMs = l.words![k + 1]?.time_ms
        const said = w.end_ms !== null && w.end_ms !== undefined && !(nextMs !== undefined && Math.abs(nextMs - w.end_ms) <= 20)
        const end = said ? w.end_ms! / 1000 : t + wordLength(w.text.trim())
        return { t, e: Math.max(t + 0.05, Math.min(next, end)), text: w.text.trim() }
      })
      .filter((w) => w.text)
    out.push({ t: l.t, e: Math.max(e, l.t + 0.3), text, words })
  })
  return out
}

/** The line being sung, or the next one to be (-1: past the last). */
export function lineAt(lines: Line[], t: number): number {
  return lines.findIndex((l) => t < l.e)
}

/** How far through a word (or a line, timed by the line) the singing is: 0 to 1. */
export function filled(t: number, from: number, to: number): number {
  return Math.max(0, Math.min(1, (t - from) / Math.max(0.05, to - from)))
}

/** What karaoke shows at a time: its two slots (taking turns: even lines on top, odd below;
 * the line being sung in its slot, the next one waiting in the other), the dots counting in
 * (how many are left, 0 to 3), and whether it's an instrumental bit (the seconds to go). */
export function karaokeAt(
  lines: Line[],
  t: number,
): { slots: [number, number]; sung: number; dots: number; instrumental: number | null; title: boolean; done: boolean } {
  const cur = lineAt(lines, t)
  if (!lines.length || cur < 0) return { slots: [-1, -1], sung: -1, dots: 0, instrumental: null, title: false, done: lines.length > 0 }
  const line = lines[cur]
  const prevEnd = cur ? lines[cur - 1].e : 0
  const gap = line.t - prevEnd
  const waiting = t < line.t
  const title = cur === 0 && line.t > 4 && t < line.t - 3
  const counting = waiting && gap > COUNT_IN_GAP && line.t - t <= 3
  const dots = counting ? Math.min(3, Math.ceil(line.t - t)) : 0
  // In a long gap the lines go, and come back for the count-in.
  const away = (cur === 0 && title) || (cur > 0 && waiting && gap > COUNT_IN_GAP && line.t - t > 5)
  const instrumental = cur > 0 && waiting && gap > INSTRUMENTAL_GAP && !counting && t > prevEnd + 1 ? Math.ceil(line.t - t) : null
  if (away) return { slots: [-1, -1], sung: cur, dots, instrumental, title, done: false }
  const other = cur + 1 < lines.length ? cur + 1 : -1
  const slots: [number, number] = cur % 2 === 0 ? [cur, other] : [other, cur]
  return { slots, sung: cur, dots, instrumental, title, done: false }
}

/** Sing-along's rows: the lines, with a gap row (• • •) before any that comes after a long
 * gap (or a long intro). A gap row's `line` is the line it leads to. */
export function singRows(lines: Line[]): { gap: boolean; line: number }[] {
  const rows: { gap: boolean; line: number }[] = []
  lines.forEach((l, i) => {
    if (l.t - (i ? lines[i - 1].e : 0) > INSTRUMENTAL_GAP) rows.push({ gap: true, line: i })
    rows.push({ gap: false, line: i })
  })
  return rows
}

/** The row being sung: the line's own, or (before it, after a long gap) the gap row before it. */
export function singRowAt(rows: { gap: boolean; line: number }[], lines: Line[], t: number): number {
  const cur = lineAt(lines, t)
  if (cur < 0) return rows.length
  const gapRow = rows.findIndex((r) => r.gap && r.line === cur)
  if (gapRow >= 0 && t < lines[cur].t) return gapRow
  return rows.findIndex((r) => !r.gap && r.line === cur)
}

// --- which is open ----------------------------------------------------------------------------

let open: KaraokeMode | null = null
const listeners = new Set<() => void>()

/** What's open (null: neither). */
export function karaokeMode(): KaraokeMode | null {
  return open
}

export function openKaraoke(mode: KaraokeMode | null) {
  open = mode
  for (const l of listeners) l()
}

export function useKaraoke(): KaraokeMode | null {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l)
      return () => listeners.delete(l)
    },
    () => open,
    () => open,
  )
}
