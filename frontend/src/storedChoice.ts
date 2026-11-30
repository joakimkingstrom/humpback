import { useState } from 'react'

/**
 * One of a few choices (a sort, a cover size), remembered in this browser under `key`. A
 * stored value that isn't one of `options` (any more) gives `fallback`.
 */
export function useStoredChoice<T extends string>(key: string, options: readonly T[], fallback: T): [T, (value: T) => void] {
  const [value, setValue] = useState<T>(() => {
    try {
      const stored = localStorage.getItem(key)
      return options.find((o) => o === stored) ?? fallback
    } catch {
      return fallback
    }
  })
  const change = (next: T) => {
    setValue(next)
    try {
      localStorage.setItem(key, next)
    } catch {
      // private browsing: just for now
    }
  }
  return [value, change]
}
