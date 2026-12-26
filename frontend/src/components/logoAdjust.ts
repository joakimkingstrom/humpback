import { useEffect, useState } from 'react'
import type { LogoAdjust } from '../api/artistLogos'
import type { Transform } from '../api/artwork'

/** Nothing adjusted: the logo as it was chosen. */
export const PLAIN_LOGO: LogoAdjust = { contrast: 1, invert: false, greyscale: false, white: false, tint: null }

/** An artist's round picture as it starts: the logo as it is, with a margin, on black. */
export const DEFAULT_TRANSFORM: Transform = { ...PLAIN_LOGO, fit: true, zoom: 1, background: '#000000' }

/** Whether nothing is changed. */
export function isPlain(a: LogoAdjust): boolean {
  return a.contrast === 1 && !a.invert && !a.greyscale && !a.white && !a.tint
}

/** How much of a tint shows (as the server has it). */
const TINT_SHARE = 0.6

/**
 * A logo's pixels (RGBA, as a canvas gives them) adjusted in place, as the server adjusts it
 * when saved (humpback.artwork.images.adjust_logo): all white, greyscale, inverted, its
 * contrast round the visible part's mean grey, then tinted. The see-through parts stay as
 * they are. Keep the two alike.
 */
export function adjustPixels(px: Uint8ClampedArray, a: LogoAdjust) {
  const n = px.length / 4
  const rgb = new Float64Array(n * 3)
  for (let i = 0; i < n; i++) for (let c = 0; c < 3; c++) rgb[i * 3 + c] = px[i * 4 + c]
  const grey = (i: number) => 0.299 * rgb[i * 3] + 0.587 * rgb[i * 3 + 1] + 0.114 * rgb[i * 3 + 2]
  if (a.white) rgb.fill(255)
  if (a.greyscale)
    for (let i = 0; i < n; i++) {
      const g = grey(i)
      rgb[i * 3] = rgb[i * 3 + 1] = rgb[i * 3 + 2] = g
    }
  if (a.invert) for (let k = 0; k < rgb.length; k++) rgb[k] = 255 - rgb[k]
  if (a.contrast !== 1) {
    let [sum, seen] = [0, 0]
    for (let i = 0; i < n; i++)
      if (px[i * 4 + 3] > 0) {
        sum += grey(i)
        seen++
      }
    const mean = seen ? sum / seen : 128
    for (let k = 0; k < rgb.length; k++) rgb[k] = mean + a.contrast * (rgb[k] - mean)
  }
  if (a.tint) {
    const tint = [1, 3, 5].map((at) => parseInt(a.tint!.slice(at, at + 2), 16))
    for (let k = 0; k < rgb.length; k++) rgb[k] = rgb[k] * (1 - TINT_SHARE) + ((rgb[k] * tint[k % 3]) / 255) * TINT_SHARE
  }
  for (let i = 0; i < n; i++) for (let c = 0; c < 3; c++) px[i * 4 + c] = Math.floor(Math.min(255, Math.max(0, rgb[i * 3 + c])) + 0.5)
}

/** The logo at `src`, adjusted, as an address to show it from: the logo itself while it's
 * drawn, when nothing's adjusted, or where the browser can't draw it. */
export function useAdjustedLogo(src: string | null, adjust: LogoAdjust): string | null {
  const [drawn, setDrawn] = useState<{ src: string; key: string; url: string } | null>(null)
  const key = JSON.stringify(adjust)
  const plain = isPlain(adjust)
  useEffect(() => {
    if (!src || plain) return
    let gone = false
    const img = new Image()
    img.onload = () => {
      const canvas = document.createElement('canvas')
      const ctx = canvas.getContext('2d')
      if (gone || !ctx || !img.naturalWidth) return
      canvas.width = img.naturalWidth
      canvas.height = img.naturalHeight
      ctx.drawImage(img, 0, 0)
      try {
        const data = ctx.getImageData(0, 0, canvas.width, canvas.height)
        adjustPixels(data.data, JSON.parse(key) as LogoAdjust)
        ctx.putImageData(data, 0, 0)
        setDrawn({ src, key, url: canvas.toDataURL('image/png') })
      } catch {
        // (Not drawn: the logo as it is.)
      }
    }
    img.src = src
    return () => {
      gone = true
    }
  }, [src, key, plain])
  if (!src || plain) return src
  return drawn && drawn.src === src && drawn.key === key ? drawn.url : src
}
