import { useSyncExternalStore } from 'react'

/** Whether the now-playing view is open (and where its cover came from, to grow from there). */
/** What the panel from the right edge shows. */
export type NowPlayingPanel = 'about' | 'lyrics' | 'queue' | 'broadcast'

type View = { open: boolean; from: DOMRect | null; panel: NowPlayingPanel | null }

let view: View = { open: false, from: null, panel: null }
const listeners = new Set<() => void>()
const set = (next: Partial<View>) => {
  view = { ...view, ...next }
  listeners.forEach((l) => l())
}

/** Opens it, growing from `from`; else (a key: O) from the cover in the bar or the mini player,
 * as a click on it does. */
export function openNowPlaying(from: Element | null = null) {
  const at = from ?? (typeof document === 'undefined' ? null : document.querySelector('[data-np-cover]'))
  set({ open: true, from: at?.getBoundingClientRect() ?? null })
}

export function closeNowPlaying() {
  set({ open: false })
}

export function setPanel(panel: View['panel']) {
  set({ panel })
}

export function useNowPlayingView(): View {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l)
      return () => listeners.delete(l)
    },
    () => view,
    () => view,
  )
}
