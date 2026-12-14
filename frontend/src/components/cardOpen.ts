import { useState } from 'react'

/** Whether a card is open, remembered in this browser under `key` (closed at first). */
export function useCardOpen(key: string | undefined): [boolean, () => void] {
  const storageKey = `card-open:${key}`
  const [open, setOpen] = useState(() => {
    if (!key) return true
    try {
      return localStorage.getItem(storageKey) === '1'
    } catch {
      return false
    }
  })
  const toggle = () =>
    setOpen((was) => {
      try {
        localStorage.setItem(storageKey, was ? '0' : '1')
      } catch {
        // private browsing: just for now
      }
      return !was
    })
  return [open, toggle]
}
