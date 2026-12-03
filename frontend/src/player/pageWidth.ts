import { useEffect, useSyncExternalStore } from 'react'

/**
 * Pages that can use the whole width (Tracks, Artists, Albums, an artist's, an album's): each has a
 * button for it, and each keeps its own choice in this browser. While one of them is open the
 * layout leaves out its usual most width.
 */
export type WidePage = 'tracks' | 'artist' | 'album' | 'artists' | 'albums'

const KEY = 'plekstender-wide-pages'
function load(): Partial<Record<WidePage, boolean>> {
  try {
    return JSON.parse(localStorage.getItem(KEY) ?? '{}') as Partial<Record<WidePage, boolean>>
  } catch {
    return {}
  }
}

let wide = load()
let open: WidePage | null = null
const listeners = new Set<() => void>()
const tell = () => listeners.forEach((l) => l())
const subscribe = (l: () => void) => {
  listeners.add(l)
  return () => listeners.delete(l)
}

/** Whether the page that's open uses the whole width (for the layout). */
export function useWideNow(): boolean {
  return useSyncExternalStore(subscribe, () => Boolean(open && wide[open]), () => false)
}

/** A page that can use the whole width: whether it does, and to change it. */
export function useWidePage(page: WidePage): [boolean, (on: boolean) => void] {
  useEffect(() => {
    open = page
    tell()
    return () => {
      if (open === page) open = null
      tell()
    }
  }, [page])
  const on = useSyncExternalStore(subscribe, () => Boolean(wide[page]), () => false)
  const set = (next: boolean) => {
    wide = { ...wide, [page]: next }
    try {
      localStorage.setItem(KEY, JSON.stringify(wide))
    } catch {
      // private browsing: just for now
    }
    tell()
  }
  return [on, set]
}

/** For the tests: as a new browser. */
export function resetWide() {
  wide = {}
  open = null
}
