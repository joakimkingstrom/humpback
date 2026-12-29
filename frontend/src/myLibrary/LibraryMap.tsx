import { useEffect, useRef, useState, type PointerEvent, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { useReducedMotion } from '../motion'
import { MineMark } from './MineMark'
import { Sky, type SkyArtist, type SkyShown } from './sky'

/**
 * The library as a map: what's in it lit up, the rest dark. Pointing at an artist names them,
 * and says whether they're in it;
 * `onPick` is what a click on one does. `roomy`: it can be zoomed and moved about in (a wheel,
 * two fingers), for choosing on it.
 */
export function LibraryMap({
  artists,
  shown,
  onPick,
  roomy = false,
  names = true,
  className = '',
  children,
}: {
  artists: SkyArtist[]
  shown: SkyShown | null
  onPick?: (artist: SkyArtist) => void
  roomy?: boolean
  names?: boolean
  className?: string
  children?: ReactNode
}) {
  const box = useRef<HTMLDivElement>(null)
  const canvas = useRef<HTMLCanvasElement>(null)
  const sky = useRef<Sky | null>(null)
  const first = useRef(true)
  const calm = useReducedMotion()
  const [tip, setTip] = useState<{ x: number; y: number; artist: SkyArtist } | null>(null)
  // The fingers (or the button) down on it, and whether they've moved.
  const down = useRef(new Map<number, { x: number; y: number }>())
  const dragged = useRef(false)

  useEffect(() => {
    if (!canvas.current || !box.current) return
    const made = new Sky(canvas.current, { calm, names })
    const el = box.current
    sky.current = made
    first.current = true
    made.place(artists)
    made.size(el.clientWidth, el.clientHeight)
    const seen = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(() => made.size(el.clientWidth, el.clientHeight))
    seen?.observe(el)
    // (The genres' names are in the logo's font, which may still be on its way.)
    void document.fonts?.ready.then(() => made.draw())
    return () => {
      seen?.disconnect()
      made.end()
      sky.current = null
    }
  }, [artists, calm, names])

  useEffect(() => {
    if (!shown) return
    // (What's in it already is there at once, the first time; what changes then fills in.)
    sky.current?.show(shown, first.current)
    first.current = false
  }, [shown, artists, calm, names])

  useEffect(() => {
    const el = box.current
    if (!roomy || !el) return
    const wheel = (e: WheelEvent) => {
      e.preventDefault()
      const r = el.getBoundingClientRect()
      sky.current?.closer(Math.exp(-e.deltaY * (e.ctrlKey ? 0.01 : 0.002)), e.clientX - r.left, e.clientY - r.top)
    }
    el.addEventListener('wheel', wheel, { passive: false })
    return () => el.removeEventListener('wheel', wheel)
  }, [roomy])

  const at = (e: PointerEvent) => {
    const r = canvas.current!.getBoundingClientRect()
    return { x: e.clientX - r.left, y: e.clientY - r.top }
  }
  const point = (e: PointerEvent) => {
    const { x, y } = at(e)
    const a = sky.current?.near(x, y) ?? null
    sky.current?.hover(a)
    setTip(a && e.pointerType !== 'touch' ? { x: e.clientX, y: e.clientY, artist: a } : null)
    return a
  }
  const move = (e: PointerEvent) => {
    const was = down.current.get(e.pointerId)
    if (!was || !roomy) {
      point(e)
      return
    }
    const now = at(e)
    if (Math.hypot(now.x - was.x, now.y - was.y) > 4) dragged.current = true
    if (!dragged.current) return
    const other = [...down.current].find(([id]) => id !== e.pointerId)?.[1]
    if (other) {
      const gap = (p: { x: number; y: number }) => Math.max(1, Math.hypot(p.x - other.x, p.y - other.y))
      sky.current?.closer(gap(now) / gap(was), (now.x + other.x) / 2, (now.y + other.y) / 2)
    } else {
      sky.current?.move(now.x - was.x, now.y - was.y)
    }
    down.current.set(e.pointerId, now)
    setTip(null)
  }
  const gone = (e: PointerEvent) => {
    down.current.delete(e.pointerId)
    sky.current?.hover(null)
    setTip(null)
  }
  return (
    <div ref={box} className={`relative overflow-hidden rounded-xl border border-border bg-black ${className}`}>
      <canvas
        ref={canvas}
        aria-hidden
        className={`absolute inset-0 size-full ${roomy ? 'touch-none' : ''} ${onPick ? 'cursor-pointer' : ''}`}
        onPointerDown={(e) => {
          if (down.current.size === 0) dragged.current = false
          down.current.set(e.pointerId, at(e))
          if (roomy) e.currentTarget.setPointerCapture?.(e.pointerId)
        }}
        onPointerMove={move}
        onPointerUp={(e) => down.current.delete(e.pointerId)}
        onPointerCancel={gone}
        onPointerLeave={gone}
        onClick={(e) => {
          if (dragged.current) return
          const a = point(e as unknown as PointerEvent)
          if (a) onPick?.(a)
        }}
      />
      {children}
      {tip &&
        createPortal(
          <div
            aria-hidden
            style={{ left: Math.max(8, Math.min(window.innerWidth - 8, tip.x)), top: tip.y - 12 }}
            className="pointer-events-none fixed z-[60] max-w-xs -translate-x-1/2 -translate-y-full rounded-md border border-border bg-surface-2 px-2.5 py-1.5 text-xs text-text shadow-lg"
          >
            <p className="truncate">{tip.artist.style ? `${tip.artist.name} · ${tip.artist.style}` : tip.artist.name}</p>
            {shown && <MineMark inside={shown.inside.has(tip.artist.key)} />}
          </div>,
          document.body,
        )}
    </div>
  )
}
