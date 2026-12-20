import { useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { JumpTo, type IndexEntry } from '../../components/AlbumFlow'
import { type CoverSize } from '../../coverSize'
import { ARTIST_GRIDS } from './shared'

/** How far above and below the window a grid's covers are asked for (px). */
const AHEAD = 600
/** What a sticky header covers at the top of the window (px): the row under it is the first in view. */
const UNDER_HEADER = 96

/** A grid of covers as long as the whole list: the ones not fetched yet are empty squares,
 * and `want` hears which positions are in view (so the scrollbar is the whole library's, and
 * any position can be jumped to). `index`: letters (or decades) to jump to, down the side. */
export function WindowGrid<T>({
  items,
  want,
  size,
  label,
  round = false,
  index,
  children,
}: {
  items: (T | null)[]
  want: (from: number, to: number) => void
  size: CoverSize
  label: string
  /** Round pictures (artists). */
  round?: boolean
  index?: IndexEntry[]
  children: (item: T) => ReactNode
}) {
  const list = useRef<HTMLUListElement>(null)
  // The first position in view (for the letter that's lit).
  const [top, setTop] = useState(0)
  const count = items.length
  useLayoutEffect(() => {
    const ul = list.current
    if (!ul || count === 0) return
    let frame = 0
    const measure = () => {
      frame = 0
      // Every row as tall as the first cover with its lines, so an empty square takes the
      // room its cover will.
      const height = (ul.firstElementChild?.firstElementChild as HTMLElement | null)?.offsetHeight ?? 0
      if (!height) return
      ul.style.gridAutoRows = `${height}px`
      const style = getComputedStyle(ul)
      const columns = Math.max(1, style.gridTemplateColumns.split(' ').length)
      const row = height + (parseFloat(style.rowGap) || 0)
      const box = ul.getBoundingClientRect()
      const from = Math.max(0, Math.floor((-box.top - AHEAD) / row)) * columns
      const to = Math.max(0, Math.ceil((window.innerHeight - box.top + AHEAD) / row)) * columns
      want(Math.min(from, count - 1), Math.min(to, count - 1))
      setTop(Math.min(count - 1, Math.max(0, Math.floor((UNDER_HEADER - box.top) / row)) * columns))
    }
    const soon = () => {
      if (!frame) frame = requestAnimationFrame(measure)
    }
    measure()
    const observer = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(soon)
    observer?.observe(ul)
    // (The first cover too: its lines can change height with the font, which the grid, at a
    // set row height, wouldn't show.)
    if (ul.firstElementChild?.firstElementChild) observer?.observe(ul.firstElementChild.firstElementChild)
    // (Whichever element scrolls: scroll events don't bubble, so they're caught on the way down.)
    window.addEventListener('scroll', soon, { capture: true, passive: true })
    window.addEventListener('resize', soon)
    return () => {
      cancelAnimationFrame(frame)
      observer?.disconnect()
      window.removeEventListener('scroll', soon, { capture: true })
      window.removeEventListener('resize', soon)
    }
  }, [count, size, want])
  const jump = (position: number) => list.current?.children[position]?.scrollIntoView?.({ block: 'start' })
  return (
    <div className="flex items-start gap-2">
      <ul ref={list} className={`${ARTIST_GRIDS[size]} min-w-0 flex-1`} aria-label={label}>
        {items.map((item, i) =>
          item ? (
            <li key={i} className="scroll-mt-24">
              <div>{children(item)}</div>
            </li>
          ) : (
            <li key={i} aria-hidden className="scroll-mt-24 [content-visibility:auto]">
              <div className={`aspect-square w-full bg-surface-2/60 ${round ? 'rounded-full' : 'rounded-lg'}`} />
            </li>
          ),
        )}
      </ul>
      {index && index.length > 1 && (
        <JumpTo
          vertical
          index={index}
          current={top}
          onJump={jump}
          className="sticky top-20 h-[calc(100dvh-13rem)] max-h-[40rem] shrink-0"
        />
      )}
    </div>
  )
}
