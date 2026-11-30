import {
  memo,
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type CSSProperties,
  type PointerEvent as ReactPointerEvent,
} from 'react'
import { Link, useNavigate } from 'react-router'
import { imageUrl, useTracklists } from '../api/library'
import { mainColour, NO_COLOUR, rgb, seeded, sleeveBack, wearLevel, wearOverlay, wornFilter, type Rgb } from '../albumArt'
import { formatCount } from '../format'
import { useReducedMotion } from '../motion'
import type { AlbumView, FlowMode } from '../albumViews'
import { RateStars } from './RateStars'
import { Tooltip } from './Tooltip'

/** What the views need of an album (as Library → Albums and the artist page list them). */
export type FlowAlbum = {
  rating_key: number
  title: string
  thumb?: string | null
  year?: number | null
  release_type?: string | null
  user_rating?: number | null
  plays?: number | null
  artist_rating_key?: number | null
  artist_title?: string | null
}

/** The look, as chosen in docs/mockups/album-browser.html ("Tune the look"; sizes are in
 * covers, angles in degrees, times in milliseconds). */
const LOOK = {
  stageAngle: 66, stageSpread: 0.85, stageGap: 0.11, stageDepth: 0.45, stagePersp: 2,
  crateLean: 0, crateFall: 90, crateGap: 0.025, crateEye: 1.05, cratePersp: 4.6, crateBehind: 28,
  crateStand: 2.8, crateJitter: 0.9, crateEdge: 0.014, crateAway: 0, cratePile: 0.2,
  wheelStep: 400, wheelGap: 400, ease: 160,
} // prettier-ignore

/** Albums drawn either side of the current one (the rest aren't, so a big list stays fast). */
const AROUND: Record<FlowMode, [number, number]> = { stage: [8, 8], crate: [7, LOOK.crateBehind] }
/** A wide Stage: the window's width, less a margin either side, up to this (so it stays a
 * stage on the widest monitors). */
const WIDE_MAX = 2000
const WIDE_MARGIN = 16
/** Load the next page when this close to the end of what's loaded. */
const NEAR_END = 20
/** Albums asked for at once for the backs' track lists. */
const BATCH = 30

/** Backs drawn so far, by server and album (kept for the session). */
const backCache = new Map<string, string>()

/** Where each Stage or crate was (its album), by list, for coming back to it from an album:
 * kept for this browser tab. */
type Spot = { key: number; index: number }
const spots = new Map<string, Spot>()
function savedSpot(list: string): Spot | null {
  if (spots.has(list)) return spots.get(list)!
  try {
    const found = JSON.parse(sessionStorage.getItem(`album-flow:${list}`) ?? 'null') as Spot | null
    return found && typeof found.key === 'number' && typeof found.index === 'number' ? found : null
  } catch {
    return null
  }
}
function saveSpot(list: string, spot: Spot) {
  spots.set(list, spot)
  try {
    sessionStorage.setItem(`album-flow:${list}`, JSON.stringify(spot))
  } catch {
    // private browsing: just for now
  }
}

const raf = (cb: FrameRequestCallback) =>
  typeof requestAnimationFrame === 'function' ? requestAnimationFrame(cb) : window.setTimeout(() => cb(performance.now()), 16)
const cancelRaf = (id: number) => (typeof cancelAnimationFrame === 'function' ? cancelAnimationFrame(id) : window.clearTimeout(id))

type Parts = { el: HTMLElement; edge?: HTMLElement; shade?: HTMLElement; front?: HTMLElement; back?: HTMLElement }
type Jitter = { x: number; r: number; l: number; fx: number; fy: number; fr: number }

/** How each album sits a little out of line (the same every time). */
function jitterOf(key: number): Jitter {
  const r = seeded(key * 31 + 5)
  const u = () => (r() - 0.5) * 2
  return { x: u(), r: u(), l: u(), fx: u(), fy: u(), fr: u() }
}

/** Library → Albums and the artist page as a Stage or a crate. Arrow keys (anywhere on the
 * page while it's in view), the wheel or trackpad, dragging or swiping, the buttons and the
 * slider move through the albums; clicking one brings it to the front, and clicking the
 * front one (or Enter) opens it. */
export function AlbumFlow({
  serverId,
  albums,
  total,
  mode,
  hasMore = false,
  loadMore,
  showArtist = true,
  remember,
  wide = false,
  onWide,
}: {
  serverId: number
  albums: FlowAlbum[]
  total: number
  mode: FlowMode
  hasMore?: boolean
  loadMore?: () => void
  /** Off on an artist's own page. */
  showArtist?: boolean
  /** A name for this list (its page and filters): the album it was on is remembered under
   * it, so coming back from an album opens there. */
  remember?: string
  /** The Stage at the window's width (with a button to switch, given onWide). */
  wide?: boolean
  onWide?: (wide: boolean) => void
}) {
  const navigate = useNavigate()
  const reduced = useReducedMotion()
  const outerRef = useRef<HTMLDivElement>(null)
  const stageRef = useRef<HTMLDivElement>(null)
  const sceneRef = useRef<HTMLDivElement>(null)
  // Albums drawn either side on the Stage: more when it's wider.
  const around = useRef(AROUND.stage[0])
  const parts = useRef(new Map<number, Parts>())
  const last = albums.length - 1

  // Where it is: a fractional index easing towards the goal. State only for what's shown
  // under it, and which albums are drawn.
  // Back where it was, if it was here before (its album, wherever that is in the list now).
  const [start] = useState(() => {
    const spot = remember ? savedSpot(remember) : null
    if (!spot) return { at: 0, pending: null as Spot | null }
    const found = albums.findIndex((a) => a.rating_key === spot.key)
    return found >= 0 ? { at: found, pending: null } : { at: 0, pending: spot }
  })
  const [target, setTarget] = useState(start.at)
  const pos = useRef(start.at)
  const goal = useRef(start.at)
  const pending = useRef(start.pending)
  const dragging = useRef(false)
  const frame = useRef(0)
  const lastTime = useRef(0)
  const size = useRef({ side: 260, height: 420, shading: 1 })
  const [range, setRange] = useState<[number, number]>(() => [
    Math.max(0, start.at - AROUND[mode][0]),
    Math.max(0, Math.min(last, start.at + AROUND[mode][1])),
  ])
  const current = Math.min(target, Math.max(0, last))
  const album = albums[current]

  // Main colours, from each cover as it loads.
  const [colours, setColours] = useState<ReadonlyMap<number, Rgb>>(() => new Map())

  const measure = useCallback(() => {
    const stage = stageRef.current
    if (!stage) return
    // Wide: out of the page's column to the window's width (centred in the window).
    const outer = outerRef.current
    if (mode === 'stage' && wide && outer) {
      const page = document.documentElement.clientWidth
      const width = Math.max(outer.clientWidth, Math.min(WIDE_MAX, page - 2 * WIDE_MARGIN))
      stage.style.width = `${width}px`
      stage.style.marginLeft = `${(page - width) / 2 - outer.getBoundingClientRect().left}px`
    } else {
      stage.style.width = ''
      stage.style.marginLeft = ''
    }
    const w = stage.clientWidth || 800
    const side =
      mode === 'stage'
        ? Math.round(Math.min(wide ? 380 : 320, Math.max(150, w * 0.34)))
        : Math.round(Math.min(320, Math.max(180, w * 0.6)))
    around.current = Math.min(30, Math.max(AROUND.stage[0], Math.ceil((w / 2 - side * LOOK.stageSpread) / (side * LOOK.stageGap)) + 2))
    const height = Math.round(side * (mode === 'stage' ? 1.62 : 2.15))
    const shading = Number(getComputedStyle(document.documentElement).getPropertyValue('--flow-shading')) || 1
    size.current = { side, height, shading }
    stage.style.height = `${height}px`
    sceneRef.current?.style.setProperty('--side', `${side}px`)
  }, [mode, wide])

  /** Places every drawn album for where it is now. */
  const place = useCallback(() => {
    const { side, height, shading } = size.current
    const scene = sceneRef.current
    if (!scene) return
    const p = pos.current
    if (mode === 'stage') {
      const top = side * 0.16
      scene.style.perspective = `${side * LOOK.stagePersp}px`
      scene.style.perspectiveOrigin = `50% ${top + side / 2}px`
      for (const [i, { el, shade, front, back }] of parts.current) {
        const d = i - p
        const ad = Math.abs(d)
        el.style.visibility = ad > around.current + 0.5 ? 'hidden' : ''
        delete el.dataset.plain
        if (front) front.style.visibility = ''
        if (back) back.style.visibility = 'hidden'
        const a = Math.min(1, ad)
        const sg = Math.sign(d)
        const x = sg * (a * side * LOOK.stageSpread + Math.max(0, ad - 1) * side * LOOK.stageGap)
        el.style.top = `${top}px`
        el.style.transformOrigin = '50% 50%'
        el.style.transform = `translate3d(${x}px,0,${-a * side * LOOK.stageDepth}px) rotateY(${-sg * a * LOOK.stageAngle}deg)`
        el.style.zIndex = String(1000 - Math.round(ad * 100))
        if (shade) {
          // The far edge of a turned cover in shadow.
          shade.style.background = `linear-gradient(${sg > 0 ? 'to right' : 'to left'}, rgb(0 0 0 / 0.15), rgb(0 0 0 / 0.75))`
          shade.style.opacity = String(a * 0.85 * shading)
        }
      }
      return
    }
    const base = height - side * 0.72 // where the records stand
    const top = base - side
    const gap = side * LOOK.crateGap
    const P = side * LOOK.cratePersp
    const eye = top - side * LOOK.crateEye
    const thick = Math.max(2, side * LOOK.crateEdge)
    scene.style.perspective = `${P}px`
    scene.style.perspectiveOrigin = `50% ${eye}px`
    // Whether a record at `angle` (its foot `z` towards you) shows its back: its top drawn
    // below its foot, as seen from the eye.
    const showsBack = (angle: number, z: number) => {
      const a = (angle * Math.PI) / 180
      const e = eye - base
      const project = (y: number, zz: number) => e + ((y - e) * P) / (P - zz)
      return project(-side * Math.cos(a), z - side * Math.sin(a)) > project(0, z)
    }
    for (const [i, { el, edge, shade, front, back }] of parts.current) {
      const d = i - p
      const hide = d > LOOK.crateBehind || d < -6.5
      el.style.visibility = hide ? 'hidden' : ''
      if (edge) edge.style.visibility = hide ? 'hidden' : ''
      if (hide) continue
      const jit = jitterOf(Number(el.dataset.key))
      el.style.top = `${top}px`
      el.style.transformOrigin = '50% 100%'
      // Twisted about the upright, so the bottom edge stays on the floor (the line each
      // record pivots on).
      const x = jit.x * side * 0.018 * LOOK.crateStand
      const twist = jit.r * 1.2 * LOOK.crateStand
      const lean = LOOK.crateLean + jit.l * 1.6 * LOOK.crateStand
      let transform: string
      let angle: number
      let z: number
      let layer: number
      if (d >= 0) {
        // Standing, leaning back against the ones behind.
        angle = lean
        z = -d * gap
        transform = `translate3d(${x}px,0,${z}px) rotateY(${twist}deg) rotateX(${angle}deg)`
        layer = 4000 - Math.round(d * 20)
        if (d > 5) el.dataset.plain = ''
        else delete el.dataset.plain
        if (shade) {
          shade.style.background = '#000'
          shade.style.opacity = String(Math.min(0.75, d * 0.16) * shading)
        }
      } else {
        // Flipped: falling towards you onto the ones already down (each a little less
        // flat), sliding along the floor, a little askew.
        const t = Math.min(1, -d)
        const ease = t * t * (3 - 2 * t)
        const J = LOOK.crateJitter
        const resting = LOOK.crateFall - Math.min(8, i * LOOK.cratePile)
        angle = lean - t * (lean + resting)
        z = ease * (gap + side * LOOK.crateAway) + ease * jit.fy * side * 0.04 * J
        transform = `translate3d(${x + ease * jit.fx * side * 0.05 * J}px,0,${z}px) rotateY(${twist + ease * jit.fr * 6 * J}deg) rotateX(${angle}deg)`
        layer = 8000 + Math.round(d * 20)
        delete el.dataset.plain
        if (shade) {
          shade.style.background = 'linear-gradient(to top, rgb(0 0 0 / 0.2), rgb(0 0 0 / 0.65))'
          shade.style.opacity = String(Math.min(0.9, t * 0.55 + Math.max(0, -d - 1) * 0.12) * shading)
        }
      }
      el.style.transform = transform
      el.style.zIndex = String(layer)
      if (edge) {
        edge.style.top = `${base}px`
        edge.style.height = `${thick}px`
        edge.style.transformOrigin = '50% 0'
        edge.style.transform = `${transform} translateY(${-side}px) rotateX(-90deg)`
        edge.style.zIndex = String(layer + 1)
      }
      const flipped = showsBack(angle, z)
      if (front) front.style.visibility = flipped ? 'hidden' : ''
      if (back) back.style.visibility = flipped ? '' : 'hidden'
    }
  }, [mode])

  /** Which albums are drawn, for where it is now. */
  const rangeFor = useCallback(
    (p: number): [number, number] => {
      const [before, after] = mode === 'stage' ? [around.current, around.current] : AROUND.crate
      return [Math.max(0, Math.floor(p) - before), Math.max(0, Math.min(last, Math.ceil(p) + after))]
    },
    [mode, last],
  )

  const tickRef = useRef<FrameRequestCallback>(() => {})
  useEffect(() => {
    tickRef.current = (now: number) => {
      const dt = Math.min(64, now - (lastTime.current || now))
      lastTime.current = now
      if (!dragging.current) {
        const k = reduced ? 1 : 1 - Math.exp(-dt / LOOK.ease)
        pos.current += (goal.current - pos.current) * k
        if (Math.abs(goal.current - pos.current) < 0.0005) pos.current = goal.current
      }
      place()
      const [lo, hi] = rangeFor(pos.current)
      setRange((r) => (r[0] === lo && r[1] === hi ? r : [lo, hi]))
      if (pos.current !== goal.current || dragging.current) frame.current = raf((t) => tickRef.current(t))
      else {
        frame.current = 0
        lastTime.current = 0
      }
    }
  }, [place, rangeFor, reduced])
  const kick = useCallback(() => {
    if (!frame.current) frame.current = raf((t) => tickRef.current(t))
  }, [])
  useEffect(() => () => cancelRaf(frame.current), [])

  const go = useCallback(
    (to: number) => {
      const next = Math.max(0, Math.min(last, Math.round(to)))
      goal.current = next
      setTarget(next)
      if (reduced && !dragging.current) {
        // Nothing to animate: there at once (not waiting for a frame).
        pos.current = next
        place()
        const [lo, hi] = rangeFor(next)
        setRange((r) => (r[0] === lo && r[1] === hi ? r : [lo, hi]))
      } else kick()
    },
    [last, kick, reduced, place, rangeFor],
  )

  // Size: now, on resizing, and on changing view or theme.
  useLayoutEffect(() => {
    const again = () => {
      measure()
      place()
      const [lo, hi] = rangeFor(pos.current)
      setRange((r) => (r[0] === lo && r[1] === hi ? r : [lo, hi]))
    }
    again()
    const outer = outerRef.current
    if (!outer || typeof ResizeObserver === 'undefined') return
    const resized = new ResizeObserver(again)
    resized.observe(outer)
    window.addEventListener('resize', again)
    const themed = new MutationObserver(again)
    themed.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] })
    return () => {
      resized.disconnect()
      window.removeEventListener('resize', again)
      themed.disconnect()
    }
  }, [measure, place, rangeFor])
  // Albums newly drawn (or their backs): placed before they're seen.
  useLayoutEffect(() => {
    place()
  }, [range, colours, place])

  // Remembered: the album it's on, for coming back.
  useEffect(() => {
    if (remember && album && !pending.current) saveSpot(remember, { key: album.rating_key, index: current })
  }, [remember, album, current])

  // Coming back to an album further on than what's loaded: more of the list until it's
  // there (or the list ends), then straight to it.
  useEffect(() => {
    const spot = pending.current
    if (!spot) return
    const found = albums.findIndex((a) => a.rating_key === spot.key)
    if (found >= 0) {
      pending.current = null
      pos.current = found
      goal.current = found
      setTarget(found)
      place()
      const [lo, hi] = rangeFor(found)
      setRange([lo, hi])
    } else if (hasMore && loadMore) loadMore()
    else pending.current = null
  }, [albums, hasMore, loadMore, place, rangeFor])

  // More of the library, before the end of what's loaded comes into view.
  useEffect(() => {
    if (hasMore && loadMore && current >= albums.length - NEAR_END) loadMore()
  }, [current, albums.length, hasMore, loadMore])

  // The backs' track lists: the drawn albums, in batches (the crate only).
  const batches = useMemo(() => {
    if (mode !== 'crate' || albums.length === 0) return []
    const out: number[][] = []
    for (let b = Math.floor(range[0] / BATCH); b <= Math.floor(range[1] / BATCH); b++)
      out.push(albums.slice(b * BATCH, b * BATCH + BATCH).map((a) => a.rating_key))
    return out
  }, [mode, albums, range])
  const lists = useTracklists(serverId, batches)
  const listsSettled = lists.every((q) => !q.isPending)
  const tracks = new Map<number, { title: string; duration_ms?: number | null }[]>()
  for (const q of lists) for (const a of q.data?.albums ?? []) tracks.set(a.rating_key, a.tracks)
  /** An album's back, once its colour and track list are known (drawn once, then kept). */
  const backOf = (a: FlowAlbum): string | null => {
    const key = `${serverId}:${a.rating_key}`
    if (backCache.has(key)) return backCache.get(key)!
    const colour = colours.get(a.rating_key)
    if (!colour || !listsSettled) return null
    const url = sleeveBack({ seed: a.rating_key, colour, title: a.title, artist: a.artist_title, year: a.year, tracks: tracks.get(a.rating_key) ?? null })
    if (url) backCache.set(key, url)
    return url
  }

  // The wheel moves through the albums (not the page) while over them: one album for so
  // much travel, and no faster than one in so long, so a big swipe moves a few.
  useEffect(() => {
    const el = stageRef.current
    if (!el) return
    let travel = 0
    let quiet: number | undefined
    let lastStep = 0
    const onWheel = (e: WheelEvent) => {
      const across = Math.abs(e.deltaX) > Math.abs(e.deltaY)
      // In the crate, scrolling down (the content moving down) makes a record fall.
      const delta = across ? e.deltaX : mode === 'crate' ? -e.deltaY : e.deltaY
      if (!delta) return
      e.preventDefault()
      travel += e.deltaMode === 1 ? delta * 40 : delta
      const now = performance.now()
      if (Math.abs(travel) >= LOOK.wheelStep && now - lastStep >= LOOK.wheelGap) {
        const step = Math.sign(travel)
        go(goal.current + step)
        lastStep = now
        travel = Math.max(-LOOK.wheelStep, Math.min(LOOK.wheelStep, travel - step * LOOK.wheelStep)) * 0.5
      }
      window.clearTimeout(quiet)
      quiet = window.setTimeout(() => (travel = 0), 200)
    }
    el.addEventListener('wheel', onWheel, { passive: false })
    return () => {
      el.removeEventListener('wheel', onWheel)
      window.clearTimeout(quiet)
    }
  }, [mode, go])

  // The keys work anywhere on the page while the albums are in view (no need to click them
  // first), except while typing in a field, using a slider, or in a dialog.
  const inView = useRef(true)
  useEffect(() => {
    const el = stageRef.current
    if (!el || typeof IntersectionObserver === 'undefined') return
    const observer = new IntersectionObserver(([entry]) => (inView.current = entry.isIntersecting))
    observer.observe(el)
    return () => observer.disconnect()
  }, [])
  const openRef = useRef<number | null>(null)
  useEffect(() => {
    openRef.current = album?.rating_key ?? null
  })
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!inView.current || e.defaultPrevented || e.altKey || e.ctrlKey || e.metaKey) return
      const t = e.target
      if (t instanceof HTMLElement && (t.isContentEditable || t.closest('input, textarea, select, [role="dialog"]'))) return
      if (e.key === 'Enter' && t instanceof HTMLElement && t.closest('button, a, summary')) return
      const back = e.key === 'ArrowLeft' || (mode === 'crate' && e.key === 'ArrowUp')
      const on = e.key === 'ArrowRight' || (mode === 'crate' && e.key === 'ArrowDown')
      if (back || on) go(goal.current + (on ? 1 : -1))
      else if (e.key === 'Home') go(0)
      else if (e.key === 'End') go(Number.MAX_SAFE_INTEGER)
      else if (e.key === 'PageDown') go(goal.current + 10)
      else if (e.key === 'PageUp') go(goal.current - 10)
      else if (e.key === 'Enter' && openRef.current !== null) navigate(`/library/albums/${openRef.current}`)
      else return
      e.preventDefault()
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [mode, go, navigate])

  // Dragging or swiping: the albums follow the finger, then settle (a flick carries on).
  const drag = useRef<{ x: number; y: number; id: number; from: number; on: number | null; moved: boolean; t: number; v: number; along: number } | null>(null)
  const onPointerDown = (e: ReactPointerEvent<HTMLDivElement>) => {
    if (e.button !== 0) return
    const on = (e.target as HTMLElement).closest<HTMLElement>('[data-index]')
    drag.current = { x: e.clientX, y: e.clientY, id: e.pointerId, from: pos.current, on: on ? Number(on.dataset.index) : null, moved: false, t: performance.now(), v: 0, along: 0 }
  }
  const onPointerMove = (e: ReactPointerEvent<HTMLDivElement>) => {
    const s = drag.current
    if (!s || s.id !== e.pointerId) return
    const dx = e.clientX - s.x
    const dy = e.clientY - s.y
    const along = mode === 'stage' || Math.abs(dx) > Math.abs(dy) ? -dx : dy
    if (!s.moved && Math.abs(along) < 6) return
    if (!s.moved) {
      s.moved = true
      dragging.current = true
      e.currentTarget.setPointerCapture?.(e.pointerId)
    }
    const { side } = size.current
    const spacing = mode === 'stage' ? side * Math.max(LOOK.stageGap, 0.2) * 1.3 : side * 0.28
    const now = performance.now()
    s.v = (along - s.along) / Math.max(1, now - s.t) / spacing
    s.t = now
    s.along = along
    pos.current = Math.max(-0.45, Math.min(last + 0.45, s.from + along / spacing))
    kick()
  }
  const onPointerUp = (e: ReactPointerEvent<HTMLDivElement>) => {
    const s = drag.current
    drag.current = null
    if (!s || s.id !== e.pointerId) return
    if (s.moved) {
      dragging.current = false
      go(pos.current + s.v * 140)
    } else if (s.on !== null) {
      if (s.on === goal.current) navigate(`/library/albums/${albums[s.on].rating_key}`)
      else go(s.on)
    }
  }
  const onPointerCancel = () => {
    drag.current = null
    dragging.current = false
    go(pos.current)
  }

  const register = useCallback((i: number, part: keyof Parts, node: HTMLElement | null) => {
    if (part === 'el') {
      if (node) parts.current.set(i, { ...parts.current.get(i), el: node })
      else parts.current.delete(i)
      return
    }
    const found = parts.current.get(i)
    if (found) found[part] = node ?? undefined
    else if (node) parts.current.set(i, { [part]: node } as unknown as Parts)
  }, [])

  const onColour = useCallback((key: number, colour: Rgb) => {
    setColours((found) => (found.has(key) ? found : new Map(found).set(key, colour)))
  }, [])

  if (!album) return <p className="text-sm text-muted">No albums match.</p>

  const shown: number[] = []
  for (let i = range[0]; i <= Math.min(range[1], last); i++) shown.push(i)
  const plays = album.plays ?? 0
  const level = wearLevel(album.plays)

  return (
    <div ref={outerRef} className="space-y-4">
      <div
        ref={stageRef}
        role="region"
        aria-roledescription="carousel"
        aria-label={mode === 'stage' ? 'Albums, on a stage' : 'Albums, as a crate of records'}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerCancel={onPointerCancel}
        className="flow-stage"
      >
        <div ref={sceneRef} className="flow-scene">
          {shown.map((i) => (
            <Sleeve
              key={albums[i].rating_key}
              index={i}
              serverId={serverId}
              album={albums[i]}
              mode={mode}
              wear={mode === 'crate' ? wearLevel(albums[i].plays) : 0}
              colour={colours.get(albums[i].rating_key) ?? null}
              back={mode === 'crate' ? backOf(albums[i]) : null}
              register={register}
              onColour={onColour}
            />
          ))}
        </div>
        {mode === 'stage' && onWide && (
          <Tooltip content={wide ? 'Back to the page’s width' : 'Wider: the window’s width'} className="absolute bottom-3 right-3 z-[5000]">
            <button
              type="button"
              aria-pressed={wide}
              aria-label={wide ? 'Back to the page’s width' : 'Wider: the window’s width'}
              onClick={() => onWide(!wide)}
              className="flex size-8 items-center justify-center rounded-full bg-black/45 text-white/80 backdrop-blur hover:bg-black/60 hover:text-white"
            >
              <svg viewBox="0 0 24 24" className="size-4" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
                <path d={wide ? 'M9 4v5H4M15 4v5h5M9 20v-5H4M15 20v-5h5' : 'M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5'} />
              </svg>
            </button>
          </Tooltip>
        )}
        <p className="sr-only" aria-live="polite">
          {album.title}
          {album.artist_title && showArtist ? ` by ${album.artist_title}` : ''}, {current + 1} of {total}
        </p>
      </div>

      <div className="grid justify-items-center gap-1.5 text-center">
        <Link to={`/library/albums/${album.rating_key}`} className="max-w-full truncate font-display text-lg font-semibold hover:underline">
          {album.title}
        </Link>
        <p className="flex max-w-full flex-wrap items-center justify-center gap-x-1.5 text-sm text-muted">
          {showArtist && album.artist_title && (
            <>
              {album.artist_rating_key ? (
                <Link to={`/library/artists/${album.artist_rating_key}`} className="hover:text-text hover:underline">
                  {album.artist_title}
                </Link>
              ) : (
                <span>{album.artist_title}</span>
              )}
              <span aria-hidden>·</span>
            </>
          )}
          <span>
            {[album.year, album.release_type && album.release_type !== 'Album' ? album.release_type : null, `${formatCount(plays)} ${plays === 1 ? 'play' : 'plays'}`]
              .filter(Boolean)
              .join(' · ')}
          </span>
          {mode === 'crate' && (
            <Tooltip content={`Wear: ${Math.round(level * 100)} %`}>
              <span className="ml-1 inline-block h-1 w-12 overflow-hidden rounded-full bg-border align-middle">
                <span className="block h-full bg-accent" style={{ width: `${Math.round(level * 100)}%` }} />
              </span>
            </Tooltip>
          )}
        </p>
        <RateStars serverId={serverId} ratingKey={album.rating_key} value={album.user_rating ?? null} label={`Rate ${album.title}`} size="size-4" />
        <div className="mt-1 flex w-full max-w-xl items-center gap-3">
          <StepButton label="Previous album" disabled={current === 0} onClick={() => go(goal.current - 1)} back />
          <input
            type="range"
            min={0}
            max={Math.max(0, last)}
            value={current}
            onChange={(e) => go(Number(e.target.value))}
            aria-label="Move through the albums"
            className="min-w-0 flex-1"
            style={{ '--fill': `${last > 0 ? (current / last) * 100 : 0}%` } as CSSProperties}
          />
          <StepButton label="Next album" disabled={current === last} onClick={() => go(goal.current + 1)} />
          <span className="whitespace-nowrap text-xs text-muted tabular-nums">
            {formatCount(current + 1)} of {formatCount(total)}
          </span>
        </div>
      </div>
    </div>
  )
}

/** One album: the sleeve (cover, back, wear), its shading and reflection, and in the crate
 * its top edge. */
const Sleeve = memo(function Sleeve({
  index,
  serverId,
  album,
  mode,
  wear,
  colour,
  back,
  register,
  onColour,
}: {
  index: number
  serverId: number
  album: FlowAlbum
  mode: FlowMode
  wear: number
  colour: Rgb | null
  back: string | null
  register: (i: number, part: keyof Parts, node: HTMLElement | null) => void
  onColour: (key: number, colour: Rgb) => void
}) {
  const src = imageUrl(serverId, album.thumb, 512)
  const tone = colour ?? NO_COLOUR
  const overlay = wear ? wearOverlay(album.rating_key, wear) : null
  return (
    <>
      <div ref={(n) => register(index, 'el', n)} data-index={index} data-key={album.rating_key} aria-hidden className="flow-item">
        <div className="flow-sleeve" style={{ background: rgb(tone, 0.6) }}>
          {src ? (
            <img
              ref={(n) => register(index, 'front', n)}
              src={src}
              alt=""
              decoding="async"
              draggable={false}
              onLoad={(e) => {
                const found = mainColour(e.currentTarget)
                if (found) onColour(album.rating_key, found)
              }}
              style={{ filter: mode === 'crate' ? wornFilter(wear) : undefined }}
            />
          ) : (
            <span
              ref={(n) => register(index, 'front', n)}
              className="absolute inset-0 flex items-center justify-center font-display text-5xl font-bold text-white/60"
            >
              {album.title.slice(0, 1).toUpperCase()}
            </span>
          )}
          {mode === 'crate' && back && (
            <img ref={(n) => register(index, 'back', n)} src={back} alt="" draggable={false} style={{ visibility: 'hidden' }} />
          )}
          {overlay && <img src={overlay} alt="" draggable={false} />}
        </div>
        <div ref={(n) => register(index, 'shade', n)} className="flow-shade" />
        {mode === 'stage' && src && (
          <div className="flow-reflect">
            <img src={src} alt="" draggable={false} />
          </div>
        )}
      </div>
      {mode === 'crate' && (
        <div
          ref={(n) => register(index, 'edge', n)}
          className="flow-edge"
          style={{ background: `linear-gradient(to bottom, rgb(255 255 255 / 0.4), ${rgb(tone, 0.7)} 35%, ${rgb(tone, 0.35)})` }}
        />
      )}
    </>
  )
})

function StepButton({ label, onClick, disabled, back = false }: { label: string; onClick: () => void; disabled: boolean; back?: boolean }) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      disabled={disabled}
      onClick={onClick}
      className="flex size-9 shrink-0 items-center justify-center rounded-full border border-border text-muted hover:text-text disabled:opacity-40"
    >
      <svg viewBox="0 0 24 24" className="size-4" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
        <path d={back ? 'm15 18-6-6 6-6' : 'm9 18 6-6-6-6'} />
      </svg>
    </button>
  )
}

const VIEW_ICONS: Record<AlbumView, string> = {
  grid: 'M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z',
  stage: 'M8.5 5h7v10h-7zM3 6.5l3-1v9l-3-1zM21 6.5l-3-1v9l3-1zM4 19h16',
  crate: 'M5 9h14M5.5 6.5h13M6 4h12M4 11.5h16v8.5H4z',
}
const VIEW_NAMES: [AlbumView, string][] = [
  ['grid', 'Grid'],
  ['stage', 'Stage'],
  ['crate', 'Crate'],
]

/** Grid, Stage or Crate (or those of them given): icons (named in tooltips), to leave the row
 * room. */
export function AlbumViewSwitch({
  value,
  onChange,
  views,
}: {
  value: AlbumView
  onChange: (view: AlbumView) => void
  views?: AlbumView[]
}) {
  return (
    <div className="inline-flex rounded-lg border border-border bg-surface-2 p-0.5" role="group" aria-label="Show the albums as">
      {VIEW_NAMES.filter(([view]) => !views || views.includes(view)).map(([view, name]) => (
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
