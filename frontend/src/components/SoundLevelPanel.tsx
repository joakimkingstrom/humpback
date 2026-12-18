import { useQuery } from '@tanstack/react-query'
import { useEffect, useMemo, useState } from 'react'
import { useDevMode, usePlayerSettings, useSetPreferences } from '../api/hooks'
import { useLevels, type QueueItem } from '../api/player'
import { deckLevels, fadeOutlook, setMetering, usePlayer, type DeckLevel, type FadeOutlook } from '../player/engine'
import { clock as timeOfDay, logText, named, playerLog, secs, watchLog, type LogLine } from '../player/devLog'
import { decibels, wholeLevel } from '../player/soundLevel'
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

/** Settings → Play → Between tracks: how loud the tracks playing are now, over the page. Against
 * the track's own loudness (as the quiet ending and intro are set), with the limit that counts
 * where it is, and against full scale. Where the sound can't be heard (Safari), from the
 * loudness analysis instead. */
export function SoundLevelPanel() {
  const settings = usePlayerSettings()
  // (Only in dev mode: see private/dev-mode.md.)
  const on = useDevMode() && settings.sound_level_panel === true
  const save = useSetPreferences()
  const player = usePlayer()
  const [decks, setDecks] = useState<DeckLevel[]>([])
  const [outlook, setOutlook] = useState<FadeOutlook | null>(null)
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
    <section
      aria-label="Sound level"
      className="pop-card fixed bottom-24 right-4 z-30 max-h-[70vh] w-80 overflow-y-auto rounded-2xl border border-border bg-surface/95 p-4 text-sm shadow-lg backdrop-blur max-md:bottom-36"
    >
      <header className="mb-3 flex items-center justify-between gap-2">
        <h2 className="font-medium">
          <Help text="Against the track: how much quieter or louder it is now than the track as a whole, the scale the quiet ending and intro are set on. The line on the bar is where that limit is. Full scale: the loudest a file can be.">
            Sound level
          </Help>
        </h2>
        <button
          type="button"
          aria-label="Hide the sound level"
          onClick={() => save.mutate({ player: { ...settings, sound_level_panel: false } })}
          className="flex size-7 shrink-0 items-center justify-center rounded-full text-lg text-muted hover:bg-surface-2 hover:text-text"
        >
          ×
        </button>
      </header>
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
