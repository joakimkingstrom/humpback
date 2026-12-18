import { useEffect, useState } from 'react'
import { useDevMode, usePlayerSettings, useSetPreferences } from '../api/hooks'
import { useLevels, type QueueItem } from '../api/player'
import { deckLevels, setMetering, usePlayer, type DeckLevel } from '../player/engine'
import { decibels, wholeLevel } from '../player/soundLevel'
import { Help } from './ui'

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
  useEffect(() => {
    if (!on) return
    setMetering(true)
    const t = setInterval(() => setDecks(deckLevels()), EVERY_MS)
    return () => clearInterval(t)
  }, [on])
  if (!on) return null
  const heard = decks.some((d) => d.db !== null)
  return (
    <section
      aria-label="Sound level"
      className="pop-card fixed bottom-24 right-4 z-30 w-72 rounded-2xl border border-border bg-surface/95 p-4 text-sm shadow-lg backdrop-blur max-md:bottom-36"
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
