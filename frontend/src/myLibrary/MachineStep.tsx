import { useEffect, useRef, useState, type CSSProperties } from 'react'
import { Button } from '../components/ui'
import { formatCount } from '../format'
import { useReducedMotion } from '../motion'
import { genreHue, genreName, type GenreKey } from './genres'
import { buildMachine, captionAt, END, GO, listenedAt, recordAt } from './machine'

/** The wizard's film, between choosing genres and hearing what they give: the machine presses
 * the library as a record (machine.ts), which comes to you with your name on it. */
export function MachineStep({
  genres,
  name,
  artists,
  tracks,
  all,
  onDone,
}: {
  genres: GenreKey[]
  /** Whose library it is, for the label. */
  name: string
  artists: number
  tracks: number
  /** How many tracks the server has: those listened to. */
  all: number
  onDone: () => void
}) {
  const scene = useRef<HTMLDivElement>(null)
  const svg = useRef<SVGSVGElement>(null)
  const record = useRef<HTMLDivElement>(null)
  const rays = useRef<HTMLDivElement>(null)
  const count = useRef<HTMLParagraphElement>(null)
  const next = useRef<HTMLDivElement>(null)
  // Skipped: straight to the record coming out.
  const skipped = useRef(false)
  const [run, setRun] = useState(0)
  const [caption, setCaption] = useState(captionAt(0))
  const [over, setOver] = useState(false)
  const calm = useReducedMotion()
  const hues = genres.map((g) => genreHue(g) ?? 200)
  const colours = hues.join()

  useEffect(() => {
    if (!svg.current || !scene.current) return
    const el = scene.current
    const machine = buildMachine(svg.current, colours.split(',').map(Number))
    let frame = 0
    let last = 0
    const show = (t: number) => {
      last = t
      const [w, h] = [el.clientWidth || 1, el.clientHeight || 1]
      const at = recordAt(t, machine.draw(t, w, h), w, h)
      if (record.current) {
        record.current.style.setProperty('--size', `${at.size}px`)
        record.current.style.opacity = t >= GO ? '1' : '0'
        record.current.style.transform = at.transform
      }
      if (svg.current) svg.current.style.filter = at.come ? `brightness(${1 - at.come * 0.72}) blur(${at.come * 5}px)` : ''
      if (rays.current) rays.current.style.opacity = String(at.come)
      if (count.current && t < GO)
        count.current.textContent = t > 0.6 ? `${formatCount(Math.round(all * listenedAt(t)))} tracks listened to` : '\u00a0'
      setCaption(captionAt(t))
      setOver(t >= END)
    }
    skipped.current = false
    let start: number | null = null
    const tick = (now: number) => {
      if (start === null) start = now
      if (skipped.current) {
        skipped.current = false
        start = now - GO * 1000
      }
      const t = calm ? END : (now - start) / 1000
      show(Math.min(t, END))
      if (t < END) frame = requestAnimationFrame(tick)
    }
    frame = requestAnimationFrame(tick)
    const seen = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(() => show(last))
    seen?.observe(el)
    return () => {
      cancelAnimationFrame(frame)
      seen?.disconnect()
    }
  }, [colours, calm, all, run])

  useEffect(() => {
    if (over) next.current?.querySelector<HTMLElement>('button:last-child')?.focus({ preventScroll: true })
  }, [over])

  const sun = hues.length
    ? Array.from(
        { length: 16 },
        (_, i) => `${i % 2 ? 'transparent' : `hsl(${hues[(i >> 1) % hues.length]} 80% 60% / .3)`} ${i * 22.5}deg ${(i + 1) * 22.5}deg`,
      )
    : []
  const rim = hues.map((h, i) => `hsl(${h} 72% 58%) ${(i / hues.length) * 100}% ${((i + 1) / hues.length) * 100}%`)
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div ref={scene} className="relative min-h-0 flex-1 overflow-hidden rounded-t-2xl border-b-4 border-[#071420] bg-[#0b1c2c]">
        <svg ref={svg} aria-hidden className="absolute inset-0 size-full" />
        <div ref={rays} aria-hidden className="record-rays" style={{ background: `conic-gradient(${sun.join(',')})` }} />
        <div ref={record} aria-hidden className="record" style={{ opacity: 0 }}>
          <div className="record-sheen" />
          <div className="record-label" style={{ background: `conic-gradient(${rim.join(',')})` }}>
            <div className="record-paper">
              <small>Side A</small>
              <b style={{ '--long': Math.min(0.052, 0.36 / (name.length + 2)) } as CSSProperties}>{name}’s</b>
              <i />
              <b>Humpback library</b>
              <small>{genres.length < 4 ? genres.map(genreName).join(' · ') : `${genres.length} genres`}</small>
            </div>
          </div>
        </div>
        {!over && (
          <Button
            variant="secondary"
            className="absolute right-4 top-4"
            onClick={() => {
              skipped.current = true
            }}
          >
            Skip
          </Button>
        )}
      </div>
      <div className="flex flex-col items-center gap-1 px-4 pb-[calc(env(safe-area-inset-bottom)+1.25rem)] pt-4 text-center">
        <h2 aria-live="polite" className="text-2xl">
          {caption}
        </h2>
        {over ? (
          <p className="tabular-nums text-muted">{`${formatCount(artists)} artists · ${formatCount(tracks)} tracks`}</p>
        ) : (
          <p ref={count} className="tabular-nums text-muted">
            {'\u00a0'}
          </p>
        )}
        <div ref={next} className={`mt-3 flex gap-2 ${over ? '' : 'invisible'}`}>
          <Button variant="ghost" onClick={() => setRun((n) => n + 1)}>
            Watch again
          </Button>
          <Button variant="primary" onClick={onDone}>
            Play some of it
          </Button>
        </div>
      </div>
    </div>
  )
}
