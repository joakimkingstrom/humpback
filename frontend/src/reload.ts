import type { QueryClient } from '@tanstack/react-query'
import { useSyncExternalStore } from 'react'
import { api, unwrap } from './api/client'
import { keys } from './api/hooks'
import { handOver } from './player/engine'
import { BUILD_VERSION, wasUpdated } from './version'

/**
 * Reload that keeps the music going (the desktop app's Reload, ⌘R, and its header's button).
 *
 * - **The same version on the server:** everything on screen is fetched again, and the page is
 *   drawn afresh. The player, the queue and the sidebars go on as they were, music and all.
 * - **Plekstender's been updated** (or `fully`, ⇧⌘R): the new version has to load, so the whole
 *   page loads again, and the music carries on where it was. It pauses only while the page
 *   loads.
 */
export async function reloadPlay(qc: QueryClient, { fully = false }: { fully?: boolean } = {}): Promise<void> {
  if (reloading) return
  set({ reloading: true })
  try {
    const health = fully
      ? null
      : await qc.fetchQuery({ queryKey: keys.health, queryFn: () => unwrap(api.GET('/api/health')), staleTime: 0 }).catch(() => null)
    if (fully || wasUpdated(BUILD_VERSION, health?.version)) {
      handOver()
      page.reload()
      return
    }
    // (The page first, so what it shows is fetched afresh as it's drawn again.)
    set({ page: pageKey + 1 })
    await qc.invalidateQueries()
  } finally {
    set({ reloading: false })
  }
}

/** The whole page's reload (a seam for the tests: the browser's own can't be watched). */
export const page = { reload: () => window.location.reload() }

let reloading = false
let pageKey = 0
const listeners = new Set<() => void>()
function set(next: { reloading?: boolean; page?: number }) {
  reloading = next.reloading ?? reloading
  pageKey = next.page ?? pageKey
  listeners.forEach((l) => l())
}
const subscribe = (l: () => void) => {
  listeners.add(l)
  return () => {
    listeners.delete(l)
  }
}

/** Whether a reload is under way (its button turns). */
export function useReloading(): boolean {
  return useSyncExternalStore(subscribe, () => reloading)
}

/** Changes with each reload: the page is drawn afresh under a new key. */
export function usePageKey(): number {
  return useSyncExternalStore(subscribe, () => pageKey)
}
