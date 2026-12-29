import { genreHue, genreName, type GenreKey } from './genres'

/** The soniverse in 2D, filling in with what's in someone's library (My library's page and its
 * wizard): dark until an artist is in it, then lit in their genre's colour, from what was
 * chosen outwards. */

export type SkyArtist = {
  key: number
  name: string
  genre: GenreKey | undefined
  style: string | null
  x: number
  y: number
  /** One of the best known: a slightly bigger dot, easier to point at. */
  known: boolean
}

/** What the map shows: who's in the library and how many degrees away, and who was picked and
 * left out by hand. */
export type SkyShown = {
  inside: Map<number, number>
  chosen: number[]
  leftOut: number[]
  /** Those out for sounding a lot like one who was left out. */
  alike: number[]
}

const NOTHING: SkyShown = { inside: new Map(), chosen: [], leftOut: [], alike: [] }
const TURN = Math.PI * 2
/** How near the pointer has to be to an artist, in pixels. */
const REACH = 14
const MOST_ZOOM = 10

type Label = { name: string; genre: GenreKey; x: number; y: number; of: number[] }

const middle = (list: number[]) => [...list].sort((a, b) => a - b)[list.length >> 1] ?? 0

export class Sky {
  hovered: SkyArtist | null = null
  private canvas: HTMLCanvasElement
  private ctx: CanvasRenderingContext2D | null
  private artists: SkyArtist[] = []
  private index = new Map<number, number>()
  private labels: Label[] = []
  // How lit each artist is, what it's on its way to, and when it sets off.
  private lit: number[] = []
  private to: number[] = []
  private at: number[] = []
  private shown = NOTHING
  private glows = new Map<string, HTMLCanvasElement>()
  private frame = 0
  private w = 0
  private h = 0
  private box = { x: 0, y: 0, w: 2, h: 2 }
  private kx = 1
  private ky = 1
  private zoom = 1
  private dx = 0
  private dy = 0
  private calm: boolean
  private names: boolean

  constructor(canvas: HTMLCanvasElement, { calm, names }: { calm: boolean; names: boolean }) {
    this.canvas = canvas
    this.ctx = canvas.getContext('2d')
    this.calm = calm
    this.names = names
  }

  /** The artists on the map (again only when they change). */
  place(artists: SkyArtist[]) {
    this.artists = artists
    this.index = new Map(artists.map((a, i) => [a.key, i]))
    this.lit = artists.map(() => 0)
    this.to = artists.map(() => 0)
    this.at = artists.map(() => 0)
    // Framed by where nearly all of them are: a few far out don't shrink the rest.
    const xs = artists.map((a) => a.x).sort((a, b) => a - b)
    const ys = artists.map((a) => a.y).sort((a, b) => a - b)
    const cut = Math.floor(artists.length * 0.01)
    if (artists.length) {
      const [x0, x1] = [xs[cut], xs[xs.length - 1 - cut]]
      const [y0, y1] = [ys[cut], ys[ys.length - 1 - cut]]
      this.box = { x: (x0 + x1) / 2, y: (y0 + y1) / 2, w: Math.max(0.2, x1 - x0) * 1.12, h: Math.max(0.2, y1 - y0) * 1.16 }
    }
    const by = new Map<GenreKey, number[]>()
    artists.forEach((a, i) => {
      if (a.genre && a.genre !== 'other') by.set(a.genre, [...(by.get(a.genre) ?? []), i])
    })
    this.labels = [...by]
      .filter(([, of]) => of.length >= Math.max(3, artists.length * 0.006))
      .sort((a, b) => b[1].length - a[1].length)
      .map(([genre, of]) => ({
        genre,
        name: genreName(genre),
        of,
        x: middle(of.map((i) => artists[i].x)),
        y: middle(of.map((i) => artists[i].y)),
      }))
    this.fit()
  }

  size(w: number, h: number) {
    if (!w || !h) return
    const d = window.devicePixelRatio || 1
    this.w = w
    this.h = h
    this.canvas.width = Math.round(w * d)
    this.canvas.height = Math.round(h * d)
    this.fit()
  }

  private fit() {
    // (Stretched a little to fill the frame, but never so far that it looks another map.)
    const kx = this.w / this.box.w
    const ky = this.h / this.box.h
    const k = Math.min(kx, ky)
    this.kx = Math.min(kx, k * 1.5)
    this.ky = Math.min(ky, k * 1.5)
    this.draw()
  }

  /** Where an artist is in the frame. */
  private spot(x: number, y: number): [number, number] {
    return [
      this.w / 2 + ((x - this.box.x) * this.kx + this.dx) * this.zoom,
      this.h / 2 - ((y - this.box.y) * this.ky - this.dy) * this.zoom,
    ]
  }

  /** Moves about in it (pixels), and closer in or further out around a point. */
  move(px: number, py: number) {
    if (this.zoom === 1) return
    const edgeX = (this.w / 2) * (1 - 1 / this.zoom) + 20
    const edgeY = (this.h / 2) * (1 - 1 / this.zoom) + 20
    this.dx = Math.max(-edgeX, Math.min(edgeX, this.dx + px / this.zoom))
    this.dy = Math.max(-edgeY, Math.min(edgeY, this.dy + py / this.zoom))
    this.draw()
  }

  closer(by: number, px: number, py: number) {
    const was = this.zoom
    this.zoom = Math.max(1, Math.min(MOST_ZOOM, was * by))
    if (this.zoom === 1) {
      this.dx = this.dy = 0
    } else {
      const [ox, oy] = [px - this.w / 2, py - this.h / 2]
      this.dx += ox / this.zoom - ox / was
      this.dy += oy / this.zoom - oy / was
    }
    this.draw()
  }

  /** The artist nearest a point in the frame, if one's near enough. */
  near(px: number, py: number): SkyArtist | null {
    let best: SkyArtist | null = null
    let least = REACH
    for (const a of this.artists) {
      const [x, y] = this.spot(a.x, a.y)
      const far = Math.hypot(x - px, y - py) - (a.known ? 3 : 0)
      if (far < least) {
        least = far
        best = a
      }
    }
    return best
  }

  hover(a: SkyArtist | null) {
    if (a === this.hovered) return
    this.hovered = a
    this.draw()
  }

  /** Shows a library. It fills in from what was chosen outwards; `now`: at once. */
  show(shown: SkyShown, now = false) {
    this.shown = shown
    const from = shown.chosen.map((k) => this.index.get(k)).filter((i): i is number => i !== undefined)
    const t = performance.now()
    const centre = new Map(this.labels.map((l) => [l.genre, l]))
    const still = now || this.calm
    this.artists.forEach((a, i) => {
      const degree = shown.inside.get(a.key)
      const to = degree === undefined ? 0 : 1 - 0.09 * degree
      if (to !== this.to[i]) {
        this.to[i] = to
        const home = a.genre && centre.get(a.genre)
        const far = from.length
          ? Math.min(...from.map((j) => Math.hypot(a.x - this.artists[j].x, a.y - this.artists[j].y)))
          : home
            ? Math.hypot(a.x - home.x, a.y - home.y)
            : 0.5
        this.at[i] = t + Math.min(far, 1.2) * 700
      }
      if (still) this.lit[i] = to
    })
    this.draw()
  }

  end() {
    cancelAnimationFrame(this.frame)
  }

  /** Draws on the next frame (however often it's asked). */
  draw() {
    if (this.frame) return
    this.frame = requestAnimationFrame(() => {
      this.frame = 0
      this.paint()
    })
  }

  private glow(genre: GenreKey | undefined): HTMLCanvasElement {
    const hue = genreHue(genre)
    const id = String(hue)
    let made = this.glows.get(id)
    if (!made) {
      made = document.createElement('canvas')
      made.width = made.height = 64
      const x = made.getContext('2d')
      if (x) {
        const strong = hue === null ? '210 8%' : `${hue} 80%`
        const r = x.createRadialGradient(32, 32, 0, 32, 32, 32)
        r.addColorStop(0, `hsl(${strong} 60% / 0.5)`)
        r.addColorStop(0.4, `hsl(${strong} 50% / 0.16)`)
        r.addColorStop(1, 'transparent')
        x.fillStyle = r
        x.fillRect(0, 0, 64, 64)
      }
      this.glows.set(id, made)
    }
    return made
  }

  private paint() {
    const { ctx: x, w, h, artists } = this
    if (!x || !w || !h) return
    const t = performance.now()
    let busy = false
    for (let i = 0; i < artists.length; i++) {
      if (this.lit[i] === this.to[i]) continue
      busy = true
      if (t <= this.at[i]) continue
      this.lit[i] += (this.to[i] - this.lit[i]) * 0.13
      if (Math.abs(this.to[i] - this.lit[i]) < 0.01) this.lit[i] = this.to[i]
    }
    const d = window.devicePixelRatio || 1
    x.setTransform(d, 0, 0, d, 0, 0)
    x.globalCompositeOperation = 'source-over'
    x.globalAlpha = 1
    x.fillStyle = '#000'
    x.fillRect(0, 0, w, h)
    const spots = artists.map((a) => this.spot(a.x, a.y))
    // The glow, the fewer artists the wider, so a small library fills its map too.
    const spread = Math.min(this.kx, this.ky) * 0.2 * Math.max(1, Math.min(2.2, 26 / Math.sqrt(artists.length + 1))) * this.zoom ** 0.6
    x.globalCompositeOperation = 'lighter'
    artists.forEach((a, i) => {
      const v = this.lit[i]
      if (v <= 0.02) return
      x.globalAlpha = v * 0.4
      x.drawImage(this.glow(a.genre), spots[i][0] - spread / 2, spots[i][1] - spread / 2, spread, spread)
    })
    x.globalCompositeOperation = 'source-over'
    const grown = this.zoom ** 0.35
    artists.forEach((a, i) => {
      const v = this.lit[i]
      const hue = genreHue(a.genre)
      x.globalAlpha = 0.55 + v * 0.45
      x.fillStyle = v > 0.03 ? `hsl(${hue ?? 210} ${v * (hue === null ? 8 : 80)}% ${28 + v * 40}%)` : '#3a4650'
      x.beginPath()
      x.arc(spots[i][0], spots[i][1], ((a.known ? 1.9 : 1.2) + v * 0.7) * grown, 0, TURN)
      x.fill()
    })
    this.words(x, spots)
    if (busy) this.draw()
  }

  /** The genres' names, who was picked and left out, and the one pointed at. */
  private words(x: CanvasRenderingContext2D, spots: [number, number][]) {
    const { w } = this
    const small = w < 420
    const used: { x: number; y: number; w: number }[] = []
    const free = (cx: number, y: number, width: number) =>
      !used.some((u) => Math.abs(u.x - cx) < (u.w + width) / 2 + 5 && Math.abs(u.y - y) < 14)
    const write = (text: string, cx: number, y: number, colour: string) => {
      const width = x.measureText(text).width
      const at = Math.max(width / 2 + 4, Math.min(w - width / 2 - 4, cx))
      used.push({ x: at, y, w: width })
      x.lineWidth = 3.5
      x.strokeStyle = 'rgb(0 0 0 / 0.75)'
      x.strokeText(text, at, y)
      x.fillStyle = colour
      x.fillText(text, at, y)
    }
    x.textAlign = 'center'
    x.lineJoin = 'round'
    if (this.names) {
      x.font = `${small ? 11 : 14}px "Faculty Glyphic", sans-serif`
      for (const l of this.labels) {
        const [px, py] = this.spot(l.x, l.y)
        const y = [py, py + 16, py - 16].find((v) => free(px, v, x.measureText(l.name).width))
        if (y === undefined) continue
        x.globalAlpha = 0.45 + Math.min(0.55, (l.of.reduce((s, i) => s + this.lit[i], 0) / l.of.length) * 1.5)
        write(l.name, px, y, '#fff')
      }
    }
    x.globalAlpha = 1
    x.font = '600 11.5px system-ui, sans-serif'
    const ring = (key: number, r: number, colour: string, width = 1.6) => {
      const i = this.index.get(key)
      if (i === undefined) return
      x.strokeStyle = colour
      x.lineWidth = width
      x.beginPath()
      x.arc(spots[i][0], spots[i][1], r, 0, TURN)
      x.stroke()
    }
    this.shown.alike.forEach((key) => ring(key, 4, 'rgb(240 97 109 / 0.6)', 1.1))
    const named = (key: number, colour: string) => {
      const i = this.index.get(key)
      if (i === undefined) return
      const [px, py] = spots[i]
      const width = x.measureText(this.artists[i].name).width
      const y = [py - 10, py + 20, py - 24, py + 34].find((v) => free(px, v, width))
      if (y !== undefined) write(this.artists[i].name, px, y, colour)
    }
    for (const key of this.shown.leftOut) {
      const i = this.index.get(key)
      if (i === undefined) continue
      const [px, py] = spots[i]
      x.strokeStyle = '#f0616d'
      x.lineWidth = 1.8
      x.beginPath()
      x.moveTo(px - 4, py - 4)
      x.lineTo(px + 4, py + 4)
      x.moveTo(px + 4, py - 4)
      x.lineTo(px - 4, py + 4)
      x.stroke()
    }
    this.shown.chosen.forEach((key) => ring(key, 5.5, '#fff'))
    this.shown.chosen.forEach((key) => named(key, '#fff'))
    this.shown.leftOut.slice(0, 40).forEach((key) => named(key, '#ff9aa3'))
    if (this.hovered) ring(this.hovered.key, 7, '#fff')
  }
}
