import { useEffect, useMemo } from 'react'
import type { GameMode } from '../api/game'
import type { ChoiceState, QuizQuestion } from '../api/quiz'
import type { Direction, SixDegreesEnd, SixDegreesRound } from '../api/sixDegrees'
import { useCast } from './cast'
import { castGame } from './castGame'
import { setTvGame, useTvWindowOpen } from './tv'

/**
 * A game on the TV: what the game shows, as a plain object the TV window and a Chromecast draw
 * big (and, later, the iPhone's TV screen). Only what the player may see goes in it:
 * a quiz answer once it's answered, Six degrees' shortest way once the round's over, Guess the
 * intro's artist and answer once the round shows them. While it's on a TV, the game's own
 * window becomes the remote (the choices, or the guess box, only).
 */

/** A countdown: when it started (Date.now(), the same in every window) and how long it is. */
export type TvClock = { startedAt: number; seconds: number }

/** Taking turns: the players, their scores so far, whose turn it is, and whether they've said
 * they're ready (until then, the TV shows whose turn it is, and the scores). */
export type TvParty = { players: string[]; scores: number[]; turn: string; ready: boolean }

export type TvQuiz = {
  game: 'quiz'
  libraryId: number
  /** 1 to `of`. */
  number: number
  of: number
  level: string
  score: number
  question: QuizQuestion
  choices: ChoiceState[]
  verdict: { text: string; tone: 'ok' | 'danger' | 'muted' } | null
  clock: TvClock | null
  /** The score at the end: right or wrong, each question. */
  over: { score: number; right: boolean[] } | null
  party: TvParty | null
}

export type TvDegrees = {
  game: 'six-degrees'
  libraryId: number
  /** 1 to `of`. */
  number: number
  of: number
  score: number
  round: SixDegreesRound
  direction: Direction
  end: SixDegreesEnd | null
  clock: TvClock | null
  /** The score at the end: reached or not, each round. */
  over: { score: number; reached: boolean[] } | null
  party: TvParty | null
}

/** Guess the intro: the card, big. Rounds go on until the player leaves, so it never ends. */
export type TvIntro = {
  game: 'intro'
  libraryId: number
  /** What's guessed: the track, the album it's from, or the artist (a round picture). */
  mode: GameMode
  score: number
  streak: number
  /** The card's picture: blurred while the round runs, clearer as the clock runs down. */
  thumb: string | null
  /** loading: the track's on its way, and the clock hasn't started. */
  phase: 'loading' | 'playing' | 'won' | 'lost'
  clock: TvClock | null
  /** The artist (and album and year), once the round shows it. */
  details: string | null
  /** Album and artist modes: the track playing, late in the round. */
  song: string | null
  /** The answer, once the round's over. */
  title: string | null
  /** What the last guess got. */
  feedback: { tone: 'good' | 'bad'; text: string } | null
  /** How the round ended ("Correct! +12"). */
  result: string | null
}

export type TvGame = TvQuiz | TvDegrees | TvIntro

/** A countdown started at `shownAt` (performance.now(), which is this window's own) as a time
 * any window can count from. */
export function clockFrom(shownAt: number, seconds: number, now = performance.now(), wall = Date.now()): TvClock {
  return { startedAt: wall - (now - shownAt), seconds }
}

/** A countdown's TV clock, the same object for as long as it runs. */
export function useTvClock(shownAt: number, seconds: number): TvClock {
  return useMemo(() => clockFrom(shownAt, seconds), [shownAt, seconds])
}

/** Seconds gone on a TV clock. */
export function clockElapsed(clock: TvClock, wall = Date.now()): number {
  return Math.max(0, (wall - clock.startedAt) / 1000)
}

/** Show this game on the TV while the game's open (null: nothing to show yet). */
export function useTvGame(view: TvGame | null) {
  useEffect(() => {
    setTvGame(view)
    void castGame(view)
  })
  useEffect(
    () => () => {
      setTvGame(null)
      void castGame(null)
    },
    [],
  )
}

/** Whether a TV shows the game (the TV window, or a Chromecast that shows games), so this
 * window is the remote. */
export function useGameOnTv(): boolean {
  const cast = useCast()
  return useTvWindowOpen() || (cast.connected && cast.games)
}
