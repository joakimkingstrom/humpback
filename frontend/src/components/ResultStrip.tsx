import type { ReactNode } from 'react'
import { useSideways } from './widgetRoom'

/** Results in one row that scrolls sideways (drag, wheel or the arrows at either end). */
export function ResultStrip({ label, children }: { label: string; children: ReactNode }) {
  // The widgets' arrows: inside the row's edges, and only where there's more to see.
  const { list, ends, look, arrow } = useSideways(12, '38%')
  return (
    <div className="group/strip relative min-h-0 flex-1">
      <ul
        ref={list}
        aria-label={label}
        onScroll={look}
        onWheel={(e) => {
          // A mouse wheel scrolls the row sideways (a trackpad already does).
          if (Math.abs(e.deltaY) > Math.abs(e.deltaX)) e.currentTarget.scrollLeft += e.deltaY
        }}
        className="flex h-full gap-3 overflow-x-auto overflow-y-hidden px-1 pb-2"
      >
        {children}
      </ul>
      {ends.left && arrow('left')}
      {ends.right && arrow('right')}
    </div>
  )
}
