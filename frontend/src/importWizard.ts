import { useSyncExternalStore } from 'react'

/**
 * The import's window (components/ImportWizard): open, put away in the bell, or closed.
 * Kept in this browser, so one that's under way is still there after the page is loaded
 * again; where it has got to is worked out from what's actually been done.
 */
type State = { open: boolean; minimised: boolean; doing?: string; working?: boolean }

const KEY = 'humpback-import'
const CLOSED: State = { open: false, minimised: false }
const OPEN: State = { open: true, minimised: false }
const AWAY: State = { open: true, minimised: true }

function kept(): State {
  try {
    const value = localStorage.getItem(KEY)
    return value === 'open' ? OPEN : value === 'minimised' ? AWAY : CLOSED
  } catch {
    return CLOSED
  }
}

let state = kept()
const listeners = new Set<() => void>()

function set(next: State) {
  state = next
  try {
    if (next.open) localStorage.setItem(KEY, next.minimised ? 'minimised' : 'open')
    else localStorage.removeItem(KEY)
  } catch {
    // (No storage: it lasts as long as the page.)
  }
  listeners.forEach((l) => l())
}

export const openImportWizard = () => set({ ...state, ...OPEN })
export const minimiseImportWizard = () => set({ ...state, ...AWAY })
export const closeImportWizard = () => set(CLOSED)

/** Where the import has got to, for the bell while it's put away (said by the window). */
export function tellImportDoing(doing: string, working: boolean) {
  if (state.doing === doing && state.working === working) return
  state = { ...state, doing, working }
  listeners.forEach((l) => l())
}

export function useImportWizard(): State {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l)
      return () => listeners.delete(l)
    },
    () => state,
  )
}
