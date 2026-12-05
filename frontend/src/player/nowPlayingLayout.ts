import { useSyncExternalStore } from 'react'

/** Now playing's sizes, as tuned on a 1920×1243 window: the cover 65% of the window's height
 * (at most 44% of its width), the track info at 125% and 72px between them. On any other window
 * the track info and the gap scale with the cover, so the three keep their sizes to each other. */
const COVER_HEIGHT = 0.65
const COVER_WIDTH = 0.44
const COVER_LEAST = 160
const INFO = 1.25
const GAP = 72
/** The cover on the 1920×1243 window those were tuned on. */
const COVER_TUNED = 1243 * COVER_HEIGHT
/** Below this the track info is too small to read (a small window): the cover gives way instead. */
const INFO_LEAST = 0.8

export type NowPlayingLayout = { cover: number; gap: number; info: number }

/** The cover's width, the gap after it and the track info's scale, for a window `w`×`h` with
 * the side panel `panel` pixels wide (0: shut). With the panel open, the cover, the gap, the track
 * info and the room either side all shrink to the share of the width that's left beside it. */
export function nowPlayingLayout(w: number, h: number, panel: number): NowPlayingLayout {
  const full = Math.max(COVER_LEAST, Math.min(h * COVER_HEIGHT, w * COVER_WIDTH))
  const share = panel > 0 && w > 0 ? Math.max(0, (w - panel) / w) : 1
  const grown = full / COVER_TUNED
  return {
    cover: Math.max(COVER_LEAST, full * share),
    gap: GAP * grown * share,
    info: Math.max(INFO_LEAST, INFO * grown * share),
  }
}

const subscribe = (f: () => void) => {
  window.addEventListener('resize', f)
  return () => window.removeEventListener('resize', f)
}
let last: [number, number] = [0, 0]
const read = () => {
  if (last[0] !== window.innerWidth || last[1] !== window.innerHeight) last = [window.innerWidth, window.innerHeight]
  return last
}

const SERVER: [number, number] = [1280, 800]

/** The window's width and height, kept up to date. */
export function useWindowSize(): [number, number] {
  return useSyncExternalStore(subscribe, read, () => SERVER)
}
