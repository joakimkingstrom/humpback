/** The app used to be called Plekstender, and kept things in the browser under that name
 * (what was playing, the sidebar, the equaliser, this player's identity). They move to the
 * new name once, before anything reads them: main.tsx imports this first. */
const OLD = 'plekstender-'
const NEW = 'humpback-'

export function carryOver(store: Storage) {
  const old: string[] = []
  for (let i = 0; i < store.length; i++) {
    const key = store.key(i)
    if (key?.startsWith(OLD)) old.push(key)
  }
  for (const key of old) {
    const to = NEW + key.slice(OLD.length)
    const value = store.getItem(key)
    if (value !== null && store.getItem(to) === null) store.setItem(to, value)
    store.removeItem(key)
  }
}

try {
  carryOver(localStorage)
  carryOver(sessionStorage)
} catch {
  // Storage is closed to this page (private browsing, a blocked cookie jar): nothing to move.
}
