import { useEffect, useRef, useState } from 'react'
import { placesAt, type CoverMaskOf } from '../api/quiz'

/** How fine the dots get before the cover shows as it is (across). */
const FINE = 72
const GLIDE = 'transition-all duration-500 ease-out motion-reduce:transition-none'

/**
 * An album's cover, hidden in one of several ways (the server's choice): in pieces that have
 * changed places, under squares lifted one by one, from close up, in big dots, through a hole,
 * or blurred. `left` is how much of the hiding is left: 1 at the start, 0 for the whole cover.
 */
export function CoverMask({ src, mask, left, blur }: { src: string; mask: CoverMaskOf | null | undefined; left: number; blur: number }) {
  const whole = <img src={src} alt="An album cover" className="size-full object-cover" />
  if (left <= 0) return whole
  const gone = 1 - left
  const at = mask ? `${mask.x * 100}% ${mask.y * 100}%` : '50% 50%'
  if (mask?.way === 'tiles' || mask?.way === 'squares') {
    const side = mask.amount
    const count = side * side
    const spot = (n: number) => ({ left: `${((n % side) * 100) / side}%`, top: `${(Math.floor(n / side) * 100) / side}%` })
    const size = { width: `${100 / side}%`, height: `${100 / side}%` }
    const done = Math.floor(gone * count)
    if (mask.way === 'squares') {
      const lifted = new Set(mask.order.slice(0, done + 1))
      return (
        <div className="relative size-full" data-testid="cover-squares">
          {whole}
          {mask.order.map((_, n) => (
            <span
              key={n}
              className={`absolute border border-border bg-surface-2 ${GLIDE} ${lifted.has(n) ? 'scale-50 opacity-0' : ''}`}
              style={{ ...spot(n), ...size }}
            />
          ))}
        </div>
      )
    }
    return (
      <div role="img" aria-label="An album cover" className="relative size-full" data-testid="cover-tiles">
        {placesAt(mask.order, done).map((place, n) => (
          <span
            key={n}
            className={`absolute ${GLIDE}`}
            style={{
              ...spot(place),
              ...size,
              backgroundImage: `url("${src}")`,
              backgroundSize: `${side * 100}% ${side * 100}%`,
              backgroundPosition: `${((n % side) * 100) / (side - 1)}% ${(Math.floor(n / side) * 100) / (side - 1)}%`,
            }}
          />
        ))}
      </div>
    )
  }
  if (mask?.way === 'dots') return <Dots src={src} across={Math.round(mask.amount * (FINE / mask.amount) ** gone)} />
  const style =
    mask?.way === 'zoom'
      ? { transform: `scale(${(1 + (mask.amount - 1) * left).toFixed(3)})`, transformOrigin: at }
      : mask?.way === 'hole'
        ? { clipPath: `circle(${(mask.amount + (120 - mask.amount) * gone ** 2).toFixed(1)}% at ${at})` }
        : { filter: `blur(${(blur * left).toFixed(1)}px)`, transform: 'scale(1.1)' }
  return <img src={src} alt="An album cover" className="size-full object-cover" style={style} />
}

/** The cover drawn in squares of one colour, so many across. */
function Dots({ src, across }: { src: string; across: number }) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const [picture, setPicture] = useState<HTMLImageElement | null>(null)
  useEffect(() => {
    const img = new Image()
    img.onload = () => setPicture(img)
    img.src = src
    return () => {
      img.onload = null
    }
  }, [src])
  useEffect(() => {
    const el = canvas.current
    const draw = el?.getContext('2d')
    if (!el || !draw || !picture) return
    el.width = el.height = across
    draw.imageSmoothingQuality = 'high'
    const side = Math.min(picture.naturalWidth, picture.naturalHeight)
    draw.drawImage(picture, (picture.naturalWidth - side) / 2, (picture.naturalHeight - side) / 2, side, side, 0, 0, across, across)
  }, [across, picture])
  return <canvas ref={canvas} role="img" aria-label="An album cover" className="size-full [image-rendering:pixelated]" />
}
