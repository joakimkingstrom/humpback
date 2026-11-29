import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type PointerEvent } from 'react'
import { Link, useNavigate } from 'react-router'
import { useReducedMotion } from '../motion'
import { Artwork } from './library'
import { RateStars } from './RateStars'
import { Tooltip } from './Tooltip'

/** What the browser needs of an album (as the library lists them). */
export type FlowAlbum = {
  rating_key: number
  title: string
  thumb?: string | null
  year?: number | null
  release_type?: string | null
  user_rating?: number | null
  artist_rating_key?: number | null
  artist_title?: string | null
}

export type FlowMode = 'flow' | 'crate'

/** How many covers either side of the current one are drawn (the rest aren't, so a big
 * library stays fast). */
const AROUND: Record<FlowMode, [number, number]> = { flow: [8, 8], crate: [2, 11] }
/** Wheel or trackpad travel, in pixels, to move one album. */
const WHEEL_STEP = 50
/** Load the next page when this close to the end of what's loaded. */
const NEAR_END = 20
const EASE = 'cubic-bezier(0.22, 0.8, 0.25, 1)'

/** The cover size for the room there is: the stage's width, kept between 160 and 340 px. */
function useCoverSide(mode: FlowMode, shown: boolean) {
  const ref = useRef<HTMLDivElement>(null)
  const [side, setSide] = useState(260)
  useLayoutEffect(() => {
    const el = ref.current
    if (!el) return
    const measure = () => {
      const w = el.clientWidth || 800
      setSide(Math.round(Math.min(340, Math.max(160, w * (mode === 'flow' ? 0.32 : 0.42)))))
    }
    measure()
    if (typeof ResizeObserver === 'undefined') return
    const observer = new ResizeObserver(measure)
    observer.observe(el)
    return () => observer.disconnect()
  }, [mode, shown])
  return [ref, side] as const
}

/** Cover Flow: the current album faces you; the others stand turned either side of it, on
 * a glossy floor. `d` is how far an album is from the current one (fractional while
 * dragging). */
function flowStyle(d: number, side: number): CSSProperties {
  const a = Math.min(1, Math.abs(d))
  const sign = Math.sign(d)
  const x = sign * (Math.abs(d) <= 1 ? a * side * 0.62 : side * 0.62 + (Math.abs(d) - 1) * side * 0.2)
  return {
    transform: `translateX(${x}px) translateZ(${-a * side * 0.55}px) rotateY(${-sign * a * 62}deg)`,
    zIndex: 1000 - Math.round(Math.abs(d) * 10),
  }
}

/** The crate: records standing in a box, the ones still to come leaning back behind the
 * current one, which is pulled up out of the box; the ones flipped past lie forward,
 * showing their backs. */
function crateStyle(d: number, side: number): CSSProperties {
  const gap = side * 0.07
  let angle: number
  let z: number
  let lift: number
  if (d >= 0) {
    // Leaning back against the ones behind, all at one angle (so they never cross); the
    // current one lifted a little.
    const t = Math.min(1, d)
    angle = 14
    z = -d * gap
    lift = (1 - t) * side * 0.06
  } else {
    // Flipped forward: falling towards you, into the box (below its front).
    const t = Math.min(1, -d)
    angle = 14 - t * 100
    z = t * gap
    lift = (1 - t) * side * 0.06
  }
  return {
    transform: `translateZ(${z}px) translateY(${-lift}px) rotateX(${angle}deg)`,
    zIndex: 1000 - Math.round(d * 10),
    opacity: d < -1 ? 0 : 1,
  }
}

/** Library → Albums as Cover Flow, or as a crate of records to flip through. Arrow keys,
 * the wheel or trackpad, dragging or swiping, or clicking an album move through them;
 * the current one opens with Enter or a click. */
export function AlbumFlow({
  serverId,
  albums,
  total,
  mode,
  hasMore,
  loadMore,
}: {
  serverId: number
  albums: FlowAlbum[]
  total: number
  mode: FlowMode
  hasMore: boolean
  loadMore: () => void
}) {
  const navigate = useNavigate()
  const reduced = useReducedMotion()
  const any = albums.length > 0
  const [stageRef, side] = useCoverSide(mode, any)
  const [index, setIndex] = useState(0)
  const [drag, setDrag] = useState<number | null>(null) // albums moved by the drag so far
  const last = albums.length - 1
  const current = Math.min(index, Math.max(0, last))
  const pos = Math.max(-0.4, Math.min(last + 0.4, current - (drag ?? 0)))
  const album = albums[current]

  const clamp = (to: number) => Math.max(0, Math.min(last, Math.round(to)))
  const go = (to: number) => setIndex(clamp(to))
  /** Moves from wherever it is by then (quick key presses or wheel turns all count). */
  const step = (by: number) => setIndex((i) => clamp(Math.min(i, last) + by))
  const stepRef = useRef(step)
  useEffect(() => {
    stepRef.current = step
  })

  // More of the library, before the end of what's loaded comes into view.
  useEffect(() => {
    if (hasMore && current >= albums.length - NEAR_END) loadMore()
  }, [current, albums.length, hasMore, loadMore])

  // The wheel moves through the albums (not the page) while over them.
  useEffect(() => {
    const el = stageRef.current
    if (!el) return
    let travel = 0
    let quietTimer: number | undefined
    const onWheel = (e: WheelEvent) => {
      const delta = Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : e.deltaY
      if (!delta) return
      e.preventDefault()
      travel += e.deltaMode === 1 ? delta * 40 : delta
      const steps = Math.trunc(travel / WHEEL_STEP)
      if (steps) {
        travel -= steps * WHEEL_STEP
        stepRef.current(steps)
      }
      window.clearTimeout(quietTimer)
      quietTimer = window.setTimeout(() => (travel = 0), 200)
    }
    el.addEventListener('wheel', onWheel, { passive: false })
    return () => {
      el.removeEventListener('wheel', onWheel)
      window.clearTimeout(quietTimer)
    }
  }, [stageRef, any])

  // Dragging or swiping: the albums follow the finger, and settle on the nearest one.
  const start = useRef<{ x: number; y: number; id: number; on: number | null; moved: boolean } | null>(null)
  const spacing = mode === 'flow' ? side * 0.28 : side * 0.22
  const onPointerDown = (e: PointerEvent<HTMLDivElement>) => {
    if (e.button !== 0) return
    const on = (e.target as HTMLElement).closest<HTMLElement>('[data-index]')
    start.current = { x: e.clientX, y: e.clientY, id: e.pointerId, on: on ? Number(on.dataset.index) : null, moved: false }
  }
  const onPointerMove = (e: PointerEvent<HTMLDivElement>) => {
    const s = start.current
    if (!s || s.id !== e.pointerId) return
    // Across for Cover Flow; up and down too in the crate (flipping towards you).
    const dx = e.clientX - s.x
    const dy = e.clientY - s.y
    const along = mode === 'crate' && Math.abs(dy) > Math.abs(dx) ? dy : dx
    if (!s.moved && Math.abs(along) < 6) return
    if (!s.moved) {
      s.moved = true
      e.currentTarget.setPointerCapture(e.pointerId)
    }
    setDrag(along / spacing)
  }
  const onPointerUp = (e: PointerEvent<HTMLDivElement>) => {
    const s = start.current
    start.current = null
    if (!s || s.id !== e.pointerId) return
    if (s.moved) {
      go(current - (drag ?? 0))
      setDrag(null)
    } else if (s.on !== null) {
      if (s.on === current) navigate(`/library/albums/${albums[s.on].rating_key}`)
      else go(s.on)
    }
  }
  const onPointerCancel = () => {
    start.current = null
    setDrag(null)
  }

  if (!album) return <p className="text-sm text-muted">No albums match.</p>

  const [before, after] = AROUND[mode]
  const shown: number[] = []
  for (let i = Math.max(0, Math.floor(pos) - before); i <= Math.min(last, Math.ceil(pos) + after); i++) shown.push(i)
  const transition = drag !== null || reduced ? 'none' : `transform 480ms ${EASE}`
  const height = mode === 'flow' ? side * 1.6 : side * 1.75

  return (
    <div className="space-y-4">
      <div
        ref={stageRef}
        role="region"
        aria-roledescription="carousel"
        aria-label={mode === 'flow' ? 'Albums, as Cover Flow' : 'Albums, as a crate of records'}
        tabIndex={0}
        onKeyDown={(e) => {
          const back = e.key === 'ArrowLeft' || (mode === 'crate' && e.key === 'ArrowUp')
          const on = e.key === 'ArrowRight' || (mode === 'crate' && e.key === 'ArrowDown')
          if (back || on) step(on ? 1 : -1)
          else if (e.key === 'Home') go(0)
          else if (e.key === 'End') go(last)
          else if (e.key === 'PageDown') step(10)
          else if (e.key === 'PageUp') step(-10)
          else if (e.key === 'Enter') navigate(`/library/albums/${album.rating_key}`)
          else return
          e.preventDefault()
        }}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerCancel={onPointerCancel}
        className={`focus-in-box relative touch-none select-none overflow-hidden rounded-2xl outline-none ${
          mode === 'flow' ? 'bg-gradient-to-b from-black/0 via-black/25 to-black/60' : 'bg-gradient-to-b from-black/0 to-black/40'
        }`}
        style={{ height, perspective: mode === 'flow' ? side * 3.2 : side * 4.5, perspectiveOrigin: mode === 'flow' ? '50% 45%' : '50% -110%' }}
      >
        <div
          className="absolute left-1/2 [transform-style:preserve-3d]"
          style={{ width: side, height: side, marginLeft: -side / 2, top: mode === 'flow' ? side * 0.2 : side * 0.55 }}
        >
          {shown.map((i) => {
            const d = i - pos
            const a = albums[i]
            const style = mode === 'flow' ? flowStyle(d, side) : crateStyle(d, side)
            return (
              <div
                key={a.rating_key}
                data-index={i}
                aria-hidden={i !== current}
                className="absolute inset-0 cursor-pointer [transform-style:preserve-3d]"
                style={{ ...style, transition, transformOrigin: mode === 'crate' ? '50% 100%' : '50% 50%' }}
              >
                {mode === 'flow' ? (
                  <FlowCover serverId={serverId} album={a} shade={Math.min(1, Math.abs(d))} />
                ) : (
                  <Record serverId={serverId} album={a} shade={d > 0 ? Math.min(0.65, d * 0.12) : 0} />
                )}
              </div>
            )
          })}
          {mode === 'crate' && <CrateSides side={side} />}
        </div>
        {mode === 'crate' && <CrateFront side={side} />}
        <p className="sr-only" aria-live="polite">
          {album.title}
          {album.artist_title ? ` by ${album.artist_title}` : ''}, {current + 1} of {total}
        </p>
      </div>

      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <div className="flex gap-1">
          <StepButton label="Previous album" disabled={current === 0} onClick={() => go(current - 1)} back />
          <StepButton label="Next album" disabled={current === last} onClick={() => go(current + 1)} />
        </div>
        <div className="min-w-0 flex-1">
          <Link to={`/library/albums/${album.rating_key}`} className="block truncate font-display text-lg font-semibold hover:underline">
            {album.title}
          </Link>
          <p className="truncate text-sm text-muted">
            {album.artist_rating_key ? (
              <Link to={`/library/artists/${album.artist_rating_key}`} className="hover:text-text hover:underline">
                {album.artist_title}
              </Link>
            ) : (
              album.artist_title
            )}
            {[album.year, album.release_type && album.release_type !== 'Album' ? album.release_type : null]
              .filter(Boolean)
              .map((p) => ` · ${p}`)
              .join('')}
          </p>
        </div>
        <RateStars serverId={serverId} ratingKey={album.rating_key} value={album.user_rating ?? null} label={`Rate ${album.title}`} size="size-4" />
      </div>
      <label className="flex items-center gap-3 text-xs text-muted">
        <input
          type="range"
          min={0}
          max={Math.max(0, last)}
          value={current}
          onChange={(e) => go(Number(e.target.value))}
          aria-label="Move through the albums"
          className="flex-1"
          style={{ '--fill': `${last > 0 ? (current / last) * 100 : 0}%` } as CSSProperties}
        />
        <span className="tabular-nums">
          {current + 1} of {total}
        </span>
      </label>
    </div>
  )
}

function FlowCover({ serverId, album, shade }: { serverId: number; album: FlowAlbum; shade: number }) {
  return (
    <>
      <Artwork serverId={serverId} path={album.thumb} title={album.title} size={512} className="pointer-events-none absolute inset-0 size-full rounded-sm! shadow-2xl" />
      {/* The glossy floor: the cover again, upside down and fading. */}
      <div
        aria-hidden
        className="pointer-events-none absolute inset-x-0 top-full mt-1 h-full opacity-30 [mask-image:linear-gradient(to_top,black,transparent_45%)]"
        style={{ transform: 'scaleY(-1)' }}
      >
        <Artwork serverId={serverId} path={album.thumb} title={album.title} size={512} className="size-full rounded-sm!" />
      </div>
      <div aria-hidden className="pointer-events-none absolute inset-0 rounded-sm bg-black transition-opacity" style={{ opacity: shade * 0.45 }} />
    </>
  )
}

/** A record in its sleeve: the cover on the front, plain card on the back. */
function Record({ serverId, album, shade }: { serverId: number; album: FlowAlbum; shade: number }) {
  return (
    <>
      <div className="absolute inset-0 [backface-visibility:hidden]">
        <Artwork serverId={serverId} path={album.thumb} title={album.title} size={512} className="pointer-events-none size-full rounded-[3px]! shadow-[0_-6px_18px_rgba(0,0,0,0.45)]" />
        <div aria-hidden className="pointer-events-none absolute inset-0 rounded-[3px] bg-black" style={{ opacity: shade }} />
        {/* The sleeve's top edge, catching the light. */}
        <div aria-hidden className="pointer-events-none absolute inset-x-0 top-0 h-px bg-white/35" />
      </div>
      <div
        aria-hidden
        className="absolute inset-0 rounded-[3px] bg-[linear-gradient(160deg,#cdbb9c,#a8946f)] shadow-inner [backface-visibility:hidden]"
        style={{ transform: 'rotateY(180deg)' }}
      >
        <div className="absolute inset-[18%] rounded-full border border-black/10" />
      </div>
    </>
  )
}

/** The box's two sides, in the same 3D space as the records (so they stand around them). */
function CrateSides({ side }: { side: number }) {
  const depth = side * 1.05
  const height = side * 0.4
  return (
    <>
      {[-1, 1].map((sign) => (
        <div
          key={sign}
          aria-hidden
          className="pointer-events-none absolute"
          style={{
            width: depth,
            height,
            left: side / 2 - depth / 2,
            top: side - height,
            transform: `translateX(${sign * side * 0.64}px) translateZ(${-depth / 2 + side * 0.08}px) rotateY(90deg)`,
            background: 'linear-gradient(180deg, #8a5a31, #5a3518)',
            boxShadow: 'inset 0 3px 0 #b98250',
          }}
        />
      ))}
    </>
  )
}

/** The front of the wooden box the records stand in, with a hand hole. */
function CrateFront({ side }: { side: number }) {
  return (
    <div
      aria-hidden
      className="pointer-events-none absolute left-1/2 bottom-0 z-[2000] rounded-t-md shadow-[0_-10px_30px_rgba(0,0,0,0.5)]"
      style={{
        width: side * 1.3,
        marginLeft: -side * 0.65,
        height: side * 0.42,
        background:
          'repeating-linear-gradient(90deg, rgba(0,0,0,0) 0 38px, rgba(0,0,0,0.06) 38px 40px), linear-gradient(180deg, #a06a3c, #7b4b26 55%, #5e3819)',
      }}
    >
      <div className="absolute inset-x-0 top-0 h-2 rounded-t-md bg-[#b98250]" />
      <div className="absolute left-1/2 top-[22%] h-[14%] w-[26%] -translate-x-1/2 rounded-full bg-black/55 shadow-[inset_0_3px_6px_rgba(0,0,0,0.7)]" />
    </div>
  )
}

function StepButton({ label, onClick, disabled, back = false }: { label: string; onClick: () => void; disabled: boolean; back?: boolean }) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      disabled={disabled}
      onClick={onClick}
      className="flex size-9 items-center justify-center rounded-full border border-border text-muted hover:text-text disabled:opacity-40"
    >
      <svg viewBox="0 0 24 24" className="size-4" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
        <path d={back ? 'm15 18-6-6 6-6' : 'm9 18 6-6-6-6'} />
      </svg>
    </button>
  )
}

export type AlbumView = 'grid' | FlowMode

const VIEW_ICONS: Record<AlbumView, string> = {
  grid: 'M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z',
  flow: 'M8.5 5h7v10h-7zM3 6.5l3-1v9l-3-1zM21 6.5l-3-1v9l3-1zM4 19h16',
  crate: 'M6 12l2-8h9l1 8M8.5 12l1.5-5h5l1 5M3.5 12h17v8h-17zM10 16h4',
}
const VIEW_NAMES: [AlbumView, string][] = [
  ['grid', 'Grid'],
  ['flow', 'Cover Flow'],
  ['crate', 'Crate'],
]

/** Grid, Cover Flow or crate: icons (named in tooltips), to leave the row room. */
export function AlbumViewSwitch({ value, onChange }: { value: AlbumView; onChange: (view: AlbumView) => void }) {
  return (
    <div className="inline-flex rounded-lg border border-border bg-surface-2 p-0.5" role="group" aria-label="Show the albums as">
      {VIEW_NAMES.map(([view, name]) => (
        <Tooltip key={view} content={name}>
          <button
            type="button"
            aria-label={name}
            aria-pressed={view === value}
            onClick={() => onChange(view)}
            className={`flex h-full items-center rounded-md px-2 py-1.5 ${view === value ? 'bg-surface text-text shadow-sm' : 'text-muted hover:text-text'}`}
          >
            <svg viewBox="0 0 24 24" className="size-[1.15rem]" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
              <path d={VIEW_ICONS[view]} />
            </svg>
          </button>
        </Tooltip>
      ))}
    </div>
  )
}
