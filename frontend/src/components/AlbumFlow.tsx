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
  type RefObject,
} from 'react'
import { Link, useNavigate } from 'react-router'
import { imageUrl, useTracklists } from '../api/library'
import { start as play } from '../player/playingOn'
import {
  backRows,
  glarePosition,
  glareStyle,
  labelInset,
  mainColour,
  NO_COLOUR,
  plasticKind,
  plasticSleeve,
  recordInches,
  rgb,
  seeded,
  sleeveBack,
  sleeveScale,
  vinylLook,
  vinylOf,
  wearLevel,
  wearName,
  wearOverlay,
  wearRank,
  wornFilter,
  type Rgb,
} from '../albumArt'
import { formatCount } from '../format'
import { useReducedMotion } from '../motion'
import { savedSpot, saveSpot } from '../flowSpots'
import { wheelGesture } from '../wheelGesture'
import type { AlbumView, FlowMode } from '../albumViews'
import { RateStars } from './RateStars'
import { Dialog } from './Dialog'
import { Tooltip } from './Tooltip'
import { Button } from './ui'
import { menuProps } from '../player/quickMenu'
import { useSlidingPill } from './slidingPill'

/** What the views need of an album (as Library → Albums and the artist page list them). */
export type FlowAlbum = {
  item_key: number
  title: string
  thumb?: string | null
  year?: number | null
  release_type?: string | null
  user_rating?: number | null
  plays?: number | null
  /** Where it stands among the albums played, 0 the least to 1 the most (none: not played). */
  play_rank?: number | null
  artist_item_key?: number | null
  artist_title?: string | null
}

/** What an album is until its page arrives: a blank sleeve. */
const placeholder = (index: number): FlowAlbum => ({ item_key: -1 - index, title: '' })

/** The look, as chosen in docs/mockups/album-browser.html ("Tune the look"; sizes are in
 * covers, angles in degrees, times in milliseconds). */
const LOOK = {
  stageAngle: 66, stageSpread: 0.85, stageGap: 0.11, stageDepth: 0.45, stagePersp: 2.6,
  crateLean: 3, crateFall: 90, crateGap: 0.05, crateEye: 1.1, cratePersp: 4.5, crateBehind: 30,
  crateStand: 2.8, crateJitter: 0.6, crateEdge: 0.012, crateAway: 0.1, cratePile: 0.2,
  ease: 160,
  flipLift: 0.9, flipMargin: 0.04, flipLiftCrate: 1.2, flipMs: 900, slideOut: 0.55, lpTurn: 90, doubleClick: 260,
} // prettier-ignore

/** A flip is two parts along one steady timeline (`flipMs` all through, out or back): the album
 * turns (up to here), then the record slides out. Back again, the record slides in first. */
const TURN = 0.55

/** Albums drawn either side of the current one (the rest aren't, so a big list stays fast). */
const AROUND: Record<FlowMode, [number, number]> = { stage: [8, 8], crate: [7, LOOK.crateBehind] }
/** A wide Stage: the page's whole width (between the sidebar and the panels beside the page:
 * Layout's `data-page-area`), less a margin either side, up to this (so it stays a stage on
 * the widest monitors). */
const WIDE_MAX = 2000
const WIDE_MARGIN = 16
/** Albums asked for at once for the backs' track lists. */
const BATCH = 30

/** Set once it's been explained that a click opens the album and a double click flips it. */
const HINT_KEY = 'humpback.album-flip-hint'
const hintSeen = () => {
  try {
    return localStorage.getItem(HINT_KEY) === '1'
  } catch {
    return true // (can't remember it: don't ask every time)
  }
}
const smooth = (t: number) => t * t * (3 - 2 * t)

/** Backs drawn so far, by server and album (kept for the session). */
const backCache = new Map<string, string>()

const raf = (cb: FrameRequestCallback) =>
  typeof requestAnimationFrame === 'function' ? requestAnimationFrame(cb) : window.setTimeout(() => cb(performance.now()), 16)
const cancelRaf = (id: number) => (typeof cancelAnimationFrame === 'function' ? cancelAnimationFrame(id) : window.clearTimeout(id))

type Parts = { el: HTMLElement; edge?: HTMLElement; shade?: HTMLElement; front?: HTMLElement; back?: HTMLElement; plastic?: HTMLElement }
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
  libraryId,
  albums,
  total,
  mode,
  want,
  index,
  showArtist = true,
  remember,
  wide = false,
  onWide,
}: {
  libraryId: number
  /** Every album of the list, in order; one not fetched yet is `null` (a blank sleeve until
   * it arrives). */
  albums: (FlowAlbum | null)[]
  total: number
  mode: FlowMode
  /** Told which positions are in view, to fetch the albums there. */
  want?: (from: number, to: number) => void
  /** Where each letter (or decade) starts, for jumping to it. */
  index?: IndexEntry[]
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
  // Back where it was, if it was here before: its position, unless the list has changed (its
  // album then is wherever it is now, or about where it was).
  const [start] = useState(() => {
    const spot = remember ? savedSpot(remember) : null
    if (!spot) return 0
    if (albums[spot.index]?.item_key === spot.key) return spot.index
    const found = albums.findIndex((a) => a?.item_key === spot.key)
    return found >= 0 ? found : Math.min(spot.index, Math.max(0, albums.length - 1))
  })
  const [target, setTarget] = useState(start)
  const pos = useRef(start)
  const goal = useRef(start)
  const dragging = useRef(false)
  // Flipping the front album to its back: how far round it is (0 to 1, easing), where it's
  // heading, and which album (its position); `flipped` is the same album as state, for what
  // has to be drawn for it (its record, its track list).
  const flipAmt = useRef(0)
  const flipTo = useRef(0)
  const flipAt = useRef<number | null>(null)
  /** Where to go once the open album has flipped back (it goes back first). */
  const pendingTo = useRef<number | null>(null)
  const [flipped, setFlipped] = useState<number | null>(null)
  /** All the way round (its songs can be played from its back). */
  const [turned, setTurned] = useState(false)
  const lpRef = useRef<HTMLDivElement>(null)
  const albumsRef = useRef(albums)
  const frame = useRef(0)
  const lastTime = useRef(0)
  const size = useRef({ side: 260, height: 420, shading: 1 })
  const [range, setRange] = useState<[number, number]>(() => [
    Math.max(0, start - AROUND[mode][0]),
    Math.max(0, Math.min(last, start + AROUND[mode][1])),
  ])
  const current = Math.min(target, Math.max(0, last))
  const loaded = albums[current] ?? null

  // Main colours, from each cover as it loads.
  const [colours, setColours] = useState<ReadonlyMap<number, Rgb>>(() => new Map())

  const measure = useCallback(() => {
    const stage = stageRef.current
    if (!stage) return
    // Wide: out of the page's column to the page's whole width (centred in it), not over the
    // sidebar or the panels beside the page.
    const outer = outerRef.current
    if (mode === 'stage' && wide && outer) {
      const area = outer.closest('[data-page-area]')?.getBoundingClientRect() ?? { left: 0, width: document.documentElement.clientWidth }
      const width = Math.max(outer.clientWidth, Math.min(WIDE_MAX, area.width - 2 * WIDE_MARGIN))
      stage.style.width = `${width}px`
      stage.style.marginLeft = `${area.left + (area.width - width) / 2 - outer.getBoundingClientRect().left}px`
    } else {
      stage.style.width = ''
      stage.style.marginLeft = ''
    }
    const w = stage.clientWidth || 800
    const side =
      mode === 'stage' ? Math.round(Math.min(wide ? 380 : 320, Math.max(150, w * 0.34))) : Math.round(Math.min(320, Math.max(180, w * 0.6)))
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
    // The album being flipped: how far round it is (the first part of the flip), and where its record goes.
    const lift = (i: number) => (i === flipAt.current ? smooth(Math.min(1, flipAmt.current / TURN)) : 0)
    const list = albumsRef.current
    /** A 7 or 10 inch release's sleeve is smaller, standing on the same floor as a 12 inch one's:
     * the Stage scales about the middle (so it's moved down to the floor), the crate about the foot. */
    const fit = (i: number) => {
      const f = sleeveScale(recordInches(list[i]?.release_type))
      if (f === 1) return ''
      return mode === 'stage' ? ` translateY(${((1 - f) * side) / 2}px) scale(${f})` : ` scale(${f})`
    }
    let record: { transform: string; layer: number } | null = null
    /** The flipped album's record: behind its sleeve, sliding out to the right (turning a
     * little as it goes) once the sleeve has come round. */
    const placeRecord = (rec: typeof record, top: number, origin: string, side: number) => {
      const lp = lpRef.current
      if (!lp) return
      // Not there at all while the sleeve is turning (only once the back has come round does the
      // record appear), and a sealed album's stays inside its plastic.
      const sealed = flipAt.current !== null && !list[flipAt.current]?.plays
      const show = rec && flipAmt.current > TURN && !sealed
      lp.style.visibility = show ? '' : 'hidden'
      if (!rec || !show) return
      const slide = smooth((flipAmt.current - TURN) / (1 - TURN))
      lp.style.top = `${top}px`
      lp.style.transformOrigin = origin
      lp.style.transform = `${rec.transform} translate3d(${slide * side * LOOK.slideOut}px,0,-2px)`
      lp.style.zIndex = String(rec.layer - 1)
      lp.style.setProperty('--spin', `${slide * LOOK.lpTurn}deg`)
    }
    if (mode === 'stage') {
      const top = side * 0.16
      scene.style.perspective = `${side * LOOK.stagePersp}px`
      scene.style.perspectiveOrigin = `50% ${top + side / 2}px`
      for (const [i, { el, shade, front, back }] of parts.current) {
        const d = i - p
        const ad = Math.abs(d)
        el.style.visibility = ad > around.current + 0.5 ? 'hidden' : ''
        delete el.dataset.plain
        const up = lift(i)
        if (front) front.style.visibility = up > 0.5 ? 'hidden' : ''
        if (back) back.style.visibility = up > 0.5 ? '' : 'hidden'
        const a = Math.min(1, ad)
        const sg = Math.sign(d)
        const x = sg * (a * side * LOOK.stageSpread + Math.max(0, ad - 1) * side * LOOK.stageGap)
        el.style.top = `${top}px`
        el.style.transformOrigin = '50% 50%'
        // Coming towards you makes it bigger about the perspective point (the middle of the stage),
        // so it's moved down just enough to keep `flipMargin` clear of the top, however far it comes
        // (or, if it's bigger than the stage can show, centred, so the same is lost top and bottom).
        let drop = 0
        if (up) {
          const persp = side * LOOK.stagePersp
          const near = persp / (persp - up * side * LOOK.flipLift)
          const margin = side * LOOK.flipMargin
          const origin = top + side / 2
          const dyTop = side / 2 + (margin - origin) / near
          const dyBottom = (height - margin - origin) / near - side / 2
          drop = Math.max(0, dyTop <= dyBottom ? dyTop : (dyTop + dyBottom) / 2)
        }
        const placed = `translate3d(${x}px,${drop}px,${-a * side * LOOK.stageDepth + up * side * LOOK.flipLift}px) rotateY(${-sg * a * LOOK.stageAngle}deg)${fit(i)}`
        if (up > 0.5) el.dataset.flipped = ''
        else delete el.dataset.flipped
        el.style.transform = up ? `${placed} rotateY(${up * 180}deg)` : placed
        const layer = (up ? 3000 : 1000) - Math.round(ad * 100)
        el.style.zIndex = String(layer)
        if (up) record = { transform: placed, layer }
        if (shade) {
          // The far edge of a turned cover in shadow.
          shade.style.background = `linear-gradient(${sg > 0 ? 'to right' : 'to left'}, rgb(0 0 0 / 0.15), rgb(0 0 0 / 0.75))`
          shade.style.opacity = String(up ? 0 : a * 0.85 * shading)
        }
      }
      placeRecord(record, top, '50% 50%', side)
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
    for (const [i, { el, edge, shade, front, back, plastic }] of parts.current) {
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
        const up = lift(i)
        transform = `translate3d(${x}px,${-up * side * 0.1}px,${z + up * side * LOOK.flipLiftCrate}px) rotateY(${twist}deg) rotateX(${angle}deg)${fit(i)}`
        layer = (up ? 9500 : 4000) - Math.round(d * 20)
        if (up) record = { transform, layer }
        if (up) transform = `${transform} rotateY(${up * 180}deg)`
        if (d > 5) el.dataset.plain = ''
        else delete el.dataset.plain
        if (shade) {
          shade.style.background = '#000'
          shade.style.opacity = String(up ? 0 : Math.min(0.75, d * 0.16) * shading)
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
        transform = `translate3d(${x + ease * jit.fx * side * 0.05 * J}px,0,${z}px) rotateY(${twist + ease * jit.fr * 6 * J}deg) rotateX(${angle}deg)${fit(i)}`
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
      // The reflections on its plastic slide as it moves.
      if (plastic) plastic.style.setProperty('--gp', glarePosition(d, angle, lift(i)).toFixed(3))
      const showBack = lift(i) > 0.5 || showsBack(angle, z)
      if (front) front.style.visibility = showBack ? 'hidden' : ''
      if (back) back.style.visibility = showBack ? '' : 'hidden'
    }
    placeRecord(record, top, '50% 100%', side)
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
  const kick = useCallback(() => {
    if (!frame.current) frame.current = raf((t) => tickRef.current(t))
  }, [])
  useEffect(() => () => cancelRaf(frame.current), [])

  /** Turn the flipped album back to its front (and its record back in). */
  const unflip = useCallback(() => {
    if (flipAt.current === null) return
    flipTo.current = 0
    setTurned(false)
    if (reduced) {
      flipAmt.current = 0
      flipAt.current = null
      setFlipped(null)
      place()
    } else kick()
  }, [kick, reduced, place])
  /** Flip the album in front to its back (or back again): it comes towards you and turns, and
   * its record slides out. */
  const flipFront = useCallback(() => {
    if (flipTo.current > 0) return unflip()
    const at = Math.round(goal.current)
    const album = albumsRef.current[at]
    if (!album) return // not fetched yet
    flipAt.current = at
    // Still in its plastic (no plays): it turns over but the record stays inside.
    flipTo.current = album.plays ? 1 : TURN
    setFlipped(at)
    if (reduced) {
      flipAmt.current = flipTo.current
      setTurned(true)
      place()
    } else kick()
  }, [kick, reduced, place, unflip])

  const go = useCallback(
    (to: number) => {
      const next = Math.max(0, Math.min(last, Math.round(to)))
      // An album that's open goes back first; the move waits for that (and only the last one asked for counts).
      if (flipAt.current !== null && next !== goal.current) {
        pendingTo.current = next
        if (flipTo.current > 0) unflip()
        if (flipAt.current !== null) {
          kick()
          return
        }
        pendingTo.current = null // (already back: no animation to wait for)
      }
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
    [last, kick, reduced, place, rangeFor, unflip],
  )

  useEffect(() => {
    tickRef.current = (now: number) => {
      const dt = Math.min(64, now - (lastTime.current || now))
      lastTime.current = now
      if (!dragging.current) {
        const k = reduced ? 1 : 1 - Math.exp(-dt / LOOK.ease)
        pos.current += (goal.current - pos.current) * k
        if (Math.abs(goal.current - pos.current) < 0.0005) pos.current = goal.current
      }
      if (flipAmt.current !== flipTo.current) {
        // Steady in time, so out and back take the same (the easing is in how each part is drawn).
        const dir = Math.sign(flipTo.current - flipAmt.current)
        flipAmt.current += reduced ? flipTo.current - flipAmt.current : (dir * dt) / LOOK.flipMs
        if ((flipTo.current - flipAmt.current) * dir <= 0) {
          flipAmt.current = flipTo.current
          if (flipTo.current > 0) setTurned(true)
        }
      }
      place()
      if (flipAmt.current === 0 && flipTo.current === 0 && flipAt.current !== null) {
        flipAt.current = null // all the way back
        setFlipped(null)
      }
      if (flipAt.current === null && pendingTo.current !== null) {
        const to = pendingTo.current
        pendingTo.current = null
        go(to) // then the move that was asked for
      }
      const [lo, hi] = rangeFor(pos.current)
      setRange((r) => (r[0] === lo && r[1] === hi ? r : [lo, hi]))
      if (pos.current !== goal.current || dragging.current || flipAmt.current !== flipTo.current)
        frame.current = raf((t) => tickRef.current(t))
      else {
        frame.current = 0
        lastTime.current = 0
      }
    }
  }, [place, rangeFor, reduced, go])

  useLayoutEffect(() => {
    albumsRef.current = albums
  }, [albums])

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
    // (The page's width changes when a panel beside it opens, though the column may not.)
    const area = outer.closest('[data-page-area]')
    if (area) resized.observe(area)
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
  }, [range, colours, place, flipped])

  // Remembered: the album it's on, for coming back.
  useEffect(() => {
    // (An album not fetched yet has no key: it's found again by its position.)
    if (remember) saveSpot(remember, { key: loaded?.item_key ?? -1, index: current })
  }, [remember, loaded, current])

  // The albums in view, fetched (their pages, once they've stayed in view a moment).
  useEffect(() => {
    want?.(range[0], range[1])
  }, [range, want])

  // The backs' track lists: the drawn albums in the crate, in batches; on the Stage, the one
  // that's flipped.
  const batches = useMemo(() => {
    if (albums.length === 0 || (mode !== 'crate' && flipped === null)) return []
    const [from, to] = mode === 'crate' ? range : [flipped!, flipped!]
    const out: number[][] = []
    for (let b = Math.floor(from / BATCH); b <= Math.floor(to / BATCH); b++) {
      const keys = albums.slice(b * BATCH, b * BATCH + BATCH).flatMap((a) => (a ? [a.item_key] : []))
      if (keys.length > 0) out.push(keys)
    }
    return out
  }, [mode, albums, range, flipped])
  const lists = useTracklists(libraryId, batches)
  const listsSettled = lists.every((q) => !q.isPending)
  // A flipped album's back, when its track list arrives: shown at once, not on the next move.
  useLayoutEffect(() => {
    place()
  }, [listsSettled, place])
  const tracks = new Map<number, { title: string; duration_ms?: number | null }[]>()
  const studios = new Map<number, string | null>()
  for (const q of lists)
    for (const a of q.data?.albums ?? []) {
      tracks.set(a.item_key, a.tracks)
      studios.set(a.item_key, a.studio ?? null)
    }
  /** An album's back, once its colour and track list are known (drawn once, then kept). */
  // (Flipped and brought close, it's drawn three times as big: its text sharp.)
  const backOf = (a: FlowAlbum, big = false): string | null => {
    const key = `${libraryId}:${a.item_key}${big ? ':big' : ''}`
    if (backCache.has(key)) return backCache.get(key)!
    const colour = colours.get(a.item_key)
    if (!colour || !listsSettled) return null
    const url = sleeveBack({
      seed: a.item_key,
      colour,
      title: a.title,
      artist: a.artist_title,
      year: a.year,
      tracks: tracks.get(a.item_key) ?? null,
      studio: studios.get(a.item_key),
      scale: big ? 3 : 1,
    })
    if (url) backCache.set(key, url)
    return url
  }

  // The wheel moves through the albums (not the page) while over them: one album for a swipe,
  // however long it goes on, and more for swipes in quick succession (wheelGesture).
  useEffect(() => {
    const el = stageRef.current
    if (!el) return
    const swipe = wheelGesture()
    const onWheel = (e: WheelEvent) => {
      const across = Math.abs(e.deltaX) > Math.abs(e.deltaY)
      // In the crate, scrolling down (the content moving down) makes a record fall.
      const delta = across ? e.deltaX : mode === 'crate' ? -e.deltaY : e.deltaY
      if (!delta) return
      e.preventDefault()
      const albums = swipe({ delta, mode: e.deltaMode, time: e.timeStamp })
      if (albums) go(goal.current + albums)
    }
    el.addEventListener('wheel', onWheel, { passive: false })
    return () => el.removeEventListener('wheel', onWheel)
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
    openRef.current = loaded?.item_key ?? null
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
      else if (e.key === 'f' || e.key === 'F') flipFront()
      else if (e.key === 'Escape' && flipTo.current > 0) unflip()
      else return
      e.preventDefault()
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [mode, go, navigate, flipFront, unflip])

  // Dragging or swiping: the albums follow the finger, then settle (a flick carries on).
  const lastClick = useRef<{ on: number; at: number } | null>(null)
  const openTimer = useRef<number | undefined>(undefined)
  useEffect(() => () => window.clearTimeout(openTimer.current), [])
  const [asking, setAsking] = useState(false)
  const answer = (open: boolean | null) => {
    try {
      localStorage.setItem(HINT_KEY, '1')
    } catch {
      // (it'll be asked again next time)
    }
    setAsking(false)
    if (open === null) return // closed: just told
    const front = albumsRef.current[Math.round(goal.current)]
    if (open && front) navigate(`/library/albums/${front.item_key}`)
    else if (!open) flipFront()
  }
  const drag = useRef<{
    x: number
    y: number
    id: number
    from: number
    on: number | null
    moved: boolean
    t: number
    v: number
    along: number
  } | null>(null)
  const onPointerDown = (e: ReactPointerEvent<HTMLDivElement>) => {
    if (e.button !== 0) return
    const on = (e.target as HTMLElement).closest<HTMLElement>('[data-index]')
    drag.current = {
      x: e.clientX,
      y: e.clientY,
      id: e.pointerId,
      from: pos.current,
      on: on ? Number(on.dataset.index) : null,
      moved: false,
      t: performance.now(),
      v: 0,
      along: 0,
    }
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
      if (s.on !== goal.current) return go(s.on)
      // Turned over: a click turns it back (not only Esc).
      if (flipTo.current > 0) {
        window.clearTimeout(openTimer.current)
        lastClick.current = null
        return unflip()
      }
      // On the one in front: a click opens it, a double click flips it. So a click waits
      // a moment to see if another follows.
      const now = performance.now()
      if (lastClick.current && lastClick.current.on === s.on && now - lastClick.current.at < LOOK.doubleClick) {
        window.clearTimeout(openTimer.current)
        lastClick.current = null
        flipFront()
      } else {
        lastClick.current = { on: s.on, at: now }
        window.clearTimeout(openTimer.current)
        openTimer.current = window.setTimeout(() => {
          lastClick.current = null
          if (!albumsRef.current[s.on!]) return
          if (hintSeen()) navigate(`/library/albums/${albumsRef.current[s.on!]!.item_key}`)
          else setAsking(true) // the first time: say what a click and a double click do
        }, LOOK.doubleClick)
      }
    }
  }
  const onPointerCancel = () => {
    drag.current = null
    dragging.current = false
    go(pos.current)
  }

  const sleeveOf = useCallback((i: number) => parts.current.get(i)?.el?.querySelector<HTMLElement>('.flow-sleeve') ?? null, [])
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

  if (albums.length === 0) return <p className="text-sm text-muted">No albums match.</p>
  const album = loaded ?? placeholder(current)

  const shown: number[] = []
  for (let i = range[0]; i <= Math.min(range[1], last); i++) shown.push(i)
  const plays = album.plays ?? 0
  const level = wearLevel(album.plays, album.play_rank)
  const sealed = !plays
  const rank = wearRank(album.play_rank)

  return (
    // (isolate: the albums' own layers, and the buttons over them, stay under the bar, the
    // panels and now playing.)
    <div ref={outerRef} className="isolate space-y-4">
      {/* Moving through them, above them: the slider, then the A–Z. */}
      <div className="grid justify-items-center gap-1.5">
        <div className="flex w-full max-w-xl items-center gap-3">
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
        {index && index.length > 1 && <JumpTo index={index} current={current} onJump={go} />}
      </div>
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
          {shown.map((i) => {
            const a = albums[i] ?? placeholder(i)
            return (
              <Sleeve
                key={a.item_key}
                index={i}
                libraryId={libraryId}
                album={a}
                mode={mode}
                wear={mode === 'crate' ? wearLevel(a.plays, a.play_rank) : 0}
                sealed={mode === 'crate' && Boolean(albums[i]) && !a.plays}
                colour={colours.get(a.item_key) ?? null}
                back={(mode === 'crate' || flipped === i) && albums[i] ? backOf(a, flipped === i) : null}
                register={register}
                onColour={onColour}
              />
            )
          })}
          {flipped !== null && albums[flipped] && (
            // The flipped album's record: black, or in colour for a special edition.
            <div ref={lpRef} aria-hidden className="flow-lp" style={{ visibility: 'hidden' }}>
              <div style={{ background: recordLook(albums[flipped]!) }}>
                <div
                  className="flow-label"
                  style={{
                    background: rgb(colours.get(albums[flipped]!.item_key) ?? NO_COLOUR),
                    inset: `${labelInset(recordInches(albums[flipped]!.release_type))}%`,
                  }}
                >
                  <div className="absolute inset-[44%] rounded-full bg-black/85" />
                </div>
              </div>
            </div>
          )}
        </div>
        {turned && flipped !== null && albums[flipped] && (
          <BackSongs
            key={albums[flipped]!.item_key}
            libraryId={libraryId}
            album={albums[flipped]!}
            tracks={tracks.get(albums[flipped]!.item_key) ?? []}
            sleeve={sleeveOf}
            index={flipped}
            stage={stageRef}
          />
        )}
        {mode === 'stage' && onWide && (
          <Tooltip content={wide ? 'Back to the page’s width' : 'Wider: the window’s width'} className="absolute bottom-3 right-3 z-[5000]">
            <button
              type="button"
              aria-pressed={wide}
              aria-label={wide ? 'Back to the page’s width' : 'Wider: the window’s width'}
              onClick={() => onWide(!wide)}
              className="flex size-8 items-center justify-center rounded-full bg-black/45 text-white/80 backdrop-blur hover:bg-black/60 hover:text-white"
            >
              <svg
                viewBox="0 0 24 24"
                className="size-4"
                fill="none"
                stroke="currentColor"
                strokeWidth="2"
                strokeLinecap="round"
                strokeLinejoin="round"
                aria-hidden
              >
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
        {loaded ? (
          <Link
            to={`/library/albums/${album.item_key}`}
            className="max-w-full truncate font-display text-lg font-semibold hover:underline"
            {...menuProps({
              kind: 'album',
              libraryId,
              key: album.item_key,
              title: album.title,
              artist: album.artist_title,
              artistKey: album.artist_item_key,
              thumb: album.thumb,
            })}
          >
            {album.title}
          </Link>
        ) : (
          <span className="font-display text-lg font-semibold text-muted">…</span>
        )}
        <p className="flex max-w-full flex-wrap items-center justify-center gap-x-1.5 text-sm text-muted">
          {showArtist && album.artist_title && (
            <>
              {album.artist_item_key ? (
                <Link
                  to={`/library/artists/${album.artist_item_key}`}
                  className="hover:text-text hover:underline"
                  {...menuProps({ kind: 'artist', libraryId, key: album.artist_item_key, title: album.artist_title })}
                >
                  {album.artist_title}
                </Link>
              ) : (
                <span>{album.artist_title}</span>
              )}
              <span aria-hidden>·</span>
            </>
          )}
          {loaded && (
            <span>
              {[
                album.year,
                album.release_type && album.release_type !== 'Album' ? album.release_type : null,
                `${formatCount(plays)} ${plays === 1 ? 'scrobble' : 'scrobbles'}`,
              ]
                .filter(Boolean)
                .join(' · ')}
            </span>
          )}
          {mode === 'crate' && loaded && (
            <Tooltip content={`${wearName(level, sealed)}${rank ? `, ${rank}` : ''}`}>
              <span className="ml-1 inline-block h-1 w-12 overflow-hidden rounded-full bg-border align-middle">
                <span className="block h-full bg-accent" style={{ width: `${Math.round(level * 100)}%` }} />
              </span>
            </Tooltip>
          )}
        </p>
        {loaded && (
          <RateStars
            libraryId={libraryId}
            itemKey={album.item_key}
            value={album.user_rating ?? null}
            label={`Rate ${album.title}`}
            size="size-4"
          />
        )}
      </div>
      {asking && (
        <Dialog title="Open the album, or flip it?" onClose={() => answer(null)} panelClassName="w-full max-w-md">
          <div className="space-y-4 text-sm">
            <p>
              A click opens the album’s page. A <strong>double click</strong> flips the cover round to its back showing its track list (the{' '}
              <kbd className="rounded border border-border px-1">F</kbd> key does too; a click,{' '}
              <kbd className="rounded border border-border px-1">F</kbd> again or{' '}
              <kbd className="rounded border border-border px-1">Esc</kbd> flips it back).
            </p>
            <div className="flex flex-wrap gap-2">
              <Button variant="primary" onClick={() => answer(true)}>
                Open the album
              </Button>
              <Button onClick={() => answer(false)}>Flip the cover</Button>
            </div>
          </div>
        </Dialog>
      )}
    </div>
  )
}

/** One album: the sleeve (cover, back, wear), its shading and reflection, and in the crate
 * its top edge. */
const Sleeve = memo(function Sleeve({
  index,
  libraryId,
  album,
  mode,
  wear,
  sealed,
  colour,
  back,
  register,
  onColour,
}: {
  index: number
  libraryId: number
  album: FlowAlbum
  mode: FlowMode
  wear: number
  /** Not played yet: in its plastic sleeve. */
  sealed: boolean
  colour: Rgb | null
  back: string | null
  register: (i: number, part: keyof Parts, node: HTMLElement | null) => void
  onColour: (key: number, colour: Rgb) => void
}) {
  const src = imageUrl(libraryId, album.thumb, 512)
  const tone = colour ?? NO_COLOUR
  const overlay = !sealed && wear ? wearOverlay(album.item_key, wear) : null
  // Still sealed: in plastic a little bigger than the album, each with its own kind of sleeve and reflection.
  const plastic = sealed ? plasticSleeve(plasticKind(album.item_key).type, album.item_key) : null
  return (
    <>
      <div ref={(n) => register(index, 'el', n)} data-index={index} data-key={album.item_key} aria-hidden className="flow-item">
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
                if (found) onColour(album.item_key, found)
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
          {back && <img ref={(n) => register(index, 'back', n)} src={back} alt="" draggable={false} style={{ visibility: 'hidden' }} />}
          {overlay && <img src={overlay} alt="" draggable={false} />}
        </div>
        {plastic && (
          <div
            ref={(n) => register(index, 'plastic', n)}
            aria-hidden
            className="flow-plastic"
            data-clipped={plastic.clip ? '' : undefined}
            style={{
              left: `${-plastic.pad.l * 100}%`,
              top: `${-plastic.pad.t * 100}%`,
              width: `${(1 + plastic.pad.l + plastic.pad.r) * 100}%`,
              height: `${(1 + plastic.pad.t + plastic.pad.b) * 100}%`,
              clipPath: plastic.clip ?? undefined,
              borderRadius: plastic.round || undefined,
            }}
          >
            <img src={plastic.url} alt="" draggable={false} />
            <div className="flow-glare" style={glareStyle(plasticKind(album.item_key).glare)} />
          </div>
        )}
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

/** A flipped album's songs, over its back where they're drawn: a click plays the album from that
 * song. (The back is a picture; these sit on its rows.) */
/** The album's record, as it's pressed (vinylOf): black, or coloured. */
function recordLook(a: FlowAlbum): string {
  const pressed = vinylOf(a.item_key, a.title, a.year)
  return vinylLook(a.item_key, pressed.coloured, pressed.kind)
}

function BackSongs({
  libraryId,
  album,
  tracks,
  sleeve,
  index,
  stage,
}: {
  libraryId: number
  album: FlowAlbum
  tracks: { title: string; item_key?: number }[]
  sleeve: (index: number) => HTMLElement | null
  index: number
  stage: RefObject<HTMLDivElement | null>
}) {
  const [box, setBox] = useState<{ left: number; top: number; side: number } | null>(null)
  useLayoutEffect(() => {
    const measure = () => {
      const el = sleeve(index)
      const within = stage.current?.getBoundingClientRect()
      if (!el || !within) return setBox(null)
      const r = el.getBoundingClientRect()
      setBox({ left: r.left - within.left, top: r.top - within.top, side: r.width })
    }
    measure()
    window.addEventListener('resize', measure)
    return () => window.removeEventListener('resize', measure)
  }, [sleeve, index, stage])
  if (!box) return null
  const pct = (n: number) => `${(n / 400) * 100}%`
  return (
    // (Only its tracks take a click: anywhere else on the back reaches the album, turning it
    // back to its front.)
    <div
      className="pointer-events-none absolute z-[4000]"
      style={{ left: box.left, top: box.top, width: box.side, height: box.side }}
      role="list"
      aria-label={`${album.title}: tracks`}
    >
      {backRows(tracks.length).map(({ k, x, y, row, width }) => {
        const t = tracks[k]
        if (t.item_key === undefined) return null
        return (
          <button
            key={k}
            type="button"
            role="listitem"
            aria-label={`Play ${t.title}`}
            onPointerDown={(e) => e.stopPropagation()}
            onClick={() => void play(libraryId, { kind: 'album', key: album.item_key, start_item_key: t.item_key }, album.title)}
            className="pointer-events-auto absolute rounded-sm hover:bg-white/15 focus-visible:bg-white/15 focus-visible:outline-2 focus-visible:outline-white"
            style={{ left: pct(x - 5), top: pct(y - 12), width: pct(width + 8), height: pct(Math.max(14, row - 1)) }}
          />
        )
      })}
    </div>
  )
}

const LETTERS = Array.from({ length: 26 }, (_, i) => String.fromCharCode(65 + i))

/** Letters (or decades) to jump to: A to Z with the ones nothing starts with dimmed, or the
 * decades there are; the one the album in front is under is lit. `vertical`: down a page's
 * side, not across (a letter's narrower jumps pop out beside it). */
export type IndexEntry = { label: string; position: number; parts?: { label: string; position: number }[] }

/** How long the pointer rests on a letter before its narrower jumps pop out (ms). */
const PARTS_AFTER = 1000

export function JumpTo({
  index,
  current,
  onJump,
  vertical = false,
  className = '',
}: {
  index: IndexEntry[]
  current: number
  onJump: (position: number) => void
  vertical?: boolean
  className?: string
}) {
  const at = new Map(index.map((e) => [e.label, e]))
  const letters = index.every((e) => e.label.length === 1)
  // (Numbers and symbols after Z, as the lists have them.)
  const labels = letters ? [...LETTERS, ...(at.has('#') ? ['#'] : [])] : index.map((e) => e.label)
  // The one in front is under the last that starts at or before it.
  const here = index.reduce<string | null>((found, e) => (e.position <= current ? e.label : found), null)
  // A letter with many albums: resting on it a moment pops out its narrower jumps (LA, LE…).
  const [open, setOpen] = useState<string | null>(null)
  const timer = useRef(0)
  useEffect(() => () => window.clearTimeout(timer.current), [])
  const rest = (label: string) => {
    window.clearTimeout(timer.current)
    if (open) return setOpen(at.get(label)?.parts?.length ? label : null)
    if (at.get(label)?.parts?.length) timer.current = window.setTimeout(() => setOpen(label), PARTS_AFTER)
  }
  const leave = () => {
    window.clearTimeout(timer.current)
    timer.current = window.setTimeout(() => setOpen(null), 300)
  }
  const parts = open ? (at.get(open)?.parts ?? []) : []
  return (
    <nav
      aria-label="Jump to"
      className={`flex ${vertical ? 'flex-col items-stretch' : 'relative max-w-full flex-wrap justify-center gap-x-0.5 gap-y-1'} ${className}`}
      onMouseLeave={leave}
    >
      {labels.map((label) => {
        const entry = at.get(label)
        const position = entry?.position
        return (
          <span key={label} className={vertical ? 'relative flex min-h-0 flex-1 basis-5' : 'relative'}>
            <button
              type="button"
              disabled={position === undefined}
              aria-label={`Jump to ${label}`}
              aria-current={label === here ? 'true' : undefined}
              aria-expanded={entry?.parts?.length ? open === label : undefined}
              onMouseEnter={() => rest(label)}
              onClick={() => position !== undefined && onJump(position)}
              className={`min-w-6 rounded px-1 text-xs font-medium tabular-nums ${vertical ? 'min-h-0 flex-1 leading-none' : 'py-0.5'} ${
                label === here
                  ? 'bg-accent text-on-accent'
                  : position === undefined
                    ? 'text-muted/40'
                    : 'text-muted hover:bg-surface-2 hover:text-text'
              }`}
            >
              {label}
            </button>
            {open === label && parts.length > 0 && (
              <span
                role="group"
                aria-label={`Within ${label}`}
                onMouseEnter={() => window.clearTimeout(timer.current)}
                className={`absolute z-30 flex gap-0.5 rounded-lg border border-border glass bg-surface p-1 shadow-xl ${
                  vertical ? 'right-full top-1/2 mr-1 -translate-y-1/2' : 'left-1/2 top-full mt-1 -translate-x-1/2'
                }`}
              >
                {parts.map((p) => (
                  <button
                    key={p.label}
                    type="button"
                    aria-label={`Jump to ${p.label}`}
                    onClick={() => {
                      onJump(p.position)
                      setOpen(null)
                    }}
                    className="whitespace-nowrap rounded px-1.5 py-0.5 text-xs font-medium text-muted hover:bg-surface-2 hover:text-text"
                  >
                    {p.label}
                  </button>
                ))}
              </span>
            )}
          </span>
        )
      })}
    </nav>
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
      className="flex size-9 shrink-0 items-center justify-center rounded-full border border-border text-muted hover:text-text disabled:opacity-40"
    >
      <svg
        viewBox="0 0 24 24"
        className="size-4"
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
        aria-hidden
      >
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
  // (The sliding accent pill, as every row of toggles has.)
  const pill = useSlidingPill<HTMLDivElement>(true, value)
  return (
    <div
      ref={pill.box}
      className="pop-seg seg-morph relative inline-flex rounded-lg border border-border bg-surface-2 p-0.5"
      data-slide
      role="group"
      aria-label="Show the albums as"
    >
      {pill.node}
      {VIEW_NAMES.filter(([view]) => !views || views.includes(view)).map(([view, name]) => (
        <Tooltip key={view} content={name}>
          <button
            type="button"
            aria-label={name}
            aria-pressed={view === value}
            onClick={() => onChange(view)}
            className={`relative z-[1] flex h-full items-center rounded-md px-2 py-1.5 transition-colors duration-300 motion-reduce:transition-none ${view === value ? 'text-on-accent' : 'text-muted hover:text-text'}`}
          >
            <svg
              viewBox="0 0 24 24"
              className="size-[1.15rem]"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.7"
              strokeLinecap="round"
              strokeLinejoin="round"
              aria-hidden
            >
              <path d={VIEW_ICONS[view]} />
            </svg>
          </button>
        </Tooltip>
      ))}
    </div>
  )
}
