import { useEffect, useState } from 'react'

type Cut = { src: string; url: string; w: number; h: number }

/** A logo with its clear edges cut off (fanart.tv's come 800 × 310, the lettering in the
 *  middle), shown as big as it was with them, so the lettering itself sits in the corner.
 *  `maxWidth` (a CSS length) and `maxHeight` are the room the whole logo had. Where the
 *  picture can't be read (another server's, say), it's shown as it is. */
export function TrimmedLogo({
  src,
  alt,
  maxWidth,
  maxHeight,
  className,
  onError,
}: {
  src: string
  alt: string
  maxWidth: string
  maxHeight: number
  className?: string
  onError?: () => void
}) {
  const [cut, setCut] = useState<Cut | 'plain' | null>(null)
  useEffect(() => {
    let gone = false
    let url: string | null = null
    const img = new Image()
    img.onload = () => {
      const part = trim(img)
      if (gone) return
      if (!part) return setCut('plain')
      part.canvas.toBlob((blob) => {
        if (gone) return
        if (!blob) return setCut('plain')
        url = URL.createObjectURL(blob)
        setCut({ src, url, w: part.w / img.naturalWidth, h: part.h / img.naturalHeight })
      })
    }
    img.onerror = () => !gone && setCut('plain')
    img.src = src
    return () => {
      gone = true
      if (url) URL.revokeObjectURL(url)
    }
  }, [src])

  if (cut && cut !== 'plain' && cut.src === src) {
    return (
      <img
        src={cut.url}
        alt={alt}
        className={className}
        style={{ maxWidth: `calc(${maxWidth} * ${cut.w})`, maxHeight: maxHeight * cut.h }}
      />
    )
  }
  // (Until it's trimmed it keeps its room, unseen, so nothing jumps when it shows.)
  return (
    <img
      src={src}
      alt={alt}
      onError={onError}
      className={`${className ?? ''} ${cut === 'plain' ? '' : 'invisible'}`}
      style={{ maxWidth, maxHeight }}
    />
  )
}

/** The part of the picture that isn't (almost) clear, drawn on its own; null when there's
 *  nothing to cut or the picture can't be read. */
function trim(img: HTMLImageElement): { canvas: HTMLCanvasElement; w: number; h: number } | null {
  const { naturalWidth: w, naturalHeight: h } = img
  if (!w || !h) return null
  try {
    const canvas = document.createElement('canvas')
    canvas.width = w
    canvas.height = h
    const context = canvas.getContext('2d', { willReadFrequently: true })
    if (!context) return null
    context.drawImage(img, 0, 0)
    const { data } = context.getImageData(0, 0, w, h)
    let top = h,
      bottom = -1,
      left = w,
      right = -1
    for (let y = 0; y < h; y++) {
      for (let x = 0; x < w; x++) {
        if (data[(y * w + x) * 4 + 3] > 12) {
          if (y < top) top = y
          if (y > bottom) bottom = y
          if (x < left) left = x
          if (x > right) right = x
        }
      }
    }
    if (bottom < 0 || (top === 0 && left === 0 && right === w - 1 && bottom === h - 1)) return null
    const cw = right - left + 1,
      ch = bottom - top + 1
    const out = document.createElement('canvas')
    out.width = cw
    out.height = ch
    out.getContext('2d')?.drawImage(canvas, left, top, cw, ch, 0, 0, cw, ch)
    return { canvas: out, w: cw, h: ch }
  } catch {
    return null
  }
}
