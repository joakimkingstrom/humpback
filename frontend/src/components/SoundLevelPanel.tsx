import { useQuery } from '@tanstack/react-query'
import { useEffect, useMemo, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react'
import { useDevMode, usePlayerSettings, useSetPreferences } from '../api/hooks'
import { useLevels, type QueueItem } from '../api/player'
import { deckLevels, fadeOutlook, outputLevels, setMetering, usePlayer, type DeckLevel, type FadeOutlook } from '../player/engine'
import { clock as timeOfDay, logText, named, playerLog, secs, watchLog, type LogLine } from '../player/devLog'
import { along, decibels, fallTo, hold, METER_LOW_DB, wholeLevel, within, type Held, type Spot } from '../player/soundLevel'
import { Tooltip } from './Tooltip'
import { Button, FoldChevron, Help } from './ui'

/** How often the panel reads the decks (ms). */
const EVERY_MS = 200
/** The bar's range: dB against the track's own loudness. */
const LOW_DB = -40
const HIGH_DB = 10

const ROLES: Record<DeckLevel['role'], string> = { playing: 'Playing', outgoing: 'Ending', incoming: 'Coming in' }

/** Where a track is in its levels: the level of the stretch it's in (dB). */
function levelAt(levels: number[] | undefined, at: number, length: number): number | null {
  if (!levels?.length || !Number.isFinite(length) || length <= 0) return null
  return levels[Math.min(levels.length - 1, Math.max(0, Math.floor((at / length) * levels.length)))]
}

/** Where the panel was dragged to (its top left), kept in this browser. */
const SPOT_KEY = 'sound-level-panel:spot'
/** How far an arrow key moves it (px), and with Shift. */
const STEP = 16
const BIG_STEP = 64

function storedSpot(): Spot | null {
  try {
    const v = JSON.parse(localStorage.getItem(SPOT_KEY) ?? 'null') as Partial<Spot> | null
    return v && Number.isFinite(v.x) && Number.isFinite(v.y) ? { x: v.x!, y: v.y! } : null
  } catch {
    return null
  }
}

function keepSpot(spot: Spot | null) {
  try {
    if (spot) localStorage.setItem(SPOT_KEY, JSON.stringify(spot))
    else localStorage.removeItem(SPOT_KEY)
  } catch {
    // private browsing: just for now
  }
}

/** Settings → Play → Between tracks, or the header's Dev mode menu: how loud it is now, over the
 * page, wherever it's dragged to. What goes out, live (peak and RMS, each channel). Each track
 * playing against its own loudness (as the quiet ending and intro are set), with the limit that
 * counts where it is, and against full scale. Where the sound can't be heard (Safari), from the
 * loudness analysis instead. */
export function SoundLevelPanel() {
  const settings = usePlayerSettings()
  // (Only in dev mode: see private/dev-mode.md.)
  const on = useDevMode() && settings.sound_level_panel === true
  const save = useSetPreferences()
  const player = usePlayer()
  const [decks, setDecks] = useState<DeckLevel[]>([])
  const [outlook, setOutlook] = useState<FadeOutlook | null>(null)
  const panel = useRef<HTMLElement>(null)
  const [spot, setSpot] = useState<Spot | null>(storedSpot)
  const latest = useRef(spot)
  const grab = useRef<{ dx: number; dy: number } | null>(null)
  const fit = (to: Spot) => {
    const r = panel.current?.getBoundingClientRect()
    return within(to, { width: r?.width ?? 320, height: r?.height ?? 240 }, { width: window.innerWidth, height: window.innerHeight })
  }
  const moveTo = (to: Spot | null, keep = true) => {
    const next = to && fit(to)
    latest.current = next
    setSpot(next)
    if (keep) keepSpot(next)
  }
  // (A smaller window: it stays inside, without forgetting where it was put.)
  const placed = spot !== null
  useEffect(() => {
    if (!placed) return
    const inside = () => {
      const r = panel.current?.getBoundingClientRect()
      setSpot(
        (s) =>
          s && within(s, { width: r?.width ?? 320, height: r?.height ?? 240 }, { width: window.innerWidth, height: window.innerHeight }),
      )
    }
    inside()
    window.addEventListener('resize', inside)
    return () => window.removeEventListener('resize', inside)
  }, [placed, on])
  const onGrab = (e: PointerEvent<HTMLElement>) => {
    if (e.button !== 0 || !panel.current || (e.target as HTMLElement).closest('[data-no-drag]')) return
    const r = panel.current.getBoundingClientRect()
    grab.current = { dx: e.clientX - r.left, dy: e.clientY - r.top }
    e.currentTarget.setPointerCapture?.(e.pointerId)
    e.preventDefault()
  }
  const onDrag = (e: PointerEvent<HTMLElement>) => {
    if (grab.current) moveTo({ x: e.clientX - grab.current.dx, y: e.clientY - grab.current.dy }, false)
  }
  const onLetGo = () => {
    if (!grab.current) return
    grab.current = null
    keepSpot(latest.current)
  }
  const onKey = (e: KeyboardEvent<HTMLButtonElement>) => {
    const r = panel.current?.getBoundingClientRect()
    if (!r) return
    const step = e.shiftKey ? BIG_STEP : STEP
    const by: Record<string, [number, number]> = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] }
    if (e.key === 'Home') moveTo(null)
    else if (by[e.key]) moveTo({ x: r.left + by[e.key][0], y: r.top + by[e.key][1] })
    else return
    e.preventDefault()
  }
  useEffect(() => {
    if (!on) return
    setMetering(true)
    const t = setInterval(() => {
      setDecks(deckLevels())
      setOutlook(fadeOutlook())
    }, EVERY_MS)
    return () => clearInterval(t)
  }, [on])
  if (!on) return null
  const heard = decks.some((d) => d.db !== null)
  return (
    // (Above now playing's screen, z-40, as above the rest of the app; under dialogs, z-50.)
    <section
      ref={panel}
      aria-label="Sound level"
      style={spot ? { left: spot.x, top: spot.y } : undefined}
      className={`pop-card fixed z-[45] max-h-[70vh] w-80 overflow-y-auto rounded-2xl border border-border bg-surface/95 p-4 text-sm shadow-lg backdrop-blur ${spot ? '' : 'bottom-24 right-4 max-md:bottom-36'}`}
    >
      <header
        className="-mx-4 -mt-4 mb-3 flex cursor-grab touch-none select-none items-center justify-between gap-2 px-4 pt-4 active:cursor-grabbing"
        onPointerDown={onGrab}
        onPointerMove={onDrag}
        onPointerUp={onLetGo}
        onPointerCancel={onLetGo}
        onDoubleClick={(e) => !(e.target as HTMLElement).closest('[data-no-drag]') && moveTo(null)}
      >
        <Tooltip content="Drag it anywhere. Double-click puts it back in the corner.">
          <button
            type="button"
            aria-label="Move the sound level panel"
            aria-keyshortcuts="ArrowLeft ArrowRight ArrowUp ArrowDown Home"
            onKeyDown={onKey}
            className="-ml-1.5 flex size-6 shrink-0 cursor-grab items-center justify-center rounded text-muted hover:text-text"
          >
            <svg viewBox="0 0 24 24" className="size-4" fill="currentColor" aria-hidden>
              {[8, 16].flatMap((x) => [6, 12, 18].map((y) => <circle key={`${x}-${y}`} cx={x} cy={y} r={1.6} />))}
            </svg>
          </button>
        </Tooltip>
        <h2 className="mr-auto font-medium">
          <Help text="Against the track: how much quieter or louder it is now than the track as a whole, the scale the quiet ending and intro are set on. The line on the bar is where that limit is. Full scale: the loudest a file can be.">
            Sound level
          </Help>
        </h2>
        <button
          type="button"
          data-no-drag
          aria-label="Hide the sound level"
          onClick={() => save.mutate({ player: { ...settings, sound_level_panel: false } })}
          className="flex size-7 shrink-0 items-center justify-center rounded-full text-lg text-muted hover:bg-surface-2 hover:text-text"
        >
          ×
        </button>
      </header>
      <OutputMeter />
      {decks.length === 0 ? (
        <p className="text-muted">Nothing’s playing here.</p>
      ) : (
        <ul className="space-y-4">
          {decks.map((d) => (
            <DeckRow
              key={`${d.role}-${d.item.item_id}`}
              libraryId={player.libraryId}
              deck={d}
              quietEnd={settings.fade_end_db}
              quietStart={settings.fade_start_db}
            />
          ))}
        </ul>
      )}
      {decks.length > 0 && !heard && (
        <p className="mt-3 text-xs text-muted">From the loudness analysis: this browser can’t measure the sound as it plays.</p>
      )}
      {outlook && decks.length > 0 && <NextFade outlook={outlook} />}
      <PlayerLog />
    </section>
  )
}

function DeckRow({
  libraryId,
  deck,
  quietEnd,
  quietStart,
}: {
  libraryId: number | null
  deck: DeckLevel
  quietEnd: number
  quietStart: number
}) {
  const levels = useLevels(libraryId, deck.item.item_key).data
  const whole = wholeLevel(levels)
  const full = deck.db ?? levelAt(levels, deck.at, deck.length)
  const against = full !== null && whole !== null ? full - whole : null
  // The limit that counts here: the intro's in its first half (and coming in), else the ending's.
  const intro = deck.role === 'incoming' || (deck.role === 'playing' && deck.at < deck.length / 2)
  const limit = intro ? quietStart : quietEnd
  const quiet = against !== null && against < limit
  const share = (db: number) => `${(Math.min(Math.max(db, LOW_DB), HIGH_DB) - LOW_DB) / ((HIGH_DB - LOW_DB) / 100)}%`
  return (
    <li>
      <p className="flex justify-between gap-2 text-xs text-muted">
        <span>{ROLES[deck.role]}</span>
        <span className="tabular-nums">{clock(deck.at)}</span>
      </p>
      <p className="truncate font-medium">{title(deck.item)}</p>
      <div
        role="meter"
        aria-label={`${title(deck.item)}: against the track`}
        aria-valuemin={LOW_DB}
        aria-valuemax={HIGH_DB}
        aria-valuenow={against ?? LOW_DB}
        aria-valuetext={against !== null ? decibels(against) : 'Not known'}
        className="relative mt-2 h-2 overflow-hidden rounded-full bg-surface-2"
      >
        {against !== null && (
          <div
            className={`h-full rounded-full transition-[width] duration-200 ${quiet ? 'bg-accent' : 'bg-text/60'}`}
            style={{ width: share(against) }}
          />
        )}
        <span className="absolute inset-y-0 w-0.5 bg-text" style={{ left: share(limit) }} aria-hidden />
      </div>
      <p className="mt-1.5 flex items-baseline justify-between gap-2 tabular-nums">
        <span className="text-base font-medium">{against !== null ? decibels(against) : '–'}</span>
        <span className="text-xs text-muted">{full !== null ? `${decibels(full)} full scale` : ''}</span>
      </p>
      <p className="text-xs text-muted">
        {intro ? 'Quiet intro' : 'Quiet ending'} below {decibels(limit).replace('.0', '')}
        {quiet ? ': quiet now' : ''}
      </p>
    </li>
  )
}

/** The scale's marks under the live meter (dB, full scale). */
const MARKS = [-48, -36, -24, -12, -6, 0]

/** What goes out now, live, each animation frame: a bar for each channel's level (RMS), falling
 * as a meter's needle does, and a line at its peak, held a moment. Nothing where it can't be
 * heard (Safari, casting, before anything has played here). */
function OutputMeter() {
  const [shown, setShown] = useState<{ rms: number; peak: Held }[] | null>(null)
  useEffect(() => {
    let frame = 0
    let last = performance.now()
    let state: { rms: number; peak: Held }[] | null = null
    const tick = (at: number) => {
      const ms = Math.max(0, at - last)
      last = at
      const now = outputLevels()
      state = now
        ? now.map((l, i) => {
            const before = state?.[i]
            return {
              rms: before ? fallTo(before.rms, l.rms, ms) : l.rms,
              peak: before ? hold(before.peak, l.peak, at, ms) : { db: l.peak, since: at },
            }
          })
        : null
      setShown(state)
      frame = requestAnimationFrame(tick)
    }
    frame = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(frame)
  }, [])
  if (!shown) return null
  const peak = Math.max(...shown.map((c) => c.peak.db))
  const rms = Math.max(...shown.map((c) => c.rms))
  const said = (db: number) => (db <= METER_LOW_DB ? '−∞ dB' : decibels(db))
  return (
    <section aria-label="Output" className="mb-4">
      <h3 className="mb-1.5 flex items-baseline justify-between gap-2 text-xs text-muted">
        <Help text="What goes out now, live: after the fades, levelling, equaliser, and limiter, against full scale (0 dB is the loudest a file can be). The bar is the level (RMS); the line is the peak, held a moment.">
          Output
        </Help>
        <span className="tabular-nums">
          Peak <span className={peak >= -1 ? 'text-danger' : 'text-text'}>{said(peak)}</span> · RMS {said(rms)}
        </span>
      </h3>
      <div className="space-y-1">
        {shown.map((c, i) => (
          <div key={i} className="flex items-center gap-2">
            <span className="w-2.5 text-[10px] text-muted">{i === 0 ? 'L' : 'R'}</span>
            <div
              role="meter"
              aria-label={i === 0 ? 'Output, left' : 'Output, right'}
              aria-valuemin={METER_LOW_DB}
              aria-valuemax={0}
              aria-valuenow={Math.round(Math.max(METER_LOW_DB, c.rms))}
              aria-valuetext={`${said(c.rms)}, peak ${said(c.peak.db)}`}
              className="relative h-2 flex-1 overflow-hidden rounded-full bg-surface-2"
            >
              <div className="h-full rounded-full bg-accent" style={{ width: `${along(c.rms) * 100}%` }} />
              {c.peak.db > METER_LOW_DB && (
                <span
                  aria-hidden
                  className={`absolute inset-y-0 w-0.5 ${c.peak.db >= -1 ? 'bg-danger' : c.peak.db >= -6 ? 'bg-warn' : 'bg-text'}`}
                  style={{ left: `calc(${along(c.peak.db) * 100}% - 2px)` }}
                />
              )}
            </div>
          </div>
        ))}
      </div>
      <div aria-hidden className="relative ml-[18px] mt-1 h-3 text-[10px] tabular-nums text-muted">
        {MARKS.map((db) => (
          <span
            key={db}
            className={`absolute ${db === 0 ? '-translate-x-full' : '-translate-x-1/2'}`}
            style={{ left: `${along(db) * 100}%` }}
          >
            {db === 0 ? '0' : `−${-db}`}
          </span>
        ))}
      </div>
    </section>
  )
}

const title = (item: QueueItem) => [item.artist, item.title].filter(Boolean).join(' · ')
const clock = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`

/** The next fade: when the next track starts, and what it's timed by (or why there's none). */
function NextFade({ outlook: o }: { outlook: FadeOutlook }) {
  return (
    <section aria-label="Next track" className="mt-4 border-t border-border pt-3 text-xs">
      <h3 className="mb-1 font-medium text-text">Next track</h3>
      {o.next && <p className="truncate text-sm">{named(o.next)}</p>}
      {o.plan ? (
        <dl className="mt-1 grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 text-muted tabular-nums">
          <dt>Starts</dt>
          <dd>
            {o.startsIn !== null && o.startsIn > 0 ? `in ${clock(o.startsIn)}, ` : ''}
            {secs(o.plan.start)} before the end
          </dd>
          <dt>Quiet ending</dt>
          <dd>{o.tail !== null ? secs(o.tail) : 'not measured'}</dd>
          <dt>Quiet intro</dt>
          <dd>{o.intro !== null ? secs(o.intro) : 'not measured'}</dd>
          {o.plan.cut && (
            <>
              <dt>Long ending</dt>
              <dd>
                fades out over {secs(o.plan.cut.seconds)}, {secs(o.plan.cut.after)} after the next starts
              </dd>
            </>
          )}
        </dl>
      ) : (
        <p className="mt-1 text-muted">{o.why}</p>
      )}
    </section>
  )
}

/** Why the DJs picked what they picked (the server's DJ log, dev mode only), asked again every
 * few seconds while the log is open. */
function useDjLog(open: boolean): LogLine[] {
  const { data } = useQuery({
    queryKey: ['dev-dj-log'],
    queryFn: async () => {
      const r = await fetch(new Request(new URL('/api/dev/dj-log', window.location.origin), { credentials: 'same-origin' }))
      return r.ok ? ((await r.json()) as LogLine[]) : []
    },
    enabled: open,
    refetchInterval: open ? 3000 : false,
    retry: false,
  })
  return data ?? []
}

/** What the player did and why, and the DJs' picks and why, newest first; copied whole for a
 * bug report. */
function PlayerLog() {
  const [open, setOpen] = useState(false)
  const [mine, setMine] = useState<readonly LogLine[]>(() => [...playerLog()])
  const [copied, setCopied] = useState(false)
  useEffect(() => watchLog(() => setMine([...playerLog()])), [])
  const djs = useDjLog(open)
  const lines = useMemo(() => [...mine, ...djs].sort((a, b) => a.at - b.at), [mine, djs])
  return (
    <section aria-label="Player log" className="mt-4 border-t border-border pt-2 text-xs">
      <div className="flex items-center justify-between gap-2">
        <Button size="sm" variant="ghost" aria-expanded={open} onClick={() => setOpen(!open)} className="-ml-3">
          <FoldChevron open={open} />
          Log
        </Button>
        {open && lines.length > 0 && (
          <Button
            size="sm"
            variant="ghost"
            onClick={() =>
              void navigator.clipboard?.writeText(logText(lines)).then(() => {
                setCopied(true)
                setTimeout(() => setCopied(false), 2000)
              })
            }
          >
            {copied ? 'Copied' : 'Copy'}
          </Button>
        )}
      </div>
      {open &&
        (lines.length === 0 ? (
          <p className="text-muted">Nothing yet.</p>
        ) : (
          <ol className="mt-1 space-y-1 text-muted">
            {[...lines]
              .reverse()
              .slice(0, 50)
              .map((l, k) => (
                <li key={`${l.at}-${k}`} className="flex gap-2">
                  <span className="shrink-0 tabular-nums">{timeOfDay(l.at)}</span>
                  <span className="min-w-0 break-words text-text">{l.text}</span>
                </li>
              ))}
          </ol>
        ))}
    </section>
  )
}
