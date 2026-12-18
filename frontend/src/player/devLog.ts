/**
 * The player's log, for dev mode's panel (see private/dev-mode.md): what the player did and
 * why, a line each (a track starting, a fade planned, a skip, a track that couldn't be played),
 * the latest MOST of them. Kept whatever the mode: it's small, and there when the panel opens.
 */

export type LogLine = { at: number; text: string }

const MOST = 200
const lines: LogLine[] = []
const watchers = new Set<() => void>()

/** A line for the log, now. */
export function log(text: string) {
  lines.push({ at: Date.now(), text })
  if (lines.length > MOST) lines.splice(0, lines.length - MOST)
  for (const w of watchers) w()
}

/** The log, oldest first. */
export function playerLog(): readonly LogLine[] {
  return lines
}

/** `fn` called at each new line; returns what stops it. */
export function watchLog(fn: () => void): () => void {
  watchers.add(fn)
  return () => watchers.delete(fn)
}

/** The log as text, a line each with its time (for a bug report). */
export function logText(from: readonly LogLine[] = lines): string {
  return from.map((l) => `${clock(l.at)}  ${l.text}`).join('\n')
}

export function clock(at: number): string {
  const d = new Date(at)
  const two = (n: number) => String(n).padStart(2, '0')
  return `${two(d.getHours())}:${two(d.getMinutes())}:${two(d.getSeconds())}`
}

/** Seconds, one decimal ("4.2 s"). */
export const secs = (s: number) => `${s.toFixed(1)} s`

/** "Artist · Title", big to small. */
export const named = (item: { artist?: string | null; title: string } | null | undefined) =>
  item ? [item.artist, item.title].filter(Boolean).join(' · ') : 'a track'
