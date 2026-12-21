import type { ReactNode } from 'react'
import { ZONE_PX, type Drag } from './sidebarDrag'

/** Over the sidebar while something's dragged: it, lifted; where it would go; and the Pin
 * (when nothing's pinned) and Remove areas. */
export function SidebarDragOverlay({ drag, frame, pinZone }: { drag: Drag; frame: HTMLElement; pinZone: boolean }) {
  const top = frame.getBoundingClientRect().top
  const on = drag.target?.to
  const shape = drag.round ? 'rounded-full' : 'rounded-[5px]'
  return (
    <div aria-hidden className="pointer-events-none absolute inset-0 z-30">
      {pinZone && (
        <Zone kind="pin" on={on === 'pin'} className="top-12">
          <Icon d={PIN} />
          Pin
        </Zone>
      )}
      <div
        className="glass absolute inset-x-2.5 flex items-center gap-2.5 rounded-lg bg-surface/90 px-1.5 shadow-lg ring-1 ring-border"
        style={{ top: drag.y - top - drag.grab, height: 'var(--sb-row,56px)' }}
      >
        <span className={`block shrink-0 overflow-hidden bg-surface-2 size-[var(--sb-pic,46px)] ${shape}`}>
          {drag.pic && <img src={drag.pic} alt="" className="size-full object-cover" />}
        </span>
        <span className="truncate text-[length:var(--sb-title,13px)] font-medium">{drag.title}</span>
      </div>
      {drag.line !== null && <span className="absolute inset-x-3 z-10 h-0.5 rounded bg-accent" style={{ top: drag.line - 1 }} />}
      <Zone kind="remove" on={on === 'remove'} className="bottom-2">
        <Icon d={drag.from === 'pinned' ? UNPIN : TAKE_OFF} />
        {drag.from === 'pinned' ? 'Unpin' : 'Remove'}
      </Zone>
    </div>
  )
}

function Zone({ kind, on, className, children }: { kind: 'pin' | 'remove'; on: boolean; className: string; children: ReactNode }) {
  const look =
    kind === 'remove'
      ? on
        ? 'border-danger bg-danger/90 text-white'
        : 'border-danger/60 bg-surface/90 text-danger'
      : on
        ? 'border-accent bg-accent/90 text-bg'
        : 'border-accent/60 bg-surface/90 text-accent'
  return (
    <div
      data-drop-zone={kind}
      className={`glass absolute inset-x-2.5 flex items-center justify-center gap-2 rounded-lg border-2 border-dashed text-sm font-semibold transition-colors duration-150 starting:opacity-0 ${look} ${className}`}
      style={{ height: ZONE_PX }}
    >
      {children}
    </div>
  )
}

const TAKE_OFF = 'M6 6l12 12M18 6 6 18'
const UNPIN = 'M12 16v6M8 3h8l-1 6 3 4H6l3-4zM3 3l18 18'
const PIN = 'M12 16v6M8 3h8l-1 6 3 4H6l3-4z'

function Icon({ d }: { d: string }) {
  return (
    <svg
      viewBox="0 0 24 24"
      className="size-[18px]"
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <path d={d} />
    </svg>
  )
}
