/** Where each Stage or crate was (its album), by list, for coming back to it from an album:
 * kept for this browser tab. */
export type Spot = { key: number; index: number }
const spots = new Map<string, Spot>()
export function savedSpot(list: string): Spot | null {
  if (spots.has(list)) return spots.get(list)!
  try {
    const found = JSON.parse(sessionStorage.getItem(`album-flow:${list}`) ?? 'null') as Spot | null
    return found && typeof found.key === 'number' && typeof found.index === 'number' ? found : null
  } catch {
    return null
  }
}
/** Where the Stage or crate of this list was left (the album's position), to have its page
 * fetched at once. */
export function savedIndex(list: string): number | undefined {
  return savedSpot(list)?.index
}
export function saveSpot(list: string, spot: Spot) {
  spots.set(list, spot)
  try {
    sessionStorage.setItem(`album-flow:${list}`, JSON.stringify(spot))
  } catch {
    // private browsing: just for now
  }
}
