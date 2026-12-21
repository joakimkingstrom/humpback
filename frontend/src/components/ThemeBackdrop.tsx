import { useEffect, useRef, useState } from 'react'
import { imageUrl } from '../api/library'
import type { Rgb, Theme } from '../accent'
import {
  BASE,
  DEFAULT_STRENGTH,
  DEFAULT_STYLE,
  SIDE,
  drifted,
  mixRgb,
  paint,
  points,
  readCover,
  rgbToHex,
  SPEED_RATE,
  type BackdropSpeed,
  type BackdropStyle,
  type CoverColours,
  type Point,
} from '../backdrop'
import { useReducedMotion } from '../motion'
import { current, usePlayer } from '../player/engine'

/** How long the colours take to glide from one track's to the next (ms). */
const GLIDE = 1200
/** The glow's own size (px): small, as it's blurred and stretched to the window. */
const W = 40
/** While it moves slowly: frames a second (it's slow, so few are needed). */
const FPS = 24

const read = new Map<string, CoverColours | null>()

async function coverColours(src: string): Promise<CoverColours | null> {
  const img = new Image()
  img.src = src
  await img.decode()
  const canvas = document.createElement('canvas')
  canvas.width = canvas.height = SIDE
  const ctx = canvas.getContext('2d', { willReadFrequently: true })
  if (!ctx) return null
  ctx.drawImage(img, 0, 0, SIDE, SIDE)
  return readCover(ctx.getImageData(0, 0, SIDE, SIDE).data)
}

/** The page's background colour as the theme (and the style) has it. */
function pageBackground(theme: Theme): string {
  const value = getComputedStyle(document.documentElement).getPropertyValue('--color-bg').trim()
  if (/^#[0-9a-f]{3,8}$/i.test(value)) return value.slice(0, 7)
  const rgb = value.match(/\d+(\.\d+)?/g)
  return rgb && rgb.length >= 3 ? rgbToHex(rgb.slice(0, 3).map(Number) as Rgb) : BASE[theme]
}

export type BackdropSettings = {
  style?: BackdropStyle | null
  moves?: boolean | null
  strength?: number | null
  speed?: BackdropSpeed | null
}

/**
 * The Dark and Light themes' background: a soft glow in the colours of the cover playing
 * (backdrop.ts), behind everything. The colours glide from track to track; pausing keeps
 * them and stopping goes back to the theme's own background. With "Animated", the glow
 * drifts (not when the system asks for less motion).
 */
export function ThemeBackdrop({ theme, styleId, settings }: { theme: Theme; styleId: string; settings: BackdropSettings }) {
  const player = usePlayer()
  const item = current()
  const reduced = useReducedMotion()
  const style = settings.style ?? DEFAULT_STYLE
  const strength = settings.strength ?? DEFAULT_STRENGTH
  const moves = Boolean(settings.moves) && !reduced && style !== 'blurred'
  const rate = SPEED_RATE[settings.speed ?? 'normal']
  // How far the drift has got (seconds at the normal speed): advanced frame by frame at the
  // chosen speed, so changing it changes the pace, not where the colours are.
  const drift = useRef({ last: 0, seconds: 0 })
  const thumb = player.status !== 'idle' && player.libraryId !== null && item?.thumb ? item.thumb : null
  const src = thumb ? imageUrl(player.libraryId!, thumb, 64) : null
  const big = thumb ? imageUrl(player.libraryId!, thumb, 300) : null

  const [colours, setColours] = useState<{ src: string; colours: CoverColours | null } | null>(null)
  useEffect(() => {
    if (!src || read.has(src) || style === 'blurred') return
    let live = true
    coverColours(src)
      .catch(() => null)
      .then((found) => {
        read.set(src, found)
        if (live) setColours({ src, colours: found })
      })
    return () => {
      live = false
    }
  }, [src, style])
  const cover = !src ? null : read.has(src) ? (read.get(src) ?? null) : colours?.src === src ? colours.colours : undefined

  const canvas = useRef<HTMLCanvasElement>(null)
  // What's shown now, and where it's going.
  const shown = useRef<Rgb[] | null>(null)
  const glide = useRef<{ from: Rgb[]; to: Point[]; start: number } | null>(null)
  const shownTheme = useRef<Theme | null>(null)
  useEffect(() => {
    if (style === 'blurred' || cover === undefined) return // (still reading the cover)
    // From the next frame: the theme and the style are on the page by then (the layout puts
    // them there after this), and a style may have a background of its own.
    const begin = (now: number) => {
      const to = points(cover, style, theme, pageBackground(theme), strength, src ?? '')
      // (A new theme is there at once: the glide is for one track's colours to the next.)
      const from = shown.current && shownTheme.current === theme ? shown.current : to.map((p) => p.rgb)
      shownTheme.current = theme
      glide.current = { from, to, start: now }
      draw(now)
    }
    let frame = 0
    let last = 0
    let pixels: ImageData | null = null
    const draw = (now: number) => {
      const g = glide.current
      const ctx = canvas.current?.getContext('2d')
      if (!g || !ctx) return
      pixels ??= ctx.createImageData(W, W)
      const t = Math.min(1, (now - g.start) / GLIDE)
      const ease = t < 0.5 ? 2 * t * t : 1 - (-2 * t + 2) ** 2 / 2
      const rgb = g.to.map((p, i) => mixRgb(g.from[i], p.rgb, ease))
      shown.current = rgb
      const d = drift.current
      // (A long gap, such as a hidden tab, doesn't jump ahead.)
      if (d.last) d.seconds += (Math.min(now - d.last, 250) / 1000) * rate
      d.last = now
      const at = moves ? g.to.map((p, i) => drifted(p, i, d.seconds)) : g.to
      paint(pixels.data, W, W, at, rgb)
      ctx.putImageData(pixels, 0, 0)
      last = now
      if (t < 1 || moves) frame = requestAnimationFrame(next)
    }
    const next = (now: number) => {
      // (Gliding: every frame; only drifting: a few a second.)
      const gliding = glide.current && now - glide.current.start < GLIDE
      if (!gliding && now - last < 1000 / FPS) frame = requestAnimationFrame(next)
      else draw(now)
    }
    frame = requestAnimationFrame(begin)
    return () => cancelAnimationFrame(frame)
  }, [cover, style, theme, styleId, strength, src, moves, rate])

  // The blurred cover: the last two, the new one fading in over the old.
  const [layers, setLayers] = useState<string[]>([])
  const wanted = style === 'blurred' ? big : null
  if (wanted ? layers.at(-1) !== wanted : layers.length > 0) setLayers(wanted ? [...layers.slice(-1), wanted] : [])

  return (
    <div
      aria-hidden
      className="pointer-events-none fixed inset-0 -z-10 overflow-hidden"
      style={{ background: 'var(--color-bg)' }}
      data-testid="theme-backdrop"
    >
      {style === 'blurred' ? (
        <>
          {layers.map((url) => (
            <img
              key={url}
              src={url}
              alt=""
              className="backdrop-in absolute inset-0 size-full scale-125 object-cover blur-[60px]"
              style={{ opacity: (strength / 100) * 0.9 }}
            />
          ))}
          <div className="absolute inset-0" style={{ background: 'color-mix(in srgb, var(--color-bg) 35%, transparent)' }} />
        </>
      ) : (
        <canvas ref={canvas} width={W} height={W} className="absolute -inset-[10%] h-[120%] w-[120%] blur-3xl" />
      )}
    </div>
  )
}
