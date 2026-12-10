/** Scroll the list a row is in (its nearest scrolling box, not the page) so the row is at its
 * top, under `below` pixels of whatever is stuck there (a sticky heading). */
export function scrollRowToTop(row: HTMLElement | null, below = 0): void {
  if (!row) return
  let box = row.parentElement
  while (box) {
    const { overflowY } = getComputedStyle(box)
    if ((overflowY === 'auto' || overflowY === 'scroll') && box.scrollHeight > box.clientHeight) break
    box = box.parentElement
  }
  if (!box) return
  box.scrollTop += row.getBoundingClientRect().top - box.getBoundingClientRect().top - below
}
