import { useSyncExternalStore } from 'react'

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
