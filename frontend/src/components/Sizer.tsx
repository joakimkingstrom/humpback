import { useState, type PointerEvent as ReactPointerEvent } from 'react'
import { setWidth, useWidth, widthOf, WIDTHS, type Sizer as Which } from '../player/sidePanels'
import { Tooltip } from './Tooltip'

/** A panel's left edge (or the sidebar's right), to drag its width (or, focused, the arrow
 * keys); a double-click puts it back as it was. As in the Play mockup. */
export function Sizer({ which, label, edge = 'left' }: { which: Which; label: string; edge?: 'left' | 'right' }) {
  // (Dragged away from the panel, it's wider.)
  const out = edge === 'left' ? -1 : 1
  const width = useWidth(which)
  const [dragging, setDragging] = useState(false)
  const start = (e: ReactPointerEvent<HTMLDivElement>) => {
    if (e.button !== 0) return
    e.preventDefault()
    e.stopPropagation()
    const el = e.currentTarget
    const x0 = e.clientX
    const w0 = widthOf(which)
    el.setPointerCapture?.(e.pointerId)
    setDragging(true)
    document.body.classList.add('sizing')
    const move = (ev: PointerEvent) => setWidth(which, w0 + out * (ev.clientX - x0))
    const up = () => {
      setDragging(false)
      document.body.classList.remove('sizing')
      el.removeEventListener('pointermove', move)
      el.removeEventListener('pointerup', up)
      el.removeEventListener('pointercancel', up)
    }
    el.addEventListener('pointermove', move)
    el.addEventListener('pointerup', up)
    el.addEventListener('pointercancel', up)
  }
  return (
    <Tooltip
      content="Drag to resize (double-click: as it was)"
      className={`absolute inset-y-0 z-10 ${edge === 'left' ? 'left-0' : 'right-0'}`}
    >
      <div
        role="separator"
        aria-orientation="vertical"
        aria-label={label}
        aria-valuenow={width}
        aria-valuemin={WIDTHS[which].min}
        aria-valuemax={WIDTHS[which].max()}
        tabIndex={0}
        onPointerDown={start}
        onDoubleClick={() => setWidth(which, null)}
        onKeyDown={(e) => {
          if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return
          e.preventDefault()
          setWidth(which, widthOf(which) + out * (e.key === 'ArrowLeft' ? -24 : 24))
        }}
        className="group h-full w-[9px] cursor-col-resize touch-none focus-visible:outline-none"
      >
        <span
          className={`absolute inset-y-0 ${edge === 'left' ? 'left-0' : 'right-0'} w-[3px] bg-accent transition-opacity ${dragging ? 'opacity-85' : 'opacity-0 group-hover:opacity-85 group-focus-visible:opacity-85'}`}
        />
      </div>
    </Tooltip>
  )
}
