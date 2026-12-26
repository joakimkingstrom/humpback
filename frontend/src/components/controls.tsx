import { useEffect, useId, useMemo, useRef, useState, type ChangeEvent, type DragEvent, type ReactNode } from 'react'
import { heights, rise } from '../player/levels'
import { lineStops, soundBars, type SoundCurves } from '../player/soundCurve'
import { SoundBars } from './SoundBars'
import { Button } from './ui'

/** A range slider whose track is filled up to the thumb. */
export function Slider({
  label,
  value,
  min,
  max,
  step,
  disabled,
  format = (v) => v.toFixed(1),
  onChange,
}: {
  label: string
  value: number
  min: number
  max: number
  step: number
  disabled?: boolean
  format?: (value: number) => string
  onChange: (value: number) => void
}) {
  const fill = `${((value - min) / (max - min)) * 100}%`
  return (
    <label className={`block ${disabled ? 'opacity-50' : ''}`}>
      <span className="flex justify-between text-sm">
        <span>{label}</span>
        <span className="text-muted tabular-nums">{format(value)}</span>
      </span>
      <input
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
        disabled={disabled}
        onChange={(e) => onChange(Number(e.target.value))}
        className="w-full"
        style={{ ['--fill' as string]: fill }}
      />
    </label>
  )
}

/** Where a track is and how long it is, with a bar to move about in it. `onSeek` is called
 * once the bar is let go of (not at every step of a drag: each is a new request for sound).
 * With `levels` (the track's loudness along it, dB), its curve rises from the bar as the
 * player's does: what's played in the accent colour. With `sound` too (the track's dials
 * along it), the curve is the sound curve's bars. */
export function SeekBar({
  label,
  seconds,
  length,
  levels,
  sound,
  onSeek,
}: {
  label: string
  seconds: number
  length: number
  levels?: number[]
  sound?: SoundCurves
  onSeek: (seconds: number) => void
}) {
  const clip = useId()
  const curve = useMemo(() => rise(heights(levels ?? []), 1000), [levels])
  const bars = useMemo(() => soundBars(levels ?? [], sound), [levels, sound])
  const stops = useMemo(() => lineStops(sound), [sound])
  // While the bar is held: where it's been dragged to.
  const [held, setHeld] = useState<number | null>(null)
  const at = Math.min(held ?? seconds, length)
  const clock = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`
  const letGo = () => {
    if (held === null) return
    setHeld(null)
    onSeek(held)
  }
  return (
    <div className={`flex gap-2 text-xs text-muted tabular-nums ${curve ? 'items-end' : 'items-center'}`}>
      <span className={curve ? 'pb-0.5' : ''}>{clock(at)}</span>
      <div className="min-w-0 flex-1">
        {curve && (
          // (Its foot sits on the bar's line: the bar is 20px tall, its line in the middle.)
          <svg
            viewBox="0 0 1000 1"
            preserveAspectRatio="none"
            data-testid="seek-curve"
            className="pointer-events-none -mb-2.5 block h-6 w-full"
            aria-hidden
          >
            <defs>
              <clipPath id={clip}>
                <rect width={length ? (at / length) * 1000 : 0} height={1} />
              </clipPath>
            </defs>
            {bars.length > 0 ? (
              <SoundBars bars={bars} done={length ? at / length : 0} curve={curve} stops={stops} />
            ) : (
              <>
                <path d={curve} className="fill-text/25" />
                <path d={curve} clipPath={`url(#${clip})`} className="fill-accent" />
              </>
            )}
          </svg>
        )}
        <input
          type="range"
          aria-label={label}
          aria-valuetext={`${clock(at)} of ${clock(length)}`}
          min={0}
          max={Math.floor(length)}
          step={1}
          value={Math.floor(at)}
          onChange={(e) => setHeld(Number(e.target.value))}
          onPointerUp={letGo}
          onKeyUp={letGo}
          onBlur={letGo}
          className="relative block w-full"
          style={{ ['--fill' as string]: `${length ? (at / length) * 100 : 0}%` }}
        />
      </div>
      <span className={curve ? 'pb-0.5' : ''}>{clock(length)}</span>
    </div>
  )
}

/** A whole-number field with − / + buttons instead of the browser's spinners. */
export function Stepper({
  value,
  min,
  max,
  onChange,
  label,
  invalid = false,
}: {
  value: number
  min: number
  max: number
  onChange: (value: number) => void
  label: string
  invalid?: boolean
}) {
  const valid = Number.isFinite(value)
  const step = (delta: number) => onChange(Math.min(max, Math.max(min, (valid ? value : min) + delta)))
  const button = 'flex w-8 items-center justify-center text-muted hover:text-text disabled:opacity-30'
  return (
    <span
      // (A field's frame, in Pop too; a wrong number keeps its red.)
      className={`inline-flex h-9 overflow-hidden rounded-lg border bg-surface-2 ${invalid ? 'border-danger' : 'pop-field border-border focus-within:border-accent'}`}
    >
      <button type="button" className={button} onClick={() => step(-1)} disabled={valid && value <= min} aria-label={`Decrease ${label}`}>
        −
      </button>
      <input
        type="number"
        inputMode="numeric"
        min={min}
        max={max}
        step={1}
        value={valid ? value : ''}
        onChange={(e) => onChange(e.target.valueAsNumber)}
        aria-label={label}
        aria-invalid={invalid}
        className="focus-in-box w-14 bg-transparent text-center text-sm tabular-nums"
      />
      <button type="button" className={button} onClick={() => step(1)} disabled={valid && value >= max} aria-label={`Increase ${label}`}>
        +
      </button>
    </span>
  )
}

/** Choose a file with a button or by dropping it on the area. */
export function FilePicker({
  accept,
  onFile,
  label,
  hint,
}: {
  accept: string
  onFile: (file: File) => void
  label: string
  hint?: ReactNode
}) {
  const input = useRef<HTMLInputElement>(null)
  const [over, setOver] = useState(false)
  const [name, setName] = useState<string | null>(null)
  const take = (file: File | undefined) => {
    if (!file) return
    setName(file.name)
    onFile(file)
  }
  const onDrop = (e: DragEvent) => {
    e.preventDefault()
    setOver(false)
    take(e.dataTransfer.files[0])
  }
  return (
    <div
      onDragOver={(e) => {
        e.preventDefault()
        setOver(true)
      }}
      onDragLeave={() => setOver(false)}
      onDrop={onDrop}
      className={`flex flex-wrap items-center gap-3 rounded-xl border-2 border-dashed p-3 transition-colors ${
        over ? 'border-accent bg-accent/5' : 'border-border'
      }`}
    >
      <input
        ref={input}
        type="file"
        accept={accept}
        aria-label={label}
        className="sr-only"
        onChange={(e: ChangeEvent<HTMLInputElement>) => {
          take(e.target.files?.[0])
          e.target.value = ''
        }}
      />
      <Button onClick={() => input.current?.click()}>{label}</Button>
      <span className="min-w-0 flex-1 truncate text-xs text-muted">{name ?? hint ?? 'or drop a file here'}</span>
    </div>
  )
}

const SWATCHES = [
  '#ffffff', '#d4d4d4', '#8a8a8a', '#3a3a3a', '#000000',
  '#4fd1c5', '#ff7a5c', '#e5484d', '#e93d82', '#8e4ec6',
  '#3e63dd', '#0090ff', '#278681', '#30a46c', '#ffc53d',
] // prettier-ignore

/** A colour as hue (0–360), saturation and brightness (0–1): what the picker moves. */
type Hsv = { h: number; s: number; v: number }

function toHsv(hex: string): Hsv {
  let x = hex.trim().replace(/^#/, '')
  if (x.length === 3) x = [...x].map((c) => c + c).join('')
  if (!/^[0-9a-f]{6}$/i.test(x)) return { h: 0, s: 0, v: 1 }
  const n = Number.parseInt(x, 16)
  const [r, g, b] = [(n >> 16) & 255, (n >> 8) & 255, n & 255].map((c) => c / 255)
  const max = Math.max(r, g, b)
  const d = max - Math.min(r, g, b)
  const h = !d ? 0 : max === r ? ((g - b) / d) % 6 : max === g ? (b - r) / d + 2 : (r - g) / d + 4
  return { h: (h * 60 + 360) % 360, s: max ? d / max : 0, v: max }
}

function toHex({ h, s, v }: Hsv): string {
  const part = (k: number) => {
    const n = (k + h / 60) % 6
    return v - v * s * Math.max(0, Math.min(n, 4 - n, 1))
  }
  return `#${[part(5), part(3), part(1)]
    .map((c) =>
      Math.round(c * 255)
        .toString(16)
        .padStart(2, '0'),
    )
    .join('')}`
}

const within = (x: number) => Math.min(1, Math.max(0, x))

/** Follows a press and a drag over an element: where the pointer is, 0–1 across and down, and
 * when it's let go. */
function follow(e: React.PointerEvent<HTMLElement>, at: (x: number, y: number) => void, done: () => void) {
  const el = e.currentTarget
  const box = el.getBoundingClientRect()
  const place = (p: { clientX: number; clientY: number }) =>
    at(within((p.clientX - box.left) / (box.width || 1)), within((p.clientY - box.top) / (box.height || 1)))
  place(e)
  el.setPointerCapture?.(e.pointerId)
  const move = (p: PointerEvent) => place(p)
  const up = () => {
    el.removeEventListener('pointermove', move)
    el.removeEventListener('pointerup', up)
    el.removeEventListener('pointercancel', up)
    done()
  }
  el.addEventListener('pointermove', move)
  el.addEventListener('pointerup', up)
  el.addEventListener('pointercancel', up)
}

const KNOB =
  'pointer-events-none absolute size-3.5 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-white shadow-[0_0_0_1px_rgba(0,0,0,0.45)]'

/** A colour button that opens preset swatches and a picker of our own for any other colour:
 * saturation and brightness in a square, the hue in a bar (no browser colour dialog). A drag
 * sets the colour when it's let go; the arrow keys set it as they go. */
export function ColorPicker({ value, onChange, label }: { value: string; onChange: (hex: string) => void; label: string }) {
  const id = useId()
  const [open, setOpen] = useState(false)
  const [hsv, setHsv] = useState(() => toHsv(value))
  // (The colour as it's dragged: kept for when the drag ends, between renders.)
  const latest = useRef(hsv)
  const root = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!open) return
    const onDown = (e: MouseEvent) => {
      if (!root.current?.contains(e.target as Node)) setOpen(false)
    }
    document.addEventListener('mousedown', onDown)
    return () => document.removeEventListener('mousedown', onDown)
  }, [open])

  const move = (next: Hsv) => {
    latest.current = next
    setHsv(next)
  }
  const commit = () => {
    const hex = toHex(latest.current)
    if (hex !== value.toLowerCase()) onChange(hex)
  }
  const nudge = (next: Hsv) => {
    move(next)
    commit()
  }
  const keys = (e: React.KeyboardEvent, step: Partial<Record<string, Partial<Hsv>>>) => {
    const by = step[e.key]
    if (!by) return
    e.preventDefault()
    const big = e.shiftKey ? 5 : 1
    nudge({
      h: (((hsv.h + (by.h ?? 0) * big) % 360) + 360) % 360,
      s: within(hsv.s + (by.s ?? 0) * big),
      v: within(hsv.v + (by.v ?? 0) * big),
    })
  }
  const shown = toHex(hsv)

  return (
    <div ref={root} className="relative inline-block">
      <button
        type="button"
        aria-label={`${label}: ${value}`}
        aria-expanded={open}
        aria-controls={id}
        onClick={() => {
          move(toHsv(value))
          setOpen(!open)
        }}
        // (The colour itself: no code beside it.)
        className="pop-field flex h-9 w-11 items-center justify-center rounded-lg border border-border bg-surface-2 hover:border-muted"
      >
        <span className="pop-outline size-6 rounded border border-border" style={{ background: value }} />
      </button>
      {open && (
        <div
          id={id}
          role="dialog"
          aria-label={label}
          onKeyDown={(e) => e.key === 'Escape' && setOpen(false)}
          className="absolute left-0 z-40 mt-1 w-52 space-y-3 rounded-xl border border-border glass bg-surface p-3 shadow-xl"
        >
          <div className="grid grid-cols-5 gap-1.5">
            {SWATCHES.map((hex) => (
              <button
                key={hex}
                type="button"
                aria-label={hex}
                aria-pressed={hex === value.toLowerCase()}
                onClick={() => {
                  onChange(hex)
                  setOpen(false)
                }}
                className={`pop-pick aspect-square rounded-md border ${hex === value.toLowerCase() ? 'ring-2 ring-accent ring-offset-1 ring-offset-surface' : 'border-border'}`}
                style={{ background: hex }}
              />
            ))}
          </div>
          <div
            role="slider"
            tabIndex={0}
            aria-label="Saturation and brightness"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={Math.round(hsv.v * 100)}
            aria-valuetext={`Saturation ${Math.round(hsv.s * 100)}%, brightness ${Math.round(hsv.v * 100)}%`}
            onPointerDown={(e) => follow(e, (x, y) => move({ ...latest.current, s: x, v: 1 - y }), commit)}
            onKeyDown={(e) => keys(e, { ArrowLeft: { s: -0.02 }, ArrowRight: { s: 0.02 }, ArrowUp: { v: 0.02 }, ArrowDown: { v: -0.02 } })}
            className="pop-outline relative h-28 w-full cursor-crosshair touch-none rounded-md ring-1 ring-inset ring-border focus-visible:outline-2 focus-visible:outline-accent"
            style={{
              background: `linear-gradient(to top, #000, transparent), linear-gradient(to right, #fff, transparent), hsl(${hsv.h} 100% 50%)`,
            }}
          >
            <span className={KNOB} style={{ left: `${hsv.s * 100}%`, top: `${(1 - hsv.v) * 100}%`, background: shown }} />
          </div>
          <div className="flex items-center gap-2.5">
            <span className="pop-outline size-6 shrink-0 rounded border border-border" style={{ background: shown }} aria-hidden />
            <div
              role="slider"
              tabIndex={0}
              aria-label="Hue"
              aria-valuemin={0}
              aria-valuemax={359}
              aria-valuenow={Math.round(hsv.h)}
              onPointerDown={(e) => follow(e, (x) => move({ ...latest.current, h: Math.min(359.9, x * 360) }), commit)}
              onKeyDown={(e) => keys(e, { ArrowLeft: { h: -3 }, ArrowDown: { h: -3 }, ArrowRight: { h: 3 }, ArrowUp: { h: 3 } })}
              className="pop-outline relative h-3 flex-1 cursor-pointer touch-none rounded-full ring-1 ring-inset ring-border focus-visible:outline-2 focus-visible:outline-accent"
              style={{ background: 'linear-gradient(to right, #f00, #ff0, #0f0, #0ff, #00f, #f0f, #f00)' }}
            >
              <span className={`${KNOB} top-1/2`} style={{ left: `${(hsv.h / 360) * 100}%`, background: `hsl(${hsv.h} 100% 50%)` }} />
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
