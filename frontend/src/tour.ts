import { useSyncExternalStore } from 'react'

/** The tours (components/Tour): Play's and Explore's. */
export type TourId = 'play' | 'explore'

let running: TourId | null = null
const listeners = new Set<() => void>()
const tell = () => listeners.forEach((l) => l())

export function startTour(id: TourId) {
  running = id
  tell()
}
export function endTour() {
  running = null
  tell()
}
/** The tour running, if one is. */
export function useTour(): TourId | null {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l)
      return () => listeners.delete(l)
    },
    () => running,
  )
}

export type Box = { top: number; left: number; width: number; height: number }
const GAP = 12 // between it and the bubble
export const EDGE = 12 // from the window's edges
const WIDTH = 320

/** Where the bubble goes: under what's lit, else over it, else beside it, else at the bottom. */
export function placeBubble(b: Box, height: number, vw = innerWidth, vh = innerHeight): { top: number; left: number; width: number } {
  const width = Math.min(WIDTH, vw - 2 * EDGE)
  const x = (v: number) => Math.max(EDGE, Math.min(v, vw - width - EDGE))
  const y = (v: number) => Math.max(EDGE, Math.min(v, vh - height - EDGE))
  const middle = x(b.left + b.width / 2 - width / 2)
  if (b.top + b.height + GAP + height <= vh - EDGE) return { top: b.top + b.height + GAP, left: middle, width }
  if (b.top - GAP - height >= EDGE) return { top: b.top - GAP - height, left: middle, width }
  if (b.left + b.width + GAP + width <= vw - EDGE) return { top: y(b.top + b.height / 2 - height / 2), left: b.left + b.width + GAP, width }
  if (b.left - GAP - width >= EDGE) return { top: y(b.top + b.height / 2 - height / 2), left: b.left - GAP - width, width }
  return { top: y(vh - height - EDGE), left: x(vw / 2 - width / 2), width }
}

