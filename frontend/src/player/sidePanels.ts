import { useSyncExternalStore } from 'react'

/**
 * The panels beside the page (as in the Play mockup): the queue, and About and lyrics. The
 * queue's button shows it as a popover; pinned (a double-click on the button, or its pin) it
 * sits beside the page instead, and the button shows or hides it there. About and lyrics opens
 * from the bar's button and closes itself after 30 seconds unless it's pinned (its pin, or a
 * double-click). Their widths (and that of the panel in now playing) are dragged at their left
 * edge; Play's sidebar's, widened, at its right. All of it is remembered in this browser.
 */

export type InfoTab = 'about' | 'lyrics'
export type Panels = {
  queue: { pinned: boolean; shown: boolean }
  info: { pinned: boolean; shown: boolean; tab: InfoTab }
}
export type Sizer = 'queue' | 'info' | 'np' | 'sidebar'

const KEY = 'plekstender.side-panels'
const WIDTHS_KEY = 'plekstender.side-widths'
/** Each panel's width: as it starts, and the least and most it can be dragged to. */
export const WIDTHS: Record<Sizer, { start: number; min: number; max: () => number }> = {
  queue: { start: 340, min: 260, max: () => 560 },
  info: { start: 380, min: 300, max: () => 620 },
  np: { start: 384, min: 320, max: () => Math.min(760, (typeof window === 'undefined' ? 1280 : window.innerWidth) * 0.6) },
  // (Play's sidebar, widened: dragged at its right edge)
  sidebar: { start: 240, min: 200, max: () => 420 },
}
/** How long About and lyrics stays open unpinned (the line along its top runs down). */
export const INFO_SECONDS = 30

function read<T>(key: string, fallback: T): T {
  try {
    const raw = localStorage.getItem(key)
    return raw ? { ...fallback, ...JSON.parse(raw) } : fallback
  } catch {
    return fallback
  }
}
function write(key: string, value: unknown) {
  try {
    localStorage.setItem(key, JSON.stringify(value))
  } catch {
    // private browsing: just for now
  }
}

const START: Panels = { queue: { pinned: false, shown: false }, info: { pinned: false, shown: false, tab: 'about' } }
let panels: Panels = START
let widths: Partial<Record<Sizer, number>> = {}
let loaded = false
function load() {
  if (loaded) return
  loaded = true
  const saved = read<Panels>(KEY, START)
  // Unpinned, About and lyrics doesn't come back by itself.
  panels = { queue: { ...START.queue, ...saved.queue }, info: { ...START.info, ...saved.info, shown: Boolean(saved.info?.pinned && saved.info.shown) } }
  widths = read(WIDTHS_KEY, {})
}

const listeners = new Set<() => void>()
function set(next: Panels) {
  panels = next
  write(KEY, panels)
  for (const l of listeners) l()
}
const subscribe = (l: () => void) => {
  listeners.add(l)
  return () => listeners.delete(l)
}

export function getPanels(): Panels {
  load()
  return panels
}
export function usePanels(): Panels {
  load()
  return useSyncExternalStore(subscribe, () => panels, () => panels)
}

/** The queue pinned beside the page (unpinning hides it too). */
export function pinQueue(pinned: boolean) {
  load()
  set({ ...panels, queue: { pinned, shown: pinned } })
}
/** Pinned, the queue's button shows or hides it beside the page. */
export function showQueue(shown: boolean) {
  load()
  set({ ...panels, queue: { ...panels.queue, shown } })
}
export function showInfo(shown: boolean, pinned = getPanels().info.pinned) {
  set({ ...panels, info: { ...panels.info, shown, pinned } })
}
export function infoTab(tab: InfoTab) {
  load()
  set({ ...panels, info: { ...panels.info, tab, shown: true } })
}

// --- the widths --------------------------------------------------------------------------------

export function widthOf(k: Sizer): number {
  load()
  return widths[k] ?? WIDTHS[k].start
}
export function useWidth(k: Sizer): number {
  load()
  return useSyncExternalStore(subscribe, () => widths[k] ?? WIDTHS[k].start, () => WIDTHS[k].start)
}
/** A panel's width (kept between the least and most it can be); null: as it was. */
export function setWidth(k: Sizer, w: number | null) {
  load()
  const z = WIDTHS[k]
  widths = { ...widths }
  if (w === null) delete widths[k]
  else widths[k] = Math.round(Math.max(z.min, Math.min(z.max(), w)))
  write(WIDTHS_KEY, widths)
  for (const l of listeners) l()
}

/** For the tests: as a new browser. */
export function resetPanels() {
  loaded = false
  panels = START
  widths = {}
}
