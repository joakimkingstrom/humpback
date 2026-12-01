import { useSyncExternalStore } from 'react'

/** Whether the now-playing view is open (and where its cover came from, to grow from there). */
type View = { open: boolean; from: DOMRect | null; panel: 'about' | 'lyrics' | null }

let view: View = { open: false, from: null, panel: null }
const listeners = new Set<() => void>()
const set = (next: Partial<View>) => {
  view = { ...view, ...next }
  listeners.forEach((l) => l())
}

export function openNowPlaying(from: Element | null = null) {
  set({ open: true, from: from?.getBoundingClientRect() ?? null })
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
