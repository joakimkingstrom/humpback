import { useSyncExternalStore } from 'react'
import { useDevMode } from './api/hooks'

/**
 * Dev mode's parts that can be turned off in the header's Dev mode menu, in this browser (see
 * private/dev-mode.md). Each is on until it's turned off. The sound level panel isn't one: it's
 * a setting (Show the sound level), kept with the person's others.
 */
export const DEV_OPTIONS = ['loudness', 'numbers'] as const
export type DevOption = (typeof DEV_OPTIONS)[number]

const KEY = 'dev-options-off'
const listeners = new Set<() => void>()

function read(): string {
  try {
    return localStorage.getItem(KEY) ?? ''
  } catch {
    return ''
  }
}

const off = (stored: string) => new Set(stored.split(',').filter(Boolean))

export function setDevOption(option: DevOption, on: boolean) {
  const now = off(read())
  if (on) now.delete(option)
  else now.add(option)
  try {
    localStorage.setItem(KEY, [...now].sort().join(','))
  } catch {
    // private browsing: not kept
  }
  for (const l of listeners) l()
}

function subscribe(change: () => void) {
  listeners.add(change)
  const storage = (e: StorageEvent) => e.key === KEY && change()
  window.addEventListener('storage', storage)
  return () => {
    listeners.delete(change)
    window.removeEventListener('storage', storage)
  }
}

/** Whether a dev mode part is turned on here (whatever dev mode is). */
export function useDevOptionOn(option: DevOption): boolean {
  const stored = useSyncExternalStore(subscribe, read, () => '')
  return !off(stored).has(option)
}

/** Whether to show a dev mode part: dev mode is on, and the part isn't turned off here. */
export function useDevPart(option: DevOption): boolean {
  const dev = useDevMode()
  const on = useDevOptionOn(option)
  return dev && on
}
