const numberFormat = new Intl.NumberFormat()
const compactFormat = new Intl.NumberFormat(undefined, { notation: 'compact', maximumFractionDigits: 1 })

export function formatCount(n: number): string {
  return numberFormat.format(n)
}

/** 4,266,293 → "4.3M" (for popularity / listener counts). */
const WORDS = ['zero', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten', 'eleven', 'twelve']

/** A count in a sentence: one to twelve in words, numerals from 13. */
export function formatCountInText(n: number): string {
  return Number.isInteger(n) && n >= 1 && n <= 12 ? WORDS[n] : formatCount(n)
}

export function formatCompact(n: number | null | undefined): string {
  return n === null || n === undefined ? '–' : compactFormat.format(n)
}

export function formatDuration(ms: number | null | undefined): string {
  if (!ms) return ''
  const total = Math.round(ms / 1000)
  const m = Math.floor(total / 60)
  const s = total % 60
  return `${m}:${String(s).padStart(2, '0')}`
}

/**
 * The years an artist has been active, short: "1968–75", "1981–" (still active), "1970–80, 1990–".
 * The end's century is left out when it's the start's; a single year is just that year.
 */
export function formatYearsActive(periods: { start: number; end: number | null }[]): string {
  return periods
    .map(({ start, end }) => {
      if (end === null) return `${start}–`
      if (end === start) return String(start)
      const short = Math.floor(end / 100) === Math.floor(start / 100)
      return `${start}–${short ? String(end % 100).padStart(2, '0') : end}`
    })
    .join(', ')
}

const relative = new Intl.RelativeTimeFormat(undefined, { numeric: 'auto' })
const UNITS: [Intl.RelativeTimeFormatUnit, number][] = [
  ['year', 365 * 24 * 3600],
  ['month', 30 * 24 * 3600],
  ['week', 7 * 24 * 3600],
  ['day', 24 * 3600],
  ['hour', 3600],
  ['minute', 60],
]

export function formatRelative(iso: string, now = Date.now()): string {
  const seconds = (new Date(iso).getTime() - now) / 1000
  for (const [unit, size] of UNITS) {
    if (Math.abs(seconds) >= size) return relative.format(Math.round(seconds / size), unit)
  }
  return 'just now'
}

const dayFormat = new Intl.DateTimeFormat(undefined, { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' })
const timeFormat = new Intl.DateTimeFormat(undefined, { hour: '2-digit', minute: '2-digit' })
const dateFormat = new Intl.DateTimeFormat(undefined, { day: 'numeric', month: 'short', year: 'numeric' })

/** "Wed, 18 Nov 2026" in the viewer's time zone. */
export function formatDay(iso: string): string {
  return dayFormat.format(new Date(iso))
}

/** "21:04" in the viewer's time zone. */
export function formatTime(iso: string): string {
  return timeFormat.format(new Date(iso))
}

/** "18 Nov 2026" */
export function formatDate(iso: string): string {
  return dateFormat.format(new Date(iso))
}

/** 1,234,000,000 → "1.2 GB" (powers of 1000, as macOS and most file managers count). */
export function formatBytes(bytes: number): string {
  const units = ['B', 'KB', 'MB', 'GB', 'TB', 'PB']
  let value = bytes
  let unit = 0
  while (value >= 1000 && unit < units.length - 1) {
    value /= 1000
    unit++
  }
  const digits = unit === 0 || value >= 100 ? 0 : 1
  return `${value.toLocaleString(undefined, { maximumFractionDigits: digits })} ${units[unit]}`
}

const TIME_UNITS: [string, number][] = [
  ['year', 525_960], // minutes in a year of 365.25 days
  ['month', 43_830], // a twelfth of that
  ['week', 10_080],
  ['day', 1_440],
  ['hour', 60],
  ['minute', 1],
]

/** How long something will take, roughly: "about 40 minutes", "about 9 hours", "about 2 days". */
export function formatAbout(seconds: number): string {
  const minutes = seconds / 60
  const whole = Math.max(1, Math.round(minutes))
  if (minutes < 90) return `about ${whole} ${whole === 1 ? 'minute' : 'minutes'}`
  const hours = minutes / 60
  if (hours < 48) return `about ${Math.round(hours)} hours`
  return `about ${Math.round(hours / 24)} days`
}

/** Listening time in its two biggest units: 5,400,000 ms → "1 h 30 m"; from a day in words,
 * as "1 w 5 d" takes some working out: "3 days 4 hours", "1 week 5 days", "4 months". A zero
 * second unit is left out. */
export function formatListeningTime(ms: number): string {
  const minutes = Math.round(ms / 60_000)
  const first = TIME_UNITS.findIndex(([, size]) => minutes >= size)
  if (first === -1 || first === TIME_UNITS.length - 1) return `${minutes} m`
  const [name, size] = TIME_UNITS[first]
  const [nextName, nextSize] = TIME_UNITS[first + 1]
  const said = (n: number, unit: string) =>
    unit === 'minute' || name === 'hour' ? `${n} ${unit[0]}` : `${formatCount(n)} ${unit}${n === 1 ? '' : 's'}`
  const whole = Math.floor(minutes / size)
  const rest = Math.floor((minutes - whole * size) / nextSize)
  return rest ? `${said(whole, name)} ${said(rest, nextName)}` : said(whole, name)
}

/** Change vs a previous value: "+12%", "−8%", or null when there's nothing to compare. */
export function formatChange(current: number, previous: number | null | undefined): string | null {
  if (!previous) return null
  const pct = Math.round(((current - previous) / previous) * 100)
  if (pct === 0) return '±0%'
  return pct > 0 ? `+${pct}%` : `−${Math.abs(pct)}%`
}

/** A share as a percentage that never reads 0% or 100% when it isn't quite. */
export function formatShare(part: number, whole: number): string {
  if (whole <= 0 || part <= 0) return '0%'
  const pct = (part / whole) * 100
  if (pct < 0.1) return '<0.1%'
  if (pct >= 100) return '100%'
  const shown = pct < 10 ? pct.toFixed(1) : String(Math.round(pct))
  return `${shown === '100' ? '99' : shown}%`
}

/** "A", "A and B", "A, B, and C" (an Oxford comma before the last of three or more). */
export function formatList(items: string[]): string {
  if (items.length <= 2) return items.join(' and ')
  return `${items.slice(0, -1).join(', ')}, and ${items.at(-1)}`
}

/** What a cover is of, from what's known: "A cover: the original by Radiohead · Creep", or
 * "A cover of ‘Creep’" when only the song is known (as MusicBrainz can leave it). */
export function describeCover(cover: { artist: string | null; title: string | null }): string {
  if (cover.artist) return `A cover: the original by ${[cover.artist, cover.title].filter(Boolean).join(' · ')}`
  return cover.title ? `A cover of ‘${cover.title}’` : 'A cover'
}

const VARIOUS = new Set(['various artists', 'various', 'va'])

/** Whether an artist's name is the one compilations go under (as the server tells them). */
export function isVariousArtists(title: string): boolean {
  return VARIOUS.has(title.trim().toLowerCase())
}

/** What says who an album is by. */
export type ByArtists = {
  artist_item_key?: number | null
  artist_title?: string | null
  /** A split release's artists (empty for any other album). */
  artists?: { item_key: number; title: string }[]
}

/** Who an album is by, in words: "Panopticon / Nechochwen" for a split release. */
export const albumBy = (album: ByArtists): string | null =>
  album.artists?.length ? album.artists.map((a) => a.title).join(' / ') : (album.artist_title ?? null)
