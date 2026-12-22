import { useEffect, useState } from 'react'
import { imageUrl } from '../api/library'
import { rgbToHex, type Rgb } from '../accent'
import { current, usePlayer } from './engine'

/**
 * The colour of the cover playing, for the app's colours (a setting): the cover's accent as
 * the server worked it out, or else one read from the cover here, the same way. None when
 * nothing's playing (stopped): pausing keeps it.
 */

const found = new Map<string, string | null>()

/** The cover's accent, its liveliest colour: the most colourful hue, by how much of the cover
 * has it (as the server's cover_colours.accent_colour). */
export function mainColour(pixels: Uint8ClampedArray): string | null {
  const buckets = Array.from({ length: 12 }, () => ({ weight: 0, rgb: [0, 0, 0] as Rgb }))
  for (let i = 0; i < pixels.length; i += 4) {
    const [r, g, b, a] = [pixels[i], pixels[i + 1], pixels[i + 2], pixels[i + 3]]
    if (a < 128) continue
    const max = Math.max(r, g, b)
    const min = Math.min(r, g, b)
    const sat = max === 0 ? 0 : (max - min) / max
    const light = (max + min) / 510
    if (sat < 0.25 || light < 0.12 || light > 0.92) continue // (greys, near-black, near-white)
    let hue = 0
    if (max === r) hue = ((g - b) / (max - min) + 6) % 6
    else if (max === g) hue = (b - r) / (max - min) + 2
    else hue = (r - g) / (max - min) + 4
    const bucket = buckets[Math.floor(hue * 2) % 12]
    const w = sat
    bucket.weight += w
    bucket.rgb[0] += r * w
    bucket.rgb[1] += g * w
    bucket.rgb[2] += b * w
  }
  const best = buckets.reduce((a, b) => (b.weight > a.weight ? b : a))
  if (best.weight < 2) return null // (a grey cover: no colour of its own)
  return rgbToHex(best.rgb.map((v) => v / best.weight) as Rgb)
}

async function readColour(src: string): Promise<string | null> {
  const img = new Image()
  img.src = src
  await img.decode()
  const canvas = document.createElement('canvas')
  canvas.width = canvas.height = 32
  const ctx = canvas.getContext('2d', { willReadFrequently: true })
  if (!ctx) return null
  ctx.drawImage(img, 0, 0, 32, 32)
  return mainColour(ctx.getImageData(0, 0, 32, 32).data)
}

export function usePlayingColour(enabled: boolean): string | null {
  const player = usePlayer()
  const item = current()
  const playing = enabled && player.status !== 'idle' && item !== null && player.libraryId !== null
  const src = playing && !item.colour && item.thumb ? imageUrl(player.libraryId!, item.thumb, 64) : null
  const [read, setRead] = useState<{ src: string; colour: string | null } | null>(null)
  useEffect(() => {
    if (!src || found.has(src)) return
    let live = true
    readColour(src)
      .catch(() => null)
      .then((colour) => {
        found.set(src, colour)
        if (live) setRead({ src, colour })
      })
    return () => {
      live = false
    }
  }, [src])
  if (!playing) return null
  if (item.colour) return item.colour
  if (src && found.has(src)) return found.get(src) ?? null
  return read?.src === src ? read.colour : null
}
