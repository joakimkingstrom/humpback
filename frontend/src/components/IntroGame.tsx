import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router'
import { fetchRound, useGameSearch, type GameMode, type GameSearchItem } from '../api/game'
import { ARTIST_BONUS, PENALTY, SHOW_ARTIST, useGameSettings, type Feedback, type GuessResult } from '../game'
import { Artwork } from './library'
import { Button } from './ui'

const WHAT: Record<GameMode, string> = { track: 'the track', album: 'the album it’s from', artist: 'the artist' }

/**
 * Before the first round on a phone: how the game works, and a Start button. (The tap also
 * lets the phone play the music; the first song is prepared while this is read.)
 */
export function GameIntro({
  libraryId,
  mode,
  firstKey,
  onStart,
  onCancel,
}: {
  libraryId: number
  mode: GameMode
  firstKey: number | null
  onStart: () => void
  onCancel: () => void
}) {
  const settings = useGameSettings()
  useEffect(() => {
    if (firstKey !== null) void fetchRound(libraryId, mode, firstKey).catch(() => undefined)
  }, [libraryId, mode, firstKey])
  const seconds = settings.round_seconds
  const guesses = settings.max_guesses
  return (
    <section className="mx-auto max-w-md space-y-4 pop-card rounded-2xl border border-border bg-surface p-5" aria-labelledby="game-intro">
      <h2 id="game-intro" className="font-display text-2xl font-bold">
        <span className="text-accent">♪</span> Guess the intro
      </h2>
      <p className="text-sm">A track from your library starts playing with its card hidden. Name {WHAT[mode]} before the time runs out.</p>
      <ul className="space-y-2 text-sm text-muted">
        <li>
          <span className="font-semibold text-text">Type to guess.</span>{' '}
          {mode === 'track'
            ? 'Choose the artist first to narrow it down to their tracks, or type the title.'
            : mode === 'album'
              ? 'Choose the album from the suggestions.'
              : 'Choose the artist from the suggestions.'}
        </li>
        <li>
          <span className="font-semibold text-text">
            {seconds} seconds, {guesses > 0 ? `${guesses} ${guesses === 1 ? 'guess' : 'guesses'}` : 'any number of guesses'}.
          </span>{' '}
          A wrong guess costs {PENALTY} seconds.
        </li>
        <li>
          <span className="font-semibold text-text">Clues come as the clock runs down:</span> the cover comes into focus
          {mode !== 'artist' && `, and the artist shows after ${Math.round(seconds * SHOW_ARTIST)} seconds`}.
        </li>
        <li>
          <span className="font-semibold text-text">Points:</span> the seconds left when you get it
          {mode !== 'artist' && `, plus ${ARTIST_BONUS} for the right artist`}. Then rate it and swipe on.
        </li>
      </ul>
      <div className="flex items-center gap-2 pt-1">
        <Button variant="primary" size="none" className="flex-1 px-4 py-3 text-base" onClick={onStart}>
          ▶ Start
        </Button>
        <Button variant="ghost" onClick={onCancel}>
          Not now
        </Button>
      </div>
      <p className="text-xs text-muted">
        Round length, guesses, and more:{' '}
        <Link to="/settings/explore/games/intro" className="underline hover:text-text">
          Settings → Games
        </Link>
        .
      </p>
    </section>
  )
}

/** The round's time bar over the card. */
export function RoundClock({ elapsed, length, loading }: { elapsed: number; length: number; loading: boolean }) {
  const left = Math.max(0, length - elapsed)
  return (
    <div className="space-y-1" aria-live="off">
      <div className="h-1.5 overflow-hidden rounded-full bg-surface-2">
        <div
          className={`h-full rounded-full ${!loading && left <= 5 ? 'bg-danger' : 'bg-accent'} ${loading ? 'w-1/4 animate-pulse' : ''}`}
          style={loading ? undefined : { width: `${(left / length) * 100}%` }}
        />
      </div>
      <p className="text-right text-xs tabular-nums text-muted">{loading ? 'Getting the track…' : `${Math.ceil(left)} s`}</p>
    </div>
  )
}

/**
 * The guess field. Artists (and albums, in album mode) are suggested from 2 letters. For
 * songs: pick an artist first and then search their songs, or search songs directly, shown
 * from 5 letters (or 80% of the title for short titles); once the round shows the artist,
 * the search is their songs. Suggestions never show covers (blurred or not, they give the
 * answer away). They close when you tap elsewhere (to see the artwork), and open again when
 * you type or tap the field.
 */
export function GuessBox({
  libraryId,
  mode,
  targetTitle,
  feedback,
  guessesLeft,
  artistFeedback,
  revealedArtist = null,
  onGuess,
  onGiveUp,
}: {
  libraryId: number
  mode: GameMode
  /** Song mode: the card's artist, once the round shows it. */
  revealedArtist?: GameSearchItem | null
  targetTitle: string
  feedback: Feedback
  guessesLeft: number | null
  artistFeedback: boolean
  onGuess: (item: GameSearchItem) => Promise<GuessResult>
  onGiveUp: () => void
}) {
  const [q, setQ] = useState('')
  const [artist, setArtist] = useState<GameSearchItem | null>(null)
  const [open, setOpen] = useState(true)
  const [checking, setChecking] = useState(false)
  const root = useRef<HTMLDivElement>(null)
  const text = q.trim()
  // Once the artist shows, search their songs (once: clearing it searches everything again).
  const narrowed = useRef(false)
  useEffect(() => {
    if (mode !== 'track' || !revealedArtist || narrowed.current) return
    narrowed.current = true
    setArtist((current) => current ?? revealedArtist)
    // eslint-disable-next-line react-hooks/exhaustive-deps -- by the artist, not the object
  }, [mode, revealedArtist?.item_key])
  const songsFrom = Math.max(3, Math.min(5, Math.ceil(targetTitle.length * 0.8)))

  // Close the suggestions on a tap or click anywhere else.
  useEffect(() => {
    if (!open) return
    const onDown = (e: PointerEvent) => {
      if (!root.current?.contains(e.target as Node)) setOpen(false)
    }
    document.addEventListener('pointerdown', onDown)
    return () => document.removeEventListener('pointerdown', onDown)
  }, [open])

  const nameKind: GameMode = mode === 'album' ? 'album' : 'artist'
  // From two letters ("U2"; the server matches the start of names until three).
  const names = useGameSearch(libraryId, nameKind, text, null, text.length >= 2 && !(mode === 'track' && artist))
  const songs = useGameSearch(
    libraryId,
    'track',
    text,
    artist?.item_key ?? null,
    mode === 'track' && (artist !== null || text.length >= songsFrom),
  )

  const pick = async (item: GameSearchItem) => {
    setChecking(true)
    try {
      const result = await onGuess(item)
      if (mode === 'track' && item.kind === 'artist') {
        // Right artist (or no feedback): narrow the search to their songs.
        if (result.artistCorrect || !artistFeedback) setArtist(item)
        setQ('')
      } else if (!result.correct) {
        setQ('')
      }
    } finally {
      setChecking(false)
    }
  }

  const nameResults = mode === 'track' && artist ? [] : text.length >= 2 ? (names.data ?? []) : []
  const songResults = mode === 'track' && (artist !== null || text.length >= songsFrom) ? (songs.data ?? []) : []
  const placeholder =
    mode === 'artist'
      ? 'Which artist is it?'
      : mode === 'album'
        ? 'Which album is it?'
        : artist
          ? `A track by ${artist.title}…`
          : 'Artist or track…'
  // No pictures in the suggestions: a cover (even blurred on the card) gives the answer away.
  const pictures = false

  return (
    <div ref={root} className="relative space-y-1.5">
      {open && (nameResults.length > 0 || songResults.length > 0) && (
        // Opens upwards, over the card: below would be under a phone's keyboard.
        <ul
          className="absolute inset-x-0 bottom-full z-30 mb-2 max-h-64 overflow-y-auto rounded-xl border border-border glass bg-surface p-1 shadow-2xl"
          aria-label="Suggestions"
        >
          {nameResults.map((item) => (
            <GuessRow
              key={`n${item.item_key}`}
              libraryId={libraryId}
              item={item}
              picture={pictures}
              disabled={checking}
              onPick={pick}
              hint={mode === 'track' ? 'tracks →' : undefined}
            />
          ))}
          {songResults.map((item) => (
            <GuessRow key={`s${item.item_key}`} libraryId={libraryId} item={item} picture={pictures} disabled={checking} onPick={pick} />
          ))}
        </ul>
      )}
      {/* Full width on its own row (comfortable to tap); the artist picked and "Give up"
          sit underneath. */}
      <input
        type="search"
        value={q}
        onChange={(e) => {
          setQ(e.target.value)
          setOpen(true)
        }}
        onFocus={() => setOpen(true)}
        placeholder={placeholder}
        aria-label="Your guess"
        autoComplete="off"
        autoCorrect="off"
        autoCapitalize="off"
        spellCheck={false}
        enterKeyHint="search"
        className={`w-full rounded-lg border bg-surface-2 px-3 py-2.5 text-sm ${feedback?.tone === 'bad' ? 'border-danger' : 'border-border'}`}
      />
      <p role="status" className={`text-xs ${feedback ? (feedback.tone === 'good' ? 'text-ok' : 'text-danger') : 'text-muted'}`}>
        {feedback?.text ??
          (mode === 'track' && !artist && text.length >= 2 && text.length < songsFrom
            ? 'Choose the artist, or type more of the track’s title.'
            : '\u00a0')}
      </p>
      <div className="flex items-center gap-2 text-xs">
        {artist && (
          <button
            type="button"
            onClick={() => setArtist(null)}
            aria-label={`Clear ${artist.title}`}
            className="flex min-w-0 items-center gap-1 truncate rounded-full bg-accent/15 px-2.5 py-1 font-medium text-accent"
          >
            {artist.title} ✕
          </button>
        )}
        {guessesLeft !== null && (
          <span className="text-muted tabular-nums">
            {guessesLeft} {guessesLeft === 1 ? 'guess' : 'guesses'} left
          </span>
        )}
        <button
          type="button"
          onClick={onGiveUp}
          className="ml-auto shrink-0 rounded-lg px-3 py-1.5 font-medium text-muted hover:bg-surface-2 hover:text-text"
        >
          Give up
        </button>
      </div>
    </div>
  )
}

function GuessRow({
  libraryId,
  item,
  picture,
  disabled,
  onPick,
  hint,
}: {
  libraryId: number
  item: GameSearchItem
  picture: boolean
  disabled: boolean
  onPick: (item: GameSearchItem) => void
  hint?: string
}) {
  return (
    <li>
      <button
        type="button"
        disabled={disabled}
        onClick={() => onPick(item)}
        className="flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left hover:bg-surface-2 disabled:opacity-50"
      >
        {picture && (
          <Artwork
            libraryId={libraryId}
            path={item.thumb}
            title={item.title}
            size={64}
            round={item.kind === 'artist'}
            className="size-8 shrink-0 text-xs"
          />
        )}
        <span className="min-w-0 flex-1">
          <span className="block truncate text-sm">{item.title}</span>
          {item.subtitle && <span className="block truncate text-xs text-muted">{item.subtitle}</span>}
        </span>
        {hint && <span className="text-xs text-muted">{hint}</span>}
      </button>
    </li>
  )
}
