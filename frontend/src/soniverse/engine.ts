import { css, densC, densColour, densL, oklab, styleColour, type Genre, type MapArtist, type Rgb } from './colours'

/**
 * The soniverse's map (Library → Soniverse): the artists drawn on a canvas, in 3D (turned,
 * moved and flown through) or 2D, coloured by genre or by how crowded they are, with their
 * names where there's room. It keeps what's chosen and tells the page when that changes;
 * the page draws everything around it.
 */

const TAU = Math.PI * 2
const clamp = (v: number, a: number, b: number) => Math.max(a, Math.min(b, v))

export type View = '3d' | '2d'
export type Colouring = 'genre' | 'density'
export type MoveKey = 'Meta' | 'Ctrl' | 'Alt'
/** A Shift-click's way: from one artist to another, and the artists on it in order. */
export type Way = { a: number; b: number; way: number[] }

/** How many artists light up when one is chosen, and come along with each of several. */
export const NEAR = 8
export const SIMILAR = 4
// How far an artist's share of the density field reaches, in map units.
const FIELD_R = 0.2
const CELL = 6
const HOME3 = { pitch: 0.28, dist: 3.6, t: [0, 0, 0] as [number, number, number] }
// Zooming in 3D goes towards the pointer until this close, then on through the map.
const NEAREST = 0.45
const PAUSE_MS = 6000
// The density field's falloff, looked up.
const GK = new Float32Array(257)
for (let k = 0; k <= 256; k++) GK[k] = Math.exp(-(k / 64) / 2)

type Cam3 = { yaw: number; pitch: number; dist: number; t: [number, number, number] }
type Cam2 = { x: number; y: number; s: number }
type Anim = { cam: Record<string, unknown>; from: Record<string, unknown>; to: Record<string, unknown>; t0: number }
type Drag = { x: number; y: number; x0: number; y0: number; pan: boolean; moved: boolean }

function rng(seed: number) {
  let x = seed >>> 0 || 1
  return () => {
    x ^= x << 13
    x >>>= 0
    x ^= x >> 17
    x ^= x << 5
    x >>>= 0
    return x / 4294967296
  }
}

export const IS_MAC = typeof navigator !== 'undefined' && /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent)
/** The key that adds an artist to the choice: ⌘ on a Mac, Ctrl elsewhere. */
/**
 * The artist most at the centre of the map: the nearest to the middle of every artist shown
 * (in the view's own places, 2D or 3D). -1 with none shown.
 */
export function centreMost(artists: MapArtist[], hidden: Set<number>, view: View): number {
  const shown = artists.flatMap((a, i) => (hidden.has(a.gi) ? [] : [i]))
  if (!shown.length) return -1
  const at = (i: number): number[] => (view === '3d' ? artists[i].p3 : artists[i].p2)
  const middle = at(shown[0]).map((_, d) => shown.reduce((sum, i) => sum + at(i)[d], 0) / shown.length)
  const away = (i: number) => at(i).reduce((sum, v, d) => sum + (v - middle[d]) ** 2, 0)
  return shown.reduce((best, i) => (away(i) < away(best) ? i : best))
}

export const pickOn = (e: { metaKey: boolean; ctrlKey: boolean }) => (IS_MAC ? e.metaKey : e.ctrlKey)

export class SoniverseMap {
  artists: MapArtist[] = []
  genres: Genre[] = []
  view: View = '3d'
  colour: Colouring = 'genre'
  black = true
  names = true
  turning = true
  moveKey: MoveKey = IS_MAC ? 'Meta' : 'Ctrl'
  hidden = new Set<number>()
  focusGenre: number | null = null
  withSimilar = true
  /** No names anywhere: a share link that leaves them out. */
  nameless = false
  // What's chosen: one (sel), or several (picked), and Shift-click's ways between them.
  sel = -1
  hov = -1
  picked: number[] = []
  anchor = -1
  tail = -1
  paths: Way[] = []

  /** Something chosen changed (the page redraws its card). */
  onChoice: () => void = () => undefined
  /** The pointer is over an artist (or not): where, for the tooltip. */
  onHover: (i: number, x: number, y: number) => void = () => undefined
  /** Where the page's own parts sit on the map, kept clear of names. */
  obstacles: () => DOMRect[] = () => []

  private ctx: CanvasRenderingContext2D
  private W = 0
  private H = 0
  private dpr = 1
  private f3 = 600
  private cam3: Cam3 = { yaw: 0.5, ...structuredClone(HOME3) }
  private cam2: Cam2 = { x: 0, y: 0, s: 200 }
  private fit2 = 200
  private home3 = HOME3.dist
  private cloudR = 1.6
  private refs = { p3: 1, p2: 1 }
  private anim: Anim | null = null
  private dragging: Drag | null = null
  private pauseTurn = 0
  private turningRound = 0
  private dirty = true
  private last = performance.now()
  private raf = 0
  private colours: Rgb[] = []
  private colourKey = ''
  private sx = new Float32Array(0)
  private sy = new Float32Array(0)
  private sr = new Float32Array(0)
  private sd = new Float32Array(0)
  private fade = new Float32Array(0)
  private vis = new Uint8Array(0)
  private labelA = new Map<number, number>()
  private lastLabels = performance.now()
  private labelBusy = false
  private sprites = new Map<string, HTMLCanvasElement>()
  private stars: { p: [number, number, number]; a: number }[] = []
  private field = document.createElement('canvas')
  private acc: Float32Array | null = null
  private img: ImageData | null = null
  private resizer: ResizeObserver
  private off: (() => void)[] = []

  private canvas: HTMLCanvasElement

  constructor(canvas: HTMLCanvasElement) {
    this.canvas = canvas
    this.ctx = canvas.getContext('2d')!
    const r = rng(7)
    const gauss = () => {
      let u = 0
      while (!u) u = r()
      return Math.sqrt(-2 * Math.log(u)) * Math.cos(TAU * r())
    }
    this.stars = Array.from({ length: 700 }, () => {
      const v = [gauss(), gauss(), gauss()]
      const n = Math.hypot(...v)
      const d = 9 + r() * 12
      return { p: [(v[0] / n) * d, (v[1] / n) * d, (v[2] / n) * d], a: 0.15 + r() * 0.5 }
    })
    this.resizer = new ResizeObserver(() => this.resize())
    this.resizer.observe(canvas)
    this.listen()
    this.resize()
    this.raf = requestAnimationFrame(this.frame)
  }

  destroy() {
    cancelAnimationFrame(this.raf)
    this.resizer.disconnect()
    for (const f of this.off) f()
  }

  setData(artists: MapArtist[], genres: Genre[]) {
    this.artists = artists
    this.genres = genres
    const ds = artists.map((a) => Math.hypot(...a.p3)).sort((x, y) => x - y)
    this.cloudR = ds[Math.floor(ds.length * 0.95)] ?? 1.6
    this.refs = { p3: this.crowdRef('p3'), p2: this.crowdRef('p2') }
    this.colourKey = ''
    this.labelA.clear()
    this.chose([], -1)
    this.resetView(false)
  }

  /** What counts as fully crowded in the density field: the 97th percentile of the field at
   * the artists (some of them, in a big library). */
  private crowdRef(key: 'p3' | 'p2'): number {
    const A = this.artists
    if (!A.length) return 1
    const s2 = 2 * (FIELD_R / 2) ** 2
    const step = Math.max(1, Math.floor(A.length / 1500))
    const sums: number[] = []
    for (let i = 0; i < A.length; i += step) {
      const p = A[i][key]
      let s = 0
      for (const b of A) {
        let d = 0
        for (let k = 0; k < p.length; k++) d += (p[k] - b[key][k]) ** 2
        if (d < 4 * s2) s += Math.exp(-d / s2)
      }
      sums.push(s)
    }
    sums.sort((x, y) => x - y)
    return sums[Math.floor(sums.length * 0.97)] || 1
  }

  /** How the page wants it drawn. */
  setOptions(o: { colour: Colouring; black: boolean; names: boolean; turning: boolean; moveKey: MoveKey; nameless?: boolean }) {
    Object.assign(this, o)
    this.dirty = true
  }

  /** A genre brought forward (the legend, hovered), or none. */
  setFocus(gi: number | null) {
    this.focusGenre = gi
    this.dirty = true
  }

  setView(view: View) {
    if (view === this.view) return
    this.view = view
    this.colourKey = ''
    this.labelA.clear()
    this.resetView(false)
  }

  // ---------- camera ----------

  resetView(animate = true) {
    if (this.view === '3d') {
      this.home3 = this.fit3()
      const to = { yaw: this.cam3.yaw, ...structuredClone(HOME3), dist: this.home3 }
      if (animate) this.flyCam(to)
      else Object.assign(this.cam3, to)
    } else {
      let [x0, x1, y0, y1] = [Infinity, -Infinity, Infinity, -Infinity]
      for (const a of this.artists) {
        x0 = Math.min(x0, a.p2[0])
        x1 = Math.max(x1, a.p2[0])
        y0 = Math.min(y0, a.p2[1])
        y1 = Math.max(y1, a.p2[1])
      }
      if (!this.artists.length) [x0, x1, y0, y1] = [-1, 1, -1, 1]
      this.fit2 = Math.min(this.W / ((x1 - x0) * 1.12 || 1), this.H / ((y1 - y0) * 1.12 || 1)) || 200
      const to = { x: (x0 + x1) / 2, y: (y0 + y1) / 2, s: this.fit2 }
      if (animate) this.flyCam(to)
      else Object.assign(this.cam2, to)
    }
    this.dirty = true
  }

  /** How far away to start in 3D: near enough for the map to fill the view, whatever its shape.
   * The few artists furthest out don't count, or everybody else would be small. */
  private fit3(): number {
    if (this.artists.length < 20) return HOME3.dist
    const out = this.artists.map((a) => Math.hypot(...a.p3)).sort((a, b) => a - b)
    const reach = out[Math.floor((out.length - 1) * 0.8)]
    return clamp(reach * 2.1, 1.4, HOME3.dist)
  }

  private flyCam(to: Partial<Cam3> | Partial<Cam2>) {
    const cam = (this.view === '3d' ? this.cam3 : this.cam2) as unknown as Record<string, unknown>
    this.anim = { cam, from: structuredClone(cam), to: to as Record<string, unknown>, t0: performance.now() }
    this.dirty = true
  }

  flyTo(i: number) {
    const a = this.artists[i]
    if (!a) return
    if (this.view === '3d') this.flyCam({ yaw: this.cam3.yaw, pitch: this.cam3.pitch, dist: Math.min(this.cam3.dist, 1.1), t: [...a.p3] })
    else this.flyCam({ x: a.p2[0], y: a.p2[1], s: Math.max(this.cam2.s, this.fit2 * 4) })
  }

  private stepAnim(now: number) {
    const anim = this.anim
    if (!anim) return
    const k = clamp((now - anim.t0) / 700, 0, 1)
    const e = k < 0.5 ? 4 * k ** 3 : 1 - (-2 * k + 2) ** 3 / 2
    for (const key of Object.keys(anim.to)) {
      const f = anim.from[key]
      const t = anim.to[key]
      if (Array.isArray(f)) anim.cam[key] = (f as number[]).map((x, i) => x + ((t as number[])[i] - x) * e)
      else if (key === 's' || key === 'dist')
        anim.cam[key] = Math.exp(Math.log(f as number) + (Math.log(t as number) - Math.log(f as number)) * e)
      else anim.cam[key] = (f as number) + ((t as number) - (f as number)) * e
    }
    if (k >= 1) this.anim = null
  }

  /** World offset → camera space. */
  private rot(v: number[]): [number, number, number] {
    const { yaw, pitch } = this.cam3
    const [cy, sy, cp, sp] = [Math.cos(yaw), Math.sin(yaw), Math.cos(pitch), Math.sin(pitch)]
    const x1 = cy * v[0] + sy * v[2]
    const z1 = -sy * v[0] + cy * v[2]
    return [x1, cp * v[1] - sp * z1, sp * v[1] + cp * z1]
  }

  /** Camera space → world offset. */
  private unrot(v: number[]): [number, number, number] {
    const { yaw, pitch } = this.cam3
    const [cy, sy, cp, sp] = [Math.cos(yaw), Math.sin(yaw), Math.cos(pitch), Math.sin(pitch)]
    const y = cp * v[1] + sp * v[2]
    const z1 = -sp * v[1] + cp * v[2]
    return [cy * v[0] - sy * z1, y, sy * v[0] + cy * z1]
  }

  /** Zooming in 3D: towards the pointer until close, then on through the map along the same
   * line. The point the map turns round moves with you, so you come out the other side. */
  private zoom3(x: number, y: number, z: number) {
    const cam = this.cam3
    if (z >= 1) {
      cam.dist = Math.min(12, cam.dist * z)
      return
    }
    const ray = [(x - this.W / 2) / this.f3, -(y - this.H / 2) / this.f3, -1]
    const len = Math.hypot(...ray)
    const dir = this.unrot(ray.map((v) => v / len))
    const nd = cam.dist * z
    if (nd >= NEAREST) {
      const k = cam.dist / this.f3
      const m = this.unrot([(x - this.W / 2) * k, -(y - this.H / 2) * k, 0])
      cam.t = cam.t.map((v, i) => v + m[i] * (1 - nd / cam.dist)) as Cam3['t']
      cam.dist = nd
    } else {
      const step = cam.dist - nd + (1 - z) * 0.6
      cam.dist = NEAREST
      cam.t = cam.t.map((v, i) => v + dir[i] * step) as Cam3['t']
      this.faceBack()
    }
  }

  /** Out the far side, with the map behind you: turn round to face it, from where you are. */
  private faceBack() {
    const cam = this.cam3
    const back = this.unrot([0, 0, cam.dist])
    const P = cam.t.map((v, i) => v + back[i])
    const toC = HOME3.t.map((v, i) => v - P[i])
    const far = Math.hypot(...toC)
    const fwd = this.unrot([0, 0, -1])
    const ahead = fwd.reduce((s, v, i) => s + v * toC[i], 0)
    if (far < this.cloudR * 1.05 || ahead > 0) return
    const v = toC.map((x) => -x / far)
    let yaw = Math.atan2(-v[0], v[2])
    while (yaw - cam.yaw > Math.PI) yaw -= TAU
    while (cam.yaw - yaw > Math.PI) yaw += TAU
    this.flyCam({ yaw, pitch: Math.asin(clamp(v[1], -1, 1)), dist: far, t: [...HOME3.t] })
    this.turningRound = performance.now() + 800
  }

  /** Turning has no stops: over the top and round. Upside down, left and right swap back. */
  private turn3(dx: number, dy: number) {
    const upright = Math.cos(this.cam3.pitch) >= 0 ? 1 : -1
    this.cam3.yaw += dx * upright
    this.cam3.pitch = Math.atan2(Math.sin(this.cam3.pitch + dy), Math.cos(this.cam3.pitch + dy))
  }

  private move3(dx: number, dy: number) {
    const k = this.cam3.dist / this.f3
    const m = this.unrot([-dx * k, dy * k, 0])
    this.cam3.t = this.cam3.t.map((v, i) => v + m[i]) as Cam3['t']
  }

  /** Zoom by a step (the keys): in or out, about the middle. */
  /** Zooming by `z` (under 1: in) about a point on the canvas: the wheel's and a pinch's. */
  private zoomAt(x: number, y: number, z: number) {
    if (this.view === '2d') {
      const cam = this.cam2
      const wx = cam.x + (x - this.W / 2) / cam.s
      const wy = cam.y - (y - this.H / 2) / cam.s
      cam.s = clamp(cam.s / z, this.fit2 * 0.4, this.fit2 * 200)
      cam.x = wx - (x - this.W / 2) / cam.s
      cam.y = wy + (y - this.H / 2) / cam.s
    } else this.zoom3(x, y, z)
    this.dirty = true
  }

  /** Moving the map by a drag's (or two fingers') steps on the canvas. */
  private pan(dx: number, dy: number) {
    if (this.view === '2d') {
      this.cam2.x -= dx / this.cam2.s
      this.cam2.y += dy / this.cam2.s
    } else this.move3(dx, dy)
  }

  zoomStep(inwards: boolean) {
    const z = inwards ? 0.8 : 1.25
    if (this.view === '2d') this.cam2.s = clamp(this.cam2.s / z, this.fit2 * 0.4, this.fit2 * 200)
    else this.zoom3(this.W / 2, this.H / 2, z)
    this.held()
  }

  private held() {
    this.anim = null
    this.pauseTurn = performance.now() + PAUSE_MS
    this.dirty = true
  }

  // ---------- choosing ----------

  private chose(list: number[], anchor: number, paths: Way[] = []) {
    this.picked = list
    this.anchor = anchor
    this.tail = anchor
    this.paths = paths
    this.sel = list.length === 1 ? list[0] : -1
    this.dirty = true
    this.onChoice()
  }

  select(i: number) {
    this.chose(i >= 0 ? [i] : [], i)
  }

  /** ⌘-click (Ctrl-click): add one, or take it away. */
  toggle(i: number) {
    const has = this.picked.includes(i)
    this.chose(has ? this.picked.filter((j) => j !== i) : [...this.picked, i], i, this.paths)
  }

  /** Shift-click: from the first one chosen to this one, and the artists on the way, in
   * order (the ones near the line between them). With ⌘ (Ctrl) too, the way is added to
   * what's chosen and goes on from where the last one ended: A, then B, then C. */
  between(i: number, keep = false) {
    const a = keep && this.tail >= 0 ? this.tail : this.anchor
    if (a < 0 || a === i) return this.select(i)
    const A = this.artists
    const P = A[a].p3
    const Q = A[i].p3
    const ab = Q.map((v, k) => v - P[k])
    const L2 = ab.reduce((s, v) => s + v * v, 0) || 1e-9
    const w = Math.max(0.04, Math.sqrt(L2) * 0.04)
    const way: [number, number][] = []
    A.forEach((x, j) => {
      if (this.hidden.has(x.gi)) return
      const ap = x.p3.map((v, k) => v - P[k])
      const t = clamp(ap.reduce((s, v, k) => s + v * ab[k], 0) / L2, 0, 1)
      if (Math.hypot(...ap.map((v, k) => v - ab[k] * t)) < w) way.push([t, j])
    })
    way.sort((x, y) => x[0] - y[0])
    const ids = way.map((x) => x[1])
    if (!keep) {
      this.chose(ids, a, [{ a, b: i, way: ids }])
      this.tail = i
      return
    }
    const have = new Set(this.picked)
    this.chose([...this.picked, ...ids.filter((j) => !have.has(j))], i, [...this.paths, { a, b: i, way: ids }])
  }

  /** With two or more chosen: them, and (unless switched off) the artists that sound most
   * like each, each right after the one they sound like, so a way keeps its order. */
  everyone(): number[] {
    const ids = this.picked
    if (ids.length < 2 || !this.withSimilar) return ids
    const seen = new Set(ids)
    const out: number[] = []
    for (const j of ids) {
      out.push(j)
      for (const k of this.artists[j].near.slice(0, SIMILAR))
        if (!seen.has(k) && !this.hidden.has(this.artists[k].gi)) {
          seen.add(k)
          out.push(k)
        }
    }
    return out
  }

  /** How many more the switch would bring along. */
  similarCount(): number {
    const ids = this.picked
    if (ids.length < 2) return 0
    const seen = new Set(ids)
    let n = 0
    for (const j of ids)
      for (const k of this.artists[j].near.slice(0, SIMILAR))
        if (!seen.has(k) && !this.hidden.has(this.artists[k].gi)) {
          seen.add(k)
          n++
        }
    return n
  }

  setWithSimilar(on: boolean) {
    this.withSimilar = on
    this.dirty = true
    this.onChoice()
  }

  /** A genre hidden or shown: the chosen ones in it go. */
  setHidden(hidden: Set<number>) {
    this.hidden = hidden
    if (this.focusGenre !== null && hidden.has(this.focusGenre)) this.focusGenre = null
    if (this.picked.some((j) => hidden.has(this.artists[j].gi)))
      this.chose(
        this.picked.filter((j) => !hidden.has(this.artists[j].gi)),
        -1,
      )
    this.dirty = true
  }

  // ---------- pointer and keys ----------

  private moveOn(e: { metaKey: boolean; ctrlKey: boolean; altKey: boolean }) {
    return this.moveKey === 'Meta' ? e.metaKey : this.moveKey === 'Ctrl' ? e.ctrlKey : e.altKey
  }

  /** The artist at a point (`slack`: how far off it may be, more for a finger than a mouse). */
  private hit(x: number, y: number, slack = 5): number {
    let best = -1
    let bd = Infinity
    for (let i = 0; i < this.artists.length; i++) {
      if (!this.vis[i] || (this.focusGenre !== null && this.artists[i].gi !== this.focusGenre)) continue
      const d = Math.hypot(this.sx[i] - x, this.sy[i] - y)
      if (d > Math.max(this.sr[i], 3) + slack) continue
      const score = this.view === '3d' ? this.sd[i] + d * 0.002 : d
      if (score < bd) {
        bd = score
        best = i
      }
    }
    return best
  }

  private listen() {
    const c = this.canvas
    const local = (e: { clientX: number; clientY: number }) => {
      const r = c.getBoundingClientRect()
      return [e.clientX - r.left, e.clientY - r.top]
    }
    const on = <K extends keyof HTMLElementEventMap>(type: K, fn: (e: HTMLElementEventMap[K]) => void, opts?: AddEventListenerOptions) => {
      c.addEventListener(type, fn, opts)
      this.off.push(() => c.removeEventListener(type, fn, opts))
    }
    on('contextmenu', (e) => e.preventDefault())
    // Fingers on the map: one turns it (moves it, in 2D), two pinch to zoom and move it
    // together, a double tap zooms in (on an artist: flies to them).
    const fingers = new Map<number, [number, number]>()
    let pinch: { d: number; x: number; y: number } | null = null
    let lastTap: { t: number; x: number; y: number } | null = null
    let touched = 0 // (when a finger was last lifted: the browser's own double click after it is left alone)
    const between = () => {
      const [a, b] = [...fingers.values()]
      return { d: Math.max(1, Math.hypot(a[0] - b[0], a[1] - b[1])), x: (a[0] + b[0]) / 2, y: (a[1] + b[1]) / 2 }
    }
    on('pointerdown', (e) => {
      c.setPointerCapture?.(e.pointerId)
      const [x, y] = local(e)
      if (e.pointerType === 'touch') {
        fingers.set(e.pointerId, [x, y])
        if (fingers.size > 1) {
          if (fingers.size === 2) pinch = between()
          this.dragging = null
          delete c.dataset.dragging
          this.held()
          return
        }
      }
      this.dragging = { x, y, x0: x, y0: y, pan: e.button === 2 || this.moveOn(e) || this.view === '2d', moved: false }
      this.anim = null
      this.pauseTurn = performance.now() + PAUSE_MS
    })
    on('pointermove', (e) => {
      const [x, y] = local(e)
      if (fingers.has(e.pointerId)) fingers.set(e.pointerId, [x, y])
      if (pinch && fingers.size >= 2) {
        const now = between()
        if (performance.now() >= this.turningRound) this.zoomAt(now.x, now.y, pinch.d / now.d)
        this.pan(now.x - pinch.x, now.y - pinch.y)
        pinch = now
        this.held()
        return
      }
      const d = this.dragging
      if (d) {
        const dx = x - d.x
        const dy = y - d.y
        d.x = x
        d.y = y
        if (Math.hypot(x - d.x0, y - d.y0) > 4 && !d.moved) {
          d.moved = true
          c.dataset.dragging = ''
          this.onHover(-1, 0, 0)
        }
        if (!d.moved) return
        if (this.view === '2d' || d.pan || this.moveOn(e)) this.pan(dx, dy)
        else this.turn3(dx * 0.006, dy * 0.006)
        this.pauseTurn = performance.now() + PAUSE_MS
        this.dirty = true
        return
      }
      const i = this.hit(x, y)
      if (i !== this.hov) {
        this.hov = i
        this.dirty = true
      }
      if (i >= 0) c.dataset.over = ''
      else delete c.dataset.over
      this.onHover(i, e.clientX, e.clientY)
    })
    on('pointerleave', () => {
      if (!this.dragging && this.hov >= 0) {
        this.hov = -1
        this.dirty = true
      }
      this.onHover(-1, 0, 0)
    })
    const lift = (e: PointerEvent) => {
      if (!fingers.delete(e.pointerId)) return false
      touched = performance.now()
      if (!pinch) return false
      // The pinch is over: a finger left on goes on turning (or moving), from where it is.
      if (fingers.size < 2) pinch = null
      const [rest] = [...fingers.values()]
      if (rest) this.dragging = { x: rest[0], y: rest[1], x0: rest[0], y0: rest[1], pan: this.view === '2d', moved: true }
      return true
    }
    on('pointercancel', (e) => {
      lift(e)
      if (!fingers.size) {
        this.dragging = null
        delete c.dataset.dragging
      }
    })
    on('pointerup', (e) => {
      if (lift(e)) return
      const d = this.dragging
      this.dragging = null
      delete c.dataset.dragging
      if (!d || d.moved || e.button !== 0) return
      const [x, y] = local(e)
      const touch = e.pointerType === 'touch'
      const i = this.hit(x, y, touch ? 16 : 5)
      if (touch) {
        const now = performance.now()
        const again = lastTap && now - lastTap.t < 320 && Math.hypot(x - lastTap.x, y - lastTap.y) < 30
        lastTap = again ? null : { t: now, x, y }
        if (again) {
          if (i >= 0) {
            this.select(i)
            this.flyTo(i)
          } else {
            this.zoomAt(x, y, 0.5)
            this.held()
          }
          return
        }
      }
      if (e.shiftKey && i >= 0) this.between(i, pickOn(e))
      else if (pickOn(e) && i >= 0) this.toggle(i)
      else if (!this.moveOn(e) || i >= 0) this.select(i)
    })
    on('dblclick', (e) => {
      if (e.shiftKey || pickOn(e) || performance.now() - touched < 600) return
      const [x, y] = local(e)
      const i = this.hit(x, y)
      if (i >= 0) {
        this.select(i)
        this.flyTo(i)
      }
    })
    on(
      'wheel',
      (e) => {
        e.preventDefault()
        if (performance.now() < this.turningRound) return
        this.anim = null
        this.pauseTurn = performance.now() + PAUSE_MS
        const [x, y] = local(e)
        this.zoomAt(x, y, Math.exp(clamp(e.deltaY, -300, 300) * 0.0013))
      },
      { passive: false },
    )
    on('keydown', (e) => {
      const arrows: Record<string, [number, number]> = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }
      const arrow = arrows[e.key]
      if (arrow) {
        const [kx, ky] = arrow
        if (this.view === '2d') {
          this.cam2.x += (kx * 40) / this.cam2.s
          this.cam2.y -= (ky * 40) / this.cam2.s
        } else if (this.moveOn(e)) this.move3(-kx * 40, -ky * 40)
        else this.turn3(-kx * 0.12, -ky * 0.12)
      } else if (e.key === '+' || e.key === '=' || e.key === '-') {
        this.zoomStep(e.key !== '-')
      } else if (e.key === 'Escape' && (this.picked.length || this.sel >= 0)) this.select(-1)
      else return
      e.preventDefault()
      e.stopPropagation()
      this.held()
    })
  }

  private resize() {
    const r = this.canvas.getBoundingClientRect()
    this.dpr = Math.min(window.devicePixelRatio || 1, 2)
    const [w, h] = [Math.round(r.width), Math.round(r.height)]
    if (w === this.W && h === this.H) return
    const first = this.W === 0
    this.W = w
    this.H = h
    this.canvas.width = Math.max(1, Math.round(w * this.dpr))
    this.canvas.height = Math.max(1, Math.round(h * this.dpr))
    if (first || this.view === '2d') this.resetView(false)
    this.dirty = true
  }

  // ---------- drawing ----------

  private frame = (now: number) => {
    const dt = Math.min(64, now - this.last)
    this.last = now
    if (this.anim) {
      this.stepAnim(now)
      this.dirty = true
    }
    if (this.view === '3d' && this.turning && !this.anim && now > this.pauseTurn && !this.dragging) {
      this.cam3.yaw += 0.00011 * dt
      this.dirty = true
    }
    if (this.labelBusy) this.dirty = true
    if (this.dirty && this.W > 0) {
      this.draw()
      this.dirty = false
    }
    this.raf = requestAnimationFrame(this.frame)
  }

  private sprite(kind: 'dot' | 'haze', c: Rgb) {
    const key = kind + c.join(',')
    let s = this.sprites.get(key)
    if (s) return s
    s = document.createElement('canvas')
    s.width = s.height = 64
    const g = s.getContext('2d')!
    const gr = g.createRadialGradient(32, 32, 0, 32, 32, 32)
    if (kind === 'dot') {
      const w = c.map((v) => Math.round(v + (255 - v) * 0.35)) as Rgb
      gr.addColorStop(0, css(w))
      gr.addColorStop(0.16, css(c))
      gr.addColorStop(0.3, css(c, 0.42))
      gr.addColorStop(0.55, css(c, 0.06))
      gr.addColorStop(1, css(c, 0))
    } else {
      gr.addColorStop(0, css(c, 1))
      gr.addColorStop(0.35, css(c, 0.45))
      gr.addColorStop(1, css(c, 0))
    }
    g.fillStyle = gr
    g.fillRect(0, 0, 64, 64)
    this.sprites.set(key, s)
    return s
  }

  private colourOf(a: MapArtist): Rgb {
    const g = this.genres[a.gi]
    if (this.colour === 'genre') return styleColour(g, a.si, this.black)
    const t = Math.round((this.view === '3d' ? a.t3 : a.t2) * 20) / 20
    return densColour(g, a.si, t, this.black)
  }

  private project() {
    const n = this.artists.length
    if (this.sx.length !== n) {
      this.sx = new Float32Array(n)
      this.sy = new Float32Array(n)
      this.sr = new Float32Array(n)
      this.sd = new Float32Array(n)
      this.fade = new Float32Array(n)
      this.vis = new Uint8Array(n)
    }
    const { W, H, cam3, cam2 } = this
    this.f3 = Math.min(W, H) * 1.05
    const f3 = this.f3
    for (let i = 0; i < n; i++) {
      const a = this.artists[i]
      if (this.hidden.has(a.gi)) {
        this.vis[i] = 0
        continue
      }
      const rw = 0.0065 + 0.0014 * Math.sqrt(a.tracks)
      if (this.view === '3d') {
        const c = this.rot([a.p3[0] - cam3.t[0], a.p3[1] - cam3.t[1], a.p3[2] - cam3.t[2]])
        const depth = cam3.dist - c[2]
        if (depth < 0.05) {
          this.vis[i] = 0
          continue
        }
        this.sx[i] = W / 2 + (c[0] * f3) / depth
        this.sy[i] = H / 2 - (c[1] * f3) / depth
        this.sd[i] = depth
        this.sr[i] = clamp((rw * f3) / depth, 0.7, 18)
        this.fade[i] = clamp(1.6 - depth / (Math.max(cam3.dist, 1) * 1.25), 0.16, 1) * clamp((depth - 0.05) / 0.25, 0, 1)
      } else {
        this.sx[i] = W / 2 + (a.p2[0] - cam2.x) * cam2.s
        this.sy[i] = H / 2 - (a.p2[1] - cam2.y) * cam2.s
        this.sd[i] = -a.tracks
        this.sr[i] = clamp(rw * cam2.s * 1.3, 1.3, 13)
        this.fade[i] = 1
      }
      this.vis[i] = this.sx[i] > -200 && this.sx[i] < W + 200 && this.sy[i] > -200 && this.sy[i] < H + 200 ? 1 : 0
    }
  }

  /** The density field: every artist spreads a soft patch of its style's colour over a
   * coarse grid; how much has piled up in a cell sets how deep the colour is there. */
  private drawField(order: number[], dim: (i: number) => number) {
    const { W, H, ctx, sx, sy, sd, fade } = this
    const fw = Math.ceil(W / CELL)
    const fh = Math.ceil(H / CELL)
    const fctx = this.field.getContext('2d')!
    if (!this.acc || this.field.width !== fw || this.field.height !== fh) {
      this.field.width = fw
      this.field.height = fh
      this.acc = new Float32Array(fw * fh * 3)
      this.img = fctx.createImageData(fw, fh)
    }
    const acc = this.acc
    acc.fill(0)
    for (const i of order) {
      const a = this.artists[i]
      const R = this.view === '3d' ? (FIELD_R * this.f3) / sd[i] : FIELD_R * this.cam2.s
      const s = Math.max(0.6, Math.min(R / CELL / 2, 40))
      const inv = 1 / (s * s)
      const w0 = fade[i] * (dim(i) < 1 ? 0.25 : 1)
      const cx = sx[i] / CELL
      const cy = sy[i] / CELL
      const rr = 2 * s
      const x0 = Math.max(0, Math.floor(cx - rr))
      const x1 = Math.min(fw - 1, Math.ceil(cx + rr))
      const y0 = Math.max(0, Math.floor(cy - rr))
      const y1 = Math.min(fh - 1, Math.ceil(cy + rr))
      for (let y = y0; y <= y1; y++) {
        const dy = y + 0.5 - cy
        const dy2 = dy * dy
        for (let x = x0; x <= x1; x++) {
          const dx = x + 0.5 - cx
          const q = (dx * dx + dy2) * inv
          if (q >= 4) continue
          const v = w0 * GK[(q * 64) | 0]
          const o = (y * fw + x) * 3
          acc[o] += v
          acc[o + 1] += v * a.ha
          acc[o + 2] += v * a.hb
        }
      }
    }
    const ref = Math.log1p(this.view === '3d' ? this.refs.p3 * 1.3 : this.refs.p2)
    const data = this.img!.data
    for (let k = 0, n = fw * fh; k < n; k++) {
      const w = acc[k * 3]
      const o = k * 4
      if (w < 0.002) {
        data[o + 3] = 0
        continue
      }
      const t = Math.min(1, Math.log1p(w) / ref)
      const C = densC(t)
      const c = oklab(densL(t, this.black), (acc[k * 3 + 1] / w) * C, (acc[k * 3 + 2] / w) * C)
      data[o] = c[0]
      data[o + 1] = c[1]
      data[o + 2] = c[2]
      data[o + 3] = 255 * (1 - Math.exp(-w * 1.6)) * (this.black ? 0.52 : 0.66)
    }
    fctx.putImageData(this.img!, 0, 0)
    ctx.imageSmoothingEnabled = true
    ctx.imageSmoothingQuality = 'high'
    ctx.drawImage(this.field, 0, 0, fw * CELL, fh * CELL)
  }

  private ring(i: number, ink: Rgb, a: number, r: number) {
    const { ctx } = this
    ctx.strokeStyle = css(ink, a)
    ctx.lineWidth = 1.5
    ctx.beginPath()
    ctx.arc(this.sx[i], this.sy[i], r, 0, TAU)
    ctx.stroke()
  }

  private draw() {
    const { ctx, W, H, sx, sy, sr, sd, fade, vis, black, cam2 } = this
    const A = this.artists
    const n = A.length
    const key = `${this.colour}${this.view}${black}${n}`
    if (key !== this.colourKey) {
      this.colours = A.map((a) => this.colourOf(a))
      this.colourKey = key
    }
    const colours = this.colours
    ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0)
    ctx.globalCompositeOperation = 'source-over'
    ctx.globalAlpha = 1
    ctx.fillStyle = black ? '#000' : '#fff'
    ctx.fillRect(0, 0, W, H)
    if (black) {
      ctx.fillStyle = '#fff'
      for (const s of this.stars) {
        let x: number
        let y: number
        if (this.view === '3d') {
          const c = this.rot(s.p)
          const d = 30 - c[2]
          x = W / 2 + ((c[0] * this.f3) / d) * 1.6
          y = H / 2 - ((c[1] * this.f3) / d) * 1.6
        } else {
          x = W / 2 + (s.p[0] - cam2.x * 0.4) * 60
          y = H / 2 + (s.p[1] + cam2.y * 0.4) * 45
        }
        if (x < 0 || y < 0 || x > W || y > H) continue
        ctx.globalAlpha = s.a * 0.55
        ctx.fillRect(x, y, 1.1, 1.1)
      }
      ctx.globalAlpha = 1
    }
    this.project()
    const lit = new Set(this.sel >= 0 ? A[this.sel].near.slice(0, NEAR) : [])
    const many = this.picked.length > 1
    const all = many ? this.everyone() : this.picked
    const chosen = new Set(all)
    const picks = new Set(this.picked)
    const extras = all.filter((j) => !picks.has(j))
    const order: number[] = []
    for (let i = 0; i < n; i++) if (vis[i]) order.push(i)
    order.sort((a, b) => sd[b] - sd[a])
    const dim = (i: number) => {
      if (this.focusGenre !== null && A[i].gi !== this.focusGenre) return 0.1
      if (this.sel >= 0 && i !== this.sel && !lit.has(i)) return 0.3
      if (many && !chosen.has(i)) return 0.3
      return 1
    }
    const ink: Rgb = black ? [235, 240, 246] : [22, 27, 36]
    const paper = black ? '#000' : '#fff'

    if (this.colour === 'genre') {
      // The glow: every artist leaves a faint cloud of its colour; in crowded parts each glows
      // less, so a cluster keeps its colour instead of burning white.
      const hazeK = clamp(750 / Math.max(1, order.length), 0.3, 1)
      const calm = (i: number) => 1 - 0.75 * (this.view === '3d' ? A[i].t3 : A[i].t2) ** 1.5
      ctx.globalCompositeOperation = black ? 'lighter' : 'multiply'
      for (const i of order) {
        const R = this.view === '3d' ? clamp((0.14 * this.f3) / sd[i], 4, 170) : clamp(0.13 * cam2.s, 6, 170)
        ctx.globalAlpha = (black ? 0.11 * calm(i) : 0.09) * hazeK * fade[i] * dim(i) * Math.min(1, 70 / R)
        ctx.drawImage(this.sprite('haze', colours[i]), sx[i] - R, sy[i] - R, R * 2, R * 2)
      }
      if (black) {
        ctx.globalCompositeOperation = 'lighter'
        for (const i of order) {
          if (lit.has(i) || chosen.has(i)) continue
          const R = sr[i] * 3
          ctx.globalAlpha = 0.8 * calm(i) * fade[i] * dim(i)
          ctx.drawImage(this.sprite('dot', colours[i]), sx[i] - R, sy[i] - R, R * 2, R * 2)
        }
      }
    } else {
      this.drawField(order, dim)
    }
    // Solid dots: on white, and for density on either background.
    if (!black || this.colour === 'density') {
      ctx.globalCompositeOperation = 'source-over'
      ctx.lineWidth = 1
      ctx.strokeStyle = paper
      for (const i of order) {
        if (lit.has(i) || chosen.has(i)) continue
        ctx.globalAlpha = (0.35 + 0.65 * fade[i]) * dim(i)
        ctx.fillStyle = css(colours[i])
        ctx.beginPath()
        ctx.arc(sx[i], sy[i], sr[i], 0, TAU)
        ctx.fill()
        if (sr[i] > 2) ctx.stroke()
      }
    }
    ctx.globalCompositeOperation = 'source-over'
    ctx.globalAlpha = 1

    // The chosen artist: lines to who they sound most like, who light up in white (black on white).
    if (this.sel >= 0) {
      const s = this.sel
      if (vis[s]) {
        ctx.strokeStyle = css(ink, 0.55)
        ctx.lineWidth = 1.3
        for (const j of lit)
          if (vis[j]) {
            ctx.beginPath()
            ctx.moveTo(sx[s], sy[s])
            ctx.lineTo(sx[j], sy[j])
            ctx.stroke()
          }
      }
      for (const j of lit)
        if (vis[j]) {
          const r = Math.max(sr[j], 3.2)
          ctx.globalAlpha = clamp(fade[j] + 0.3, 0, 1)
          ctx.fillStyle = css(ink)
          ctx.strokeStyle = paper
          ctx.lineWidth = 2
          ctx.beginPath()
          ctx.arc(sx[j], sy[j], r, 0, TAU)
          ctx.fill()
          ctx.stroke()
          ctx.strokeStyle = css(ink, 0.9)
          ctx.lineWidth = 1.2
          ctx.beginPath()
          ctx.arc(sx[j], sy[j], r + 2.5, 0, TAU)
          ctx.stroke()
        }
      ctx.globalAlpha = 1
      if (vis[s]) {
        const r = Math.max(sr[s], 4.5)
        ctx.fillStyle = css(colours[s])
        ctx.strokeStyle = paper
        ctx.lineWidth = 2
        ctx.beginPath()
        ctx.arc(sx[s], sy[s], r, 0, TAU)
        ctx.fill()
        ctx.stroke()
        this.ring(s, ink, 1, r + 3)
        this.ring(s, ink, 0.5, r + 7)
      }
    }
    // Several chosen: all of them light up; a Shift-click's way is drawn.
    if (many) {
      ctx.setLineDash([5, 5])
      ctx.strokeStyle = css(ink, 0.6)
      ctx.lineWidth = 1.5
      for (const P of this.paths) {
        const way = P.way.filter((j) => vis[j] && picks.has(j))
        ctx.beginPath()
        way.forEach((j, k) => (k ? ctx.lineTo(sx[j], sy[j]) : ctx.moveTo(sx[j], sy[j])))
        ctx.stroke()
      }
      ctx.setLineDash([])
      const ends = new Set(this.paths.flatMap((P) => [P.a, P.b]))
      const extra = new Set(extras)
      // The ones that sound like them: a faint line from who brought them, a white dot.
      ctx.strokeStyle = css(ink, 0.28)
      ctx.lineWidth = 1
      for (const j of this.picked)
        if (vis[j])
          for (const k of A[j].near.slice(0, SIMILAR))
            if (vis[k] && extra.has(k)) {
              ctx.beginPath()
              ctx.moveTo(sx[j], sy[j])
              ctx.lineTo(sx[k], sy[k])
              ctx.stroke()
            }
      for (const k of extras)
        if (vis[k]) {
          const r = Math.max(sr[k], 2.6)
          ctx.globalAlpha = clamp(fade[k] + 0.25, 0, 1) * 0.85
          ctx.fillStyle = css(ink)
          ctx.strokeStyle = paper
          ctx.lineWidth = 1.5
          ctx.beginPath()
          ctx.arc(sx[k], sy[k], r, 0, TAU)
          ctx.fill()
          ctx.stroke()
        }
      ctx.globalAlpha = 1
      for (const j of this.picked)
        if (vis[j]) {
          const r = Math.max(sr[j], 3.5)
          ctx.globalAlpha = clamp(fade[j] + 0.35, 0, 1)
          ctx.fillStyle = css(ink)
          ctx.strokeStyle = paper
          ctx.lineWidth = 2
          ctx.beginPath()
          ctx.arc(sx[j], sy[j], r, 0, TAU)
          ctx.fill()
          ctx.stroke()
          ctx.strokeStyle = css(ink, 0.9)
          ctx.lineWidth = 1.2
          ctx.beginPath()
          ctx.arc(sx[j], sy[j], r + 2.5, 0, TAU)
          ctx.stroke()
          if (ends.has(j)) this.ring(j, ink, 0.6, r + 6.5)
        }
      ctx.globalAlpha = 1
    }
    if (this.hov >= 0 && vis[this.hov] && this.hov !== this.sel) this.ring(this.hov, ink, 0.8, Math.max(sr[this.hov], 3) + 3.5)
    this.drawNames(order, dim, lit, many, extras, ink, paper)
  }

  /** Names: the chosen artist and who they sound like first, then genres or styles, then as
   * many artists as fit. The other artists' names stay put: one that showed keeps its place
   * while its artist is still among the likely ones, new ones fade in and old ones fade out,
   * and fewer show while the map turns by itself, so they don't blink. */
  private drawNames(
    order: number[],
    dim: (i: number) => number,
    lit: Set<number>,
    many: boolean,
    extras: number[],
    ink: Rgb,
    paper: string,
  ) {
    const { ctx, W, H, sx, sy, sr, fade, vis } = this
    const A = this.artists
    const boxes: number[][] = []
    const fits = (x: number, y: number, w: number, h: number) => {
      for (const b of boxes) if (x < b[0] + b[2] && x + w > b[0] && y < b[1] + b[3] && y + h > b[1]) return false
      return true
    }
    const cr = this.canvas.getBoundingClientRect()
    for (const r of this.obstacles()) boxes.push([r.left - cr.left - 6, r.top - cr.top - 6, r.width + 12, r.height + 12])
    const font = getComputedStyle(this.canvas).fontFamily
    ctx.textBaseline = 'middle'
    ctx.lineJoin = 'round'
    const ends = this.paths.flatMap((P) => [P.a, P.b])
    const forced = (
      this.names
        ? [this.sel, this.hov, ...ends, ...lit, ...(many ? this.picked : []), ...(many ? extras : [])]
        : [this.sel, this.hov, ...ends]
    ).filter((i, k, all) => i >= 0 && vis[i] && all.indexOf(i) === k)
    const placeName = (i: number, force: boolean, mul = 1, keep = true) => {
      if (this.nameless) return false
      const t = A[i].name
      const w = ctx.measureText(t).width
      const r = Math.max(sr[i], 3) + 5
      const spots: [number, number][] = [
        [sx[i] + r, sy[i]],
        [sx[i] - r - w, sy[i]],
        [sx[i] - w / 2, sy[i] - r - 6],
        [sx[i] - w / 2, sy[i] + r + 6],
      ]
      let spot = spots.find(([x, y]) => fits(x - 6, y - 10, w + 12, 20))
      if (!spot && force) spot = spots[0]
      if (!spot) return false
      const [x, y] = spot
      if (keep) boxes.push([x - 6, y - 10, w + 12, 20])
      const al = (force ? 1 : clamp(fade[i] * 1.1, 0.35, 1)) * mul
      ctx.strokeStyle = paper
      ctx.globalAlpha = al * 0.85
      ctx.lineWidth = 3
      ctx.strokeText(t, x, y)
      ctx.globalAlpha = 1
      ctx.fillStyle = css(ink, al * (force ? 1 : 0.9))
      ctx.fillText(t, x, y)
      return true
    }
    ctx.font = `500 12px ${font}`
    for (const i of forced) placeName(i, i === this.sel || i === this.hov || ends.includes(i))
    // Genres when zoomed out, styles when in.
    const zoomedOut = this.view === '3d' ? this.cam3.dist > this.home3 * 0.67 : this.cam2.s < this.fit2 * 2.2
    const groups = new Map<string, { x: number; y: number; n: number; a: number; gi: number; style: string | null }>()
    for (const i of order) {
      const a = A[i]
      if (!zoomedOut && !a.style) continue
      const k = zoomedOut ? `${a.gi}` : `${a.gi}-${a.style}`
      if (!zoomedOut && (sx[i] < 0 || sx[i] > W || sy[i] < 0 || sy[i] > H)) continue
      const g = groups.get(k) ?? { x: 0, y: 0, n: 0, a: 0, gi: a.gi, style: a.style }
      g.x += sx[i]
      g.y += sy[i]
      g.n++
      g.a += fade[i]
      groups.set(k, g)
    }
    const said = new Set<string>()
    for (const g of [...groups.values()].sort((a, b) => b.n - a.n)) {
      if (g.n < (zoomedOut ? 4 : 8)) continue
      const text = zoomedOut ? this.genres[g.gi].name : (g.style ?? '')
      ctx.font = zoomedOut ? `650 16px ${font}` : `italic 500 12.5px ${font}`
      const w = ctx.measureText(text).width
      const x = g.x / g.n - w / 2
      const y = g.y / g.n
      // (A style can be in two genres: said once, where most of it is.)
      if (said.has(text) || !fits(x - 4, y - 11, w + 8, 22)) continue
      said.add(text)
      boxes.push([x - 4, y - 11, w + 8, 22])
      const al =
        (zoomedOut ? 0.7 : 0.62) *
        (this.focusGenre === null || this.focusGenre === g.gi ? 1 : 0.25) *
        (this.sel >= 0 || many ? 0.5 : 1) *
        clamp(g.a / g.n + 0.3, 0, 1)
      ctx.strokeStyle = css(this.black ? [0, 0, 0] : [255, 255, 255], al * 0.8)
      ctx.lineWidth = 4
      ctx.strokeText(text, x, y)
      ctx.fillStyle = css(ink, al)
      ctx.fillText(text, x, y)
    }
    ctx.font = `500 12px ${font}`
    const now = performance.now()
    const ldt = Math.min(64, now - this.lastLabels)
    this.lastLabels = now
    const turningNow = this.view === '3d' && this.turning && !this.anim && !this.dragging && now > this.pauseTurn
    const wanted = !this.names || this.nameless ? 0 : turningNow ? 22 : this.view === '3d' ? 40 : 60
    const forcedSet = new Set(forced)
    const cand = order.filter(
      (i) => sx[i] > 0 && sx[i] < W && sy[i] > 0 && sy[i] < H && dim(i) === 1 && !forcedSet.has(i) && (this.view === '2d' || sr[i] > 1.6),
    )
    cand.sort((a, b) => (this.view === '3d' ? sr[b] * fade[b] - sr[a] * fade[a] : A[b].tracks - A[a].tracks))
    const likely = new Set(cand.slice(0, Math.round(wanted * (turningNow ? 5 : 2.5))))
    const sticky = cand.filter((i) => (this.labelA.get(i) ?? 0) > 0.05 && likely.has(i))
    const stickySet = new Set(sticky)
    const ranked = [...sticky, ...cand.filter((i) => !stickySet.has(i))]
    const fadeIn = ldt / (turningNow ? 700 : 180)
    const fadeOut = ldt / (turningNow ? 500 : 140)
    const shown = new Map<number, number>()
    let placed = 0
    for (const i of ranked) {
      if (placed >= wanted) break
      const a = Math.min(1, (this.labelA.get(i) ?? 0) + fadeIn)
      if (placeName(i, false, a)) {
        placed++
        shown.set(i, a)
      }
    }
    this.labelBusy = false
    for (const [i, a0] of this.labelA) {
      if (shown.has(i)) continue
      const a = a0 - fadeOut
      if (a <= 0 || !vis[i]) continue
      placeName(i, false, a, false)
      shown.set(i, a)
    }
    for (const a of shown.values()) if (a < 1) this.labelBusy = true
    this.labelA = shown
    ctx.globalAlpha = 1
  }
}
