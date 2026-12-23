import { useCallback, useEffect, useRef, useState } from 'react'
import { errorMessage } from '../api/client'
import { imageUrl } from '../api/library'
import {
  DIRECTION_WORDS,
  MUSIC,
  MUSIC_KEY,
  endHeadline,
  useSixDegreesStep,
  type Direction,
  type SixDegrees,
  type SixDegreesArtist,
  type SixDegreesEnd,
  type SixDegreesRound,
  type SixDegreesStep,
} from '../api/sixDegrees'
import { turnOf } from '../api/parties'
import { playGameSample, stopGameSample } from '../player/castGame'
import { formatCount } from '../format'
import { useGameOnTv, useTvClock, useTvGame } from '../player/tvGame'
import { useStoredChoice } from '../storedChoice'
import { RoundClock } from './IntroGame'
import { iconButton } from './looks'
import { Tooltip } from './Tooltip'
import { Handover, PartyOver } from './Turns'
import { TvWindowButton } from './TvWindowButton'
import { Button, Notice, UndoIcon } from './ui'

/** The panel's colour after a click: nearer the goal, no nearer, or further away. */
const DIRECTION_LOOKS: Record<NonNullable<Direction> | 'none', string> = {
  closer: 'border-ok/60 bg-ok/10',
  same: 'border-warn/60 bg-warn/10',
  further: 'border-danger/60 bg-danger/10',
  none: 'border-border bg-surface',
}
const DIRECTION_TEXT: Record<NonNullable<Direction>, string> = { closer: 'text-ok', same: 'text-warn', further: 'text-danger' }

/**
 * A game of Six degrees: get from one artist to another through what each sounds like.
 * Each click goes to one of the reached artist's Sounds like; the panel's colour says
 * whether it brought the goal nearer. Each click has its own countdown (out of time counts
 * as a click). A backsy goes back one artist: free, but the level gives each round only so
 * many. The server picks each step's few choices (one always nearer the goal), keeps the
 * shortest ways, and shows one when the round ends. On a TV (the TV window),
 * the round shows there and this is the remote: the artists' names only. Taking turns, each
 * round is one player's: before it, the game says whose turn it is and waits for Ready.
 */
export function SixDegreesGame({
  libraryId,
  game,
  onAgain,
  onClose,
}: {
  libraryId: number
  game: SixDegrees
  onAgain: () => void
  onClose: () => void
}) {
  const [round, setRound] = useState<SixDegreesRound>(game.round)
  const [direction, setDirection] = useState<Direction>(null)
  const [ended, setEnded] = useState<SixDegreesStep | null>(null) // the round's end shows
  const [ends, setEnds] = useState<SixDegreesEnd[]>([])
  const [over, setOver] = useState(false) // the score shows
  const [score, setScore] = useState(0)
  const [shownAt, setShownAt] = useState(() => performance.now())
  const [now, setNow] = useState(() => performance.now())
  const [music, setMusic] = useStoredChoice(MUSIC_KEY, MUSIC, 'on')
  const step = useSixDegreesStep()
  const limit = game.seconds * 1000
  const players = game.players?.length ? game.players : null
  const [ready, setReady] = useState(!players)
  const [scores, setScores] = useState<number[]>(() => players?.map(() => 0) ?? [])
  const turn = turnOf(players, round.number)
  const waiting = ended === null && !over && !step.isPending && ready
  const remote = useGameOnTv()
  const clock = useTvClock(shownAt, game.seconds)
  useTvGame({
    game: 'six-degrees',
    libraryId,
    number: round.number + 1,
    of: game.rounds,
    score,
    round,
    direction,
    end: ended?.end ?? null,
    clock: ended === null && !over ? clock : null,
    over: over ? { score, reached: ends.map((e) => e.outcome === 'reached') } : null,
    party: players && turn ? { players, scores, turn, ready } : null,
  })

  const restartClock = () => {
    const at = performance.now()
    setShownAt(at)
    setNow(at)
  }

  const hear = useCallback(
    (artist: SixDegreesArtist) => {
      if (music === 'on') void playGameSample(libraryId, 'artist', artist.key)
    },
    [libraryId, music],
  )

  const took = (out: SixDegreesStep) => {
    setRound(out.round)
    setDirection(out.direction)
    setScore(out.score)
    if (out.scores) setScores(out.scores)
    if (out.end) {
      setEnded(out)
      setEnds((done) => [...done, out.end!])
    }
    restartClock()
  }

  const click = useCallback(
    (artist: SixDegreesArtist | null) => {
      if (!waiting) return
      if (artist) hear(artist) // (straight from the tap: browsers let that play)
      const ms = Math.min(limit, Math.round(performance.now() - shownAt))
      step.mutate({ game: game.id, kind: 'move', round: round.number, artist: artist?.key ?? null, ms }, { onSuccess: took })
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps -- took only sets state
    [game.id, hear, limit, round.number, shownAt, step, waiting],
  )

  const undo = () => step.mutate({ game: game.id, kind: 'undo', round: round.number }, { onSuccess: took })
  const giveUp = () => step.mutate({ game: game.id, kind: 'give-up', round: round.number }, { onSuccess: took })

  // Taking turns: the next player has the screen, and the clock starts.
  const begin = () => {
    setReady(true)
    restartClock()
  }
  useEffect(() => {
    if (ready || over) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== 'Enter' || e.target instanceof HTMLInputElement) return
      setReady(true)
      const at = performance.now()
      setShownAt(at)
      setNow(at)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [over, ready])

  // The start's music as a round begins (the first after Start or Ready, the rest after Next).
  const heardStart = useRef<number | null>(null)
  useEffect(() => {
    if (heardStart.current === round.number || ended || over || !ready) return
    heardStart.current = round.number
    hear(round.start)
  }, [ended, hear, over, ready, round.number, round.start])

  // Music off stops it; leaving the game too.
  useEffect(() => {
    if (music === 'off') stopGameSample()
  }, [music])
  useEffect(() => () => stopGameSample(), [])

  // The countdown: out of time is a click too.
  useEffect(() => {
    if (!waiting) return
    const tick = setInterval(() => {
      const at = performance.now()
      if (at - shownAt >= limit) click(null)
      else setNow(at)
    }, 100)
    return () => clearInterval(tick)
  }, [click, limit, shownAt, waiting])

  const next = () => {
    if (!ended) return
    if (ended.finished || !ended.next) {
      setOver(true)
      stopGameSample()
      return
    }
    setRound(ended.next)
    setDirection(null)
    setEnded(null)
    setReady(!players)
    restartClock()
  }

  if (over && players) return <PartyOver title="Six degrees" players={players} scores={scores} onAgain={onAgain} onClose={onClose} />

  if (over) {
    const reached = ends.filter((e) => e.outcome === 'reached').length
    return (
      <section aria-label="Your score" className="mx-auto max-w-xl space-y-6 text-center">
        <p className="text-sm uppercase tracking-wider text-muted">Six degrees</p>
        <p className="font-display text-6xl font-bold tabular-nums">{formatCount(score)}</p>
        <p className="text-lg">
          {reached} of {game.rounds} reached
        </p>
        <ol className="flex justify-center gap-1.5" aria-label="Each round">
          {ends.map((e, i) => (
            <li
              key={i}
              className={`size-3 rounded-full ${e.outcome === 'reached' ? 'bg-ok' : 'bg-danger'}`}
              aria-label={`Round ${i + 1}: ${e.outcome === 'reached' ? `${e.clicks} clicks, ${e.points?.total ?? 0} points` : 'not reached'}`}
            />
          ))}
        </ol>
        <div className="flex justify-center gap-3">
          <Button variant="primary" onClick={onAgain}>
            Play again
          </Button>
          <Button onClick={onClose}>Back to Games</Button>
        </div>
      </section>
    )
  }

  const backsiesLeft = Math.max(0, game.backsies - round.undos)
  const elapsed = waiting ? (now - shownAt) / 1000 : 0
  const at = round.path[round.path.length - 1]
  return (
    <section aria-label={`Round ${round.number + 1} of ${game.rounds}`} className="mx-auto max-w-4xl space-y-5">
      <div className="flex items-center justify-between gap-3 text-sm text-muted">
        <span className="tabular-nums">
          Round {round.number + 1} of {game.rounds}
          {turn ? (
            <>
              {' '}
              · <span className="font-semibold text-text">{turn}</span>&rsquo;s turn
            </>
          ) : null}{' '}
          · {round.clicks} {round.clicks === 1 ? 'click' : 'clicks'}
        </span>
        <span className="ml-auto tabular-nums">
          <span className="font-semibold text-text">{formatCount(players ? scores[round.number % players.length] : score)}</span> points
        </span>
        <TvWindowButton game />
      </div>
      {!ready && turn && players ? (
        <Handover name={turn} players={players} scores={scores} first={round.number === 0} onReady={begin} />
      ) : (
        <>
          {ended ? <div className="h-6" /> : <RoundClock elapsed={elapsed} length={game.seconds} loading={false} />}
          {remote ? (
            <p className="flex items-center justify-center gap-2 text-center font-display text-lg font-bold">
              <span className="min-w-0 truncate">{round.start.title}</span>
              <ArrowIcon />
              <span className="min-w-0 truncate">{round.goal.title}</span>
            </p>
          ) : (
            <div className="flex items-center justify-center gap-3 sm:gap-6">
              <End libraryId={libraryId} artist={round.start} label="From" />
              <ArrowIcon />
              <End libraryId={libraryId} artist={round.goal} label="To" />
            </div>
          )}
          <Trail path={round.path} />
          {ended?.end ? (
            <RoundEnd end={ended.end} path={round.path} last={ended.finished || !ended.next} onNext={next} />
          ) : (
            <div
              className={`space-y-3 rounded-2xl border-2 p-3 transition-colors duration-500 sm:p-4 ${DIRECTION_LOOKS[direction ?? 'none']}`}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="font-display text-lg font-semibold">
                  Sounds like <span className="text-accent">{at.title}</span>
                </h2>
                <p className={`text-sm font-semibold ${direction ? DIRECTION_TEXT[direction] : 'text-muted'}`} aria-live="polite">
                  {direction ? DIRECTION_WORDS[direction] : round.clicks === 0 ? 'Pick where to go first' : ''}
                </p>
              </div>
              <ul className={`grid gap-2 ${round.choices.length === 4 ? 'grid-cols-2' : 'grid-cols-2 sm:grid-cols-3'}`}>
                {round.choices.map((artist) => (
                  <li key={artist.key}>
                    <Choice
                      libraryId={libraryId}
                      artist={artist}
                      goal={artist.key === round.goal.key}
                      big={remote}
                      disabled={!waiting}
                      onChoose={() => click(artist)}
                    />
                  </li>
                ))}
              </ul>
              {round.choices.length === 0 && <p className="text-sm text-muted">Nothing sounds like them here. Go back, or give up.</p>}
            </div>
          )}
          {!ended && (
            <div className="flex min-h-10 items-center justify-center gap-2" aria-live="polite">
              {step.isError && <Notice tone="error">{errorMessage(step.error)}</Notice>}
              <Tooltip
                content={
                  backsiesLeft > 0
                    ? `Back to the artist before: ${backsiesLeft} ${backsiesLeft === 1 ? 'backsy' : 'backsies'} left this round`
                    : 'No backsies left this round'
                }
              >
                <button
                  type="button"
                  className={`${iconButton} relative`}
                  aria-label={`Go back (${backsiesLeft} left)`}
                  disabled={round.path.length < 2 || backsiesLeft === 0 || step.isPending}
                  onClick={undo}
                >
                  <UndoIcon className="size-5" />
                  <span
                    className="absolute -right-0.5 -top-0.5 flex size-4 items-center justify-center rounded-full bg-accent text-[10px] font-bold text-bg tabular-nums"
                    aria-hidden
                  >
                    {backsiesLeft}
                  </span>
                </button>
              </Tooltip>
              <Tooltip content={music === 'on' ? 'Their music: on' : 'Their music: off'}>
                <button
                  type="button"
                  className={iconButton}
                  aria-label="Their music"
                  aria-pressed={music === 'on'}
                  onClick={() => setMusic(music === 'on' ? 'off' : 'on')}
                >
                  <SpeakerIcon off={music === 'off'} />
                </button>
              </Tooltip>
              <Tooltip content="Give up, and see the shortest way">
                <button type="button" className={iconButton} aria-label="Give up" disabled={step.isPending} onClick={giveUp}>
                  <FlagIcon />
                </button>
              </Tooltip>
            </div>
          )}
        </>
      )}
    </section>
  )
}

function artistPicture(libraryId: number, artist: SixDegreesArtist, size: number) {
  return imageUrl(libraryId, artist.thumb, size)
}

/** The round's start or goal: a picture and the name. */
function End({ libraryId, artist, label }: { libraryId: number; artist: SixDegreesArtist; label: string }) {
  const picture = artistPicture(libraryId, artist, 256)
  return (
    <div className="flex min-w-0 flex-1 flex-col items-center gap-2 text-center sm:max-w-56">
      <span className="text-xs uppercase tracking-wider text-muted">{label}</span>
      <span className="pop-art flex size-20 items-center justify-center overflow-hidden rounded-full bg-surface-2 shadow-lg sm:size-28">
        {picture ? (
          <img src={picture} alt="" className="size-full object-cover" />
        ) : (
          <span className="font-display text-3xl font-semibold text-muted">{artist.title.slice(0, 1).toUpperCase()}</span>
        )}
      </span>
      <span className="max-w-full truncate font-display text-lg font-bold">{artist.title}</span>
    </div>
  )
}

/** The way so far, from the start to the artist reached. */
function Trail({ path }: { path: SixDegreesArtist[] }) {
  if (path.length < 2) return null
  return (
    <ol className="flex flex-wrap items-center justify-center gap-x-1.5 gap-y-1 text-sm" aria-label="Your way so far">
      {path.map((artist, i) => (
        <li key={`${i}-${artist.key}`} className="flex items-center gap-1.5">
          {i > 0 && (
            <span className="text-muted" aria-hidden>
              ›
            </span>
          )}
          <span className={i === path.length - 1 ? 'font-semibold' : 'text-muted'}>{artist.title}</span>
        </li>
      ))}
    </ol>
  )
}

function Choice({
  libraryId,
  artist,
  goal,
  big = false,
  disabled,
  onChoose,
}: {
  libraryId: number
  artist: SixDegreesArtist
  goal: boolean
  /** On the remote: the name only, bigger. */
  big?: boolean
  disabled: boolean
  onChoose: () => void
}) {
  const picture = artistPicture(libraryId, artist, 128)
  return (
    <button
      type="button"
      onClick={onChoose}
      disabled={disabled}
      className={`flex w-full items-center gap-3 rounded-xl border-2 px-3 text-left transition-colors disabled:cursor-default h-20 ${
        goal ? 'border-accent bg-accent/10' : 'border-border bg-surface hover:border-accent hover:bg-accent/5'
      }`}
    >
      {!big && (
        <span className="flex size-14 shrink-0 items-center justify-center overflow-hidden rounded-full bg-surface-2" aria-hidden>
          {picture ? (
            <img src={picture} alt="" className="size-full object-cover" />
          ) : (
            <span className="font-display text-lg font-semibold text-muted">{artist.title.slice(0, 1).toUpperCase()}</span>
          )}
        </span>
      )}
      <span className={`line-clamp-2 min-w-0 font-semibold leading-tight ${big ? 'text-lg' : 'text-base'}`}>{artist.title}</span>
    </button>
  )
}

/** How the round went: how many clicks, the points, and the shortest way there is. */
function RoundEnd({ end, path, last, onNext }: { end: SixDegreesEnd; path: SixDegreesArtist[]; last: boolean; onNext: () => void }) {
  const reached = end.outcome === 'reached'
  const headline = endHeadline(end)
  const points = end.points
  const same = reached && end.clicks === end.shortest
  return (
    <div className="space-y-4 rounded-2xl border-2 border-border bg-surface p-4 text-center" aria-live="polite">
      <p className={`font-display text-3xl font-bold ${reached ? 'text-ok' : 'text-danger'}`}>{headline}</p>
      <p className="text-muted">
        {reached ? `${end.clicks} ${end.clicks === 1 ? 'click' : 'clicks'}` : `${path[path.length - 1].title} was as far as you got`}
        {same ? ': the shortest way there is' : ''}
      </p>
      {points && (
        <dl className="mx-auto grid max-w-xs grid-cols-[1fr_auto] gap-x-6 gap-y-1 text-left text-sm">
          <dt className="text-muted">For reaching it</dt>
          <dd className="text-right tabular-nums">{points.clicks}</dd>
          {points.shortest > 0 && (
            <>
              <dt className="text-muted">The shortest way</dt>
              <dd className="text-right tabular-nums">{points.shortest}</dd>
            </>
          )}
          <dt className="text-muted">Quick clicks</dt>
          <dd className="text-right tabular-nums">{points.speed}</dd>
          <dt className="font-semibold">Points</dt>
          <dd className="text-right font-semibold tabular-nums">{points.total}</dd>
        </dl>
      )}
      {!same && (
        <div className="space-y-1">
          <p className="text-xs uppercase tracking-wider text-muted">The shortest way: {end.shortest} clicks</p>
          <Trail path={end.way} />
        </div>
      )}
      <Button variant="primary" onClick={onNext}>
        {last ? 'Your score' : 'Next round'}
      </Button>
    </div>
  )
}

function ArrowIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden
      className="size-6 shrink-0 text-muted"
    >
      <path d="M4 12h15M13 6l6 6-6 6" />
    </svg>
  )
}

function SpeakerIcon({ off }: { off: boolean }) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.75}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden
      className="size-5"
    >
      <path d="M11 5 6 9H3v6h3l5 4z" />
      {off ? <path d="m16 9 5 6m0-6-5 6" /> : <path d="M15.5 8.5a5 5 0 0 1 0 7M18.5 5.5a9 9 0 0 1 0 13" />}
    </svg>
  )
}

function FlagIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.75}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden
      className="size-5"
    >
      <path d="M5 21V4M5 4h11l-2 4 2 4H5" />
    </svg>
  )
}
