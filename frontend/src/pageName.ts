import { useEffect, useId, useSyncExternalStore } from 'react'

/** What names a page: its heading, its tab ("Scrobbles · History"), or what it's about (an
 * album's title). The most specific one there is names it. */
type Level = 'heading' | 'tab' | 'own'
const ORDER: Level[] = ['own', 'tab', 'heading']

const names = new Map<string, { name: string; level: Level }>()
const listeners = new Set<() => void>()

function current(): string | null {
  const all = [...names.values()]
  for (const level of ORDER) {
    const found = all.findLast((n) => n.level === level)
    if (found) return found.name
  }
  return null
}

let waiting = false
/** The window's title follows, once a page has come and the one before it has gone. */
function changed() {
  if (waiting) return
  waiting = true
  queueMicrotask(() => {
    waiting = false
    const name = current()
    document.title = name ? `${name} · Humpback` : 'Humpback'
    listeners.forEach((l) => l())
  })
}

/** Names the page that's open, in the window's title and for screen readers. */
export function usePageName(name: string | null | undefined, level: Level = 'own') {
  const id = useId()
  useEffect(() => {
    if (!name) return
    names.set(id, { name, level })
    changed()
    return () => {
      names.delete(id)
      changed()
    }
  }, [id, name, level])
}

/** As usePageName, beside a page's heading. */
export function PageName({ name, level }: { name: string | null | undefined; level?: Level }) {
  usePageName(name, level)
  return null
}

/** The open page's name. */
export function useCurrentPageName(): string | null {
  return useSyncExternalStore((l) => {
    listeners.add(l)
    return () => listeners.delete(l)
  }, current)
}
