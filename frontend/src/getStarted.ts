import { useEffect, useSyncExternalStore } from 'react'

/** The Get started window asked for (by a library page's button: components/GetStarted). */
let asked = false
const listeners = new Set<() => void>()
const tell = () => listeners.forEach((l) => l())

export function openGetStarted() {
  asked = true
  tell()
}
export function closeGetStarted() {
  asked = false
  tell()
}
export function useGetStartedAsked(): boolean {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l)
      return () => listeners.delete(l)
    },
    () => asked,
  )
}

/** Get started put away unfinished (closed, or Later): which step it's at, for the bell,
 * which opens it again or stops it. Null: finished, or open. Said by components/GetStarted. */
export type GetStartedWaiting = { step: string; at: number; of: number } | null
let waiting: GetStartedWaiting = null
export function setGetStartedWaiting(next: GetStartedWaiting) {
  if (JSON.stringify(next) === JSON.stringify(waiting)) return
  waiting = next
  tell()
}
export function useGetStartedWaiting(): GetStartedWaiting {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l)
      return () => listeners.delete(l)
    },
    () => waiting,
  )
}

/** What keeps a step of Get started from being left forwards (an import under way, say),
 * by step: said by the step's own parts, with `useHoldStep`. */
let holds: Record<string, string> = {}
const holdListeners = new Set<() => void>()

export function holdStep(step: string, why: string | null) {
  if ((holds[step] ?? null) === why) return
  const next = { ...holds }
  if (why) next[step] = why
  else delete next[step]
  holds = next
  holdListeners.forEach((l) => l())
}
/** While mounted with a reason, Next waits on `step` (and says why). */
export function useHoldStep(step: string, why: string | null) {
  useEffect(() => {
    holdStep(step, why)
    return () => holdStep(step, null)
  }, [step, why])
}
export function useStepHolds(): Record<string, string> {
  return useSyncExternalStore(
    (l) => {
      holdListeners.add(l)
      return () => holdListeners.delete(l)
    },
    () => holds,
  )
}
