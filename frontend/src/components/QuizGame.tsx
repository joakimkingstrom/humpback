import { useCallback, useEffect, useState } from 'react'
import { errorMessage } from '../api/client'
import { playClip, stopAudio, useAudio, type Preview } from '../audio'
import { CoverMask } from './CoverMask'
import { imageUrl } from '../api/library'
import {
  MOVE_ON,
  MOVE_ON_KEY,
  SQUARE,
  choiceStates,
  levelName,
  questionSound,
  useAnswerQuiz,
  verdict,
  type ChoiceState,
  type CoverMaskOf,
  type Quiz,
  type QuizAnswer,
  type QuizChoice,
  type QuizQuestion,
} from '../api/quiz'
import { turnOf } from '../api/parties'
import { formatCount } from '../format'
import { countryFlag, countryName } from '../places'
import { useGameOnTv, useTvClock, useTvGame } from '../player/tvGame'
import { RoundClock } from './IntroGame'
import { useStoredChoice } from '../storedChoice'
import { Tooltip } from './Tooltip'
import { Handover, PartyOver } from './Turns'
import { TvWindowButton } from './TvWindowButton'
import { Button, Notice, Spinner } from './ui'

/** Moving on by itself (a choice on the Games page): how long the answer shows first (ms). */
const REVEAL_MS = 2200
/** An album cover's blur as the question starts (px): clear by the last tenth of the time. */
const COVER_BLUR = 28
const CLEAR_BY = 0.9
/** The question's picture: as big as the window's height leaves room for, from 9rem to 28rem
 * (the rest needs about 33rem; on a phone, with the choices one under another, 40rem). */
const PICTURE_SIZE = 'size-[clamp(9rem,calc(100dvh-40rem),28rem)] sm:size-[clamp(9rem,calc(100dvh-33rem),28rem)]'

/**
 * A game of the quiz: one question at a time with its countdown, the right answer shown
 * after each (from the server, which keeps them; a skip shows it too), and the score at the
 * end. Next moves on (or it moves on by itself, if chosen). An adaptive game's questions come
 * one at a time, each with the answer before it. On a TV (the TV window), the question shows
 * there and this is the remote: the choices only. Taking turns, each question is one player's:
 * before it, the game says whose turn it is and waits for Ready.
 */
export function QuizGame({
  libraryId,
  quiz,
  onAgain,
  onClose,
}: {
  libraryId: number
  quiz: Quiz
  onAgain: () => void
  onClose: () => void
}) {
  const [index, setIndex] = useState(0)
  const [chosen, setChosen] = useState<number | null | undefined>(undefined) // undefined: not yet; null: skipped or out of time
  const [skipped, setSkipped] = useState(false)
  const [over, setOver] = useState(false) // the score shows
  const [moveOn] = useStoredChoice(MOVE_ON_KEY, MOVE_ON, 'off')
  const [result, setResult] = useState<QuizAnswer | null>(null)
  const [results, setResults] = useState<QuizAnswer[]>([])
  const [questions, setQuestions] = useState<QuizQuestion[]>(quiz.questions)
  const [shownAt, setShownAt] = useState(() => performance.now())
  const [now, setNow] = useState(() => performance.now())
  const answer = useAnswerQuiz()
  const limit = quiz.seconds * 1000
  const question = questions[index]
  const finished = over
  const players = quiz.players?.length ? quiz.players : null
  const [ready, setReady] = useState(!players)
  const turn = turnOf(players, index)
  const scores = results.at(-1)?.scores ?? players?.map(() => 0) ?? []
  // A question with a sound waits for it: the clock starts as it does (or when it can't).
  const [heard, setHeard] = useState<number | null>(null)
  const sound = question.sound ? questionSound(quiz.id, index) : null
  const loading = sound !== null && heard !== index && chosen === undefined && !over && ready
  const waiting = chosen === undefined && !over && ready && !loading
  const audio = useAudio()
  const remote = useGameOnTv()
  const states = choiceStates(question.choices.length, chosen, result)
  const said = result ? verdict(result, chosen, skipped) : null
  const doneScore = results.at(-1)?.score ?? 0
  const clock = useTvClock(shownAt, quiz.seconds)
  useTvGame({
    game: 'quiz',
    libraryId,
    number: index + 1,
    of: quiz.count,
    level: levelName(quiz.level),
    score: doneScore,
    question,
    choices: states,
    verdict: said,
    clock: waiting ? clock : null,
    over: over ? { score: doneScore, right: results.map((r) => r.correct) } : null,
    party: players && turn ? { players, scores, turn, ready } : null,
  })

  const playSound = useCallback((url: string) => playClip(url, { url, start_ms: 0 } as Preview), [])
  useEffect(() => {
    if (!loading || !sound) return
    let left = false
    const go = () => {
      if (left) return
      const at = performance.now()
      setShownAt(at)
      setNow(at)
      setHeard(index)
    }
    playSound(sound).then(go, go)
    return () => {
      left = true
    }
  }, [index, loading, playSound, sound])
  // It stops once answered, and when the game's left.
  useEffect(() => {
    if (chosen !== undefined && sound) stopAudio()
  }, [chosen, sound])
  useEffect(() => stopAudio, [])
  // The next ones are made ahead (the first time takes the server a few seconds).
  useEffect(() => {
    questions.forEach((q, i) => {
      if (q.sound && i > index) void fetch(questionSound(quiz.id, i)).catch(() => undefined)
    })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [questions])

  // Covers without their words hidden are fetched ahead, to be there as it's answered.
  useEffect(() => {
    const ahead = (path: string | null | undefined, size: number) => {
      const url = imageUrl(libraryId, path, size)
      if (url) new Image().src = url
    }
    ahead(question.whole, 600)
    question.choices.forEach((c) => ahead(c.whole, 400))
  }, [libraryId, question])

  // Taking turns: the next player has the screen, and the clock starts.
  const begin = useCallback(() => {
    setReady(true)
    const at = performance.now()
    setShownAt(at)
    setNow(at)
  }, [])

  const send = useCallback(
    (choice: number | null, skip = false) => {
      if (chosen !== undefined) return
      const ms = Math.min(limit, Math.round(performance.now() - shownAt))
      setChosen(choice)
      setSkipped(skip)
      answer.mutate(
        { game: quiz.id, question: index, choice, ms },
        {
          onSuccess: (out) => {
            setResult(out)
            setResults((done) => [...done, out])
            const following = out.next
            if (following) setQuestions((asked) => [...asked, following])
          },
        },
      )
    },
    [answer, chosen, index, limit, quiz.id, shownAt],
  )

  // The countdown: out of time is an answer too.
  useEffect(() => {
    if (!waiting) return
    const tick = setInterval(() => {
      const at = performance.now()
      if (at - shownAt >= limit) send(null)
      else setNow(at)
    }, 100)
    return () => clearInterval(tick)
  }, [limit, send, shownAt, waiting])

  const next = useCallback(() => {
    if (!result) return
    if (result.finished) {
      setOver(true)
      return
    }
    setIndex((i) => i + 1)
    setChosen(undefined)
    setSkipped(false)
    setResult(null)
    setReady(!players)
    const at = performance.now()
    setShownAt(at)
    setNow(at)
  }, [players, result])

  // Moving on by itself: after the answer shows a moment, on to the next question.
  useEffect(() => {
    if (!result || moveOn !== 'on') return
    const later = setTimeout(next, REVEAL_MS)
    return () => clearTimeout(later)
  }, [moveOn, next, result])

  // Keys 1 to 4 choose.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLInputElement || e.metaKey || e.ctrlKey || e.altKey) return
      const n = Number(e.key)
      if (waiting && n >= 1 && n <= question.choices.length) send(n - 1)
      else if (waiting && e.key.toLowerCase() === 's') send(null, true)
      else if (e.key === 'Enter' && result) next()
      else if (e.key === 'Enter' && !ready && !over) begin()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [begin, next, over, question, ready, result, send, waiting])

  if (finished && players)
    return <PartyOver title={`The quiz · ${levelName(quiz.level)}`} players={players} scores={scores} onAgain={onAgain} onClose={onClose} />

  if (finished) {
    const score = results.at(-1)?.score ?? 0
    const right = results.filter((r) => r.correct).length
    return (
      <section aria-label="Your score" className="mx-auto max-w-xl space-y-6 text-center">
        <p className="text-sm text-muted">The quiz · {levelName(quiz.level)}</p>
        <p className="font-display text-6xl font-bold tabular-nums">{formatCount(score)}</p>
        <p className="text-lg">
          {right} of {quiz.count} right
        </p>
        {quiz.skill != null && results.at(-1)?.skill != null && (
          <p className="text-sm text-muted">
            Your level: <span className="font-semibold text-text tabular-nums">{levelNumber(results.at(-1)!.skill!)}</span>, from{' '}
            <span className="tabular-nums">{levelNumber(quiz.skill)}</span>
          </p>
        )}
        <ol className="flex justify-center gap-1.5" aria-label="Each question">
          {results.map((r, i) => (
            <li
              key={i}
              className={`size-3 rounded-full ${r.correct ? 'bg-ok' : 'bg-danger'}`}
              aria-label={`Question ${i + 1}: ${r.correct ? `right, ${r.points} points` : 'wrong'}`}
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

  const elapsed = waiting ? (now - shownAt) / 1000 : 0
  const score = results.at(-1)?.score ?? 0
  // (Once answered, the cover with its words too.)
  const answered = chosen !== undefined
  const picture = imageUrl(libraryId, (answered && question.whole) || question.picture, 600)
  // When any choice has a picture (or a flag), each has a place for one, so they all look alike.
  const pictured = question.choices.some((c) => c.photo || c.picture || c.country)
  const cover = question.kind === 'cover'
  // Four covers to choose from: the pictures are the choices (on the remote, their numbers).
  const covers = question.kind === 'covers' && !remote
  // A cover comes out as the time runs down, and shows whole once answered.
  const hidden = (cover || covers) && waiting ? Math.max(0, 1 - elapsed / (quiz.seconds * CLEAR_BY)) : 0
  const skill = results.at(-1)?.skill ?? quiz.skill
  const mine = players ? scores[index % players.length] : score
  return (
    <section
      aria-label={`Question ${index + 1} of ${quiz.count}`}
      className="mx-auto flex min-h-[min(44rem,calc(100dvh-13rem))] max-w-2xl flex-col gap-5"
    >
      <div className="flex items-center justify-between gap-3 text-sm text-muted">
        <span className="tabular-nums">
          Question {index + 1} of {quiz.count}
          {turn ? (
            <>
              {' '}
              · <span className="font-semibold text-text">{turn}</span>&rsquo;s turn
            </>
          ) : (
            skill != null && <> · Level {levelNumber(skill)}</>
          )}
        </span>
        <span className="ml-auto tabular-nums">
          <span className="font-semibold text-text">{formatCount(mine)}</span> points
        </span>
        <TvWindowButton game />
      </div>
      {!ready && turn && players ? (
        <Handover name={turn} players={players} scores={scores} first={index === 0} onReady={begin} />
      ) : (
        <>
          {waiting ? <RoundClock elapsed={elapsed} length={quiz.seconds} loading={false} /> : <div className="h-6" />}
          {remote ? (
            <p className="text-center text-sm text-muted">The question is on the TV.</p>
          ) : (
            <div className="flex flex-1 flex-col items-center justify-center gap-4 text-center">
              {picture && (
                <div className={`pop-art max-w-full overflow-hidden rounded-2xl bg-surface-2 shadow-lg ${PICTURE_SIZE}`}>
                  {cover ? (
                    <CoverMask key={index} src={picture} mask={question.mask} left={hidden} blur={COVER_BLUR} />
                  ) : (
                    <img src={picture} alt="" className="size-full object-cover" />
                  )}
                </div>
              )}
              <h2 className="text-balance font-display text-2xl font-bold">{question.prompt}</h2>
              {question.quote && (
                <blockquote className="max-w-lg whitespace-pre-line font-display text-xl italic text-muted">“{question.quote}”</blockquote>
              )}
            </div>
          )}
          {loading && (
            <p className="flex items-center justify-center gap-2 text-sm text-muted">
              <Spinner small /> Turning it round…
            </p>
          )}
          {sound && waiting && audio.status !== 'playing' && audio.status !== 'loading' && (
            <div className="flex justify-center">
              <Button size="sm" onClick={() => void playSound(sound).catch(() => undefined)}>
                {audio.status === 'error' ? 'Try the sound again' : 'Hear it again'}
              </Button>
            </div>
          )}
          <ul className={covers ? 'mx-auto grid max-w-md grid-cols-2 gap-3' : 'grid gap-3 sm:grid-cols-2'}>
            {question.choices.map((choice, i) => (
              <li key={i}>
                {covers ? (
                  <CoverButton
                    src={imageUrl(libraryId, (answered && choice.whole) || choice.picture, 400) ?? ''}
                    mask={question.mask}
                    left={hidden}
                    label={choice.label}
                    number={i + 1}
                    state={states[i]}
                    disabled={!waiting}
                    onChoose={() => send(i)}
                  />
                ) : (
                  <ChoiceButton
                    libraryId={libraryId}
                    question={question}
                    choice={choice}
                    number={i + 1}
                    pictured={pictured && !remote}
                    big={remote}
                    state={states[i]}
                    disabled={!waiting}
                    onChoose={() => send(i)}
                  />
                )}
              </li>
            ))}
          </ul>
          <div className="flex min-h-10 items-center justify-center gap-3" aria-live="polite">
            {answer.isError && <Notice tone="error">{errorMessage(answer.error)}</Notice>}
            {waiting && (
              <Tooltip content="Shows the answer, without points (S)">
                <Button variant="ghost" onClick={() => send(null, true)}>
                  Skip
                </Button>
              </Tooltip>
            )}
            {result && said && (
              <>
                <p className={`font-semibold ${VERDICT_TEXT[said.tone]}`}>{said.text}</p>
                <Button variant="primary" onClick={next}>
                  {result.finished ? 'Your score' : 'Next'}
                </Button>
              </>
            )}
          </div>
        </>
      )}
    </section>
  )
}

/** The adaptive level as players see it: 0 to 100. */
function levelNumber(skill: number): number {
  return Math.round(skill * 100)
}

const VERDICT_TEXT = { ok: 'text-ok', danger: 'text-danger', muted: 'text-muted' } as const

const STATE_LOOKS: Record<ChoiceState, string> = {
  open: 'border-border bg-surface hover:border-accent hover:bg-accent/5',
  chosen: 'border-accent bg-accent/10',
  right: 'border-ok bg-ok/15',
  wrong: 'border-danger bg-danger/15',
  other: 'border-border bg-surface opacity-60',
}

/** A choice that's a cover: the picture, hidden like the others, with its number. */
function CoverButton({
  src,
  mask,
  left,
  label,
  number,
  state,
  disabled,
  onChoose,
}: {
  src: string
  mask: CoverMaskOf | null | undefined
  left: number
  label: string
  number: number
  state: ChoiceState
  disabled: boolean
  onChoose: () => void
}) {
  return (
    <button
      type="button"
      aria-label={label}
      onClick={onChoose}
      disabled={disabled}
      className={`relative block aspect-square w-full overflow-hidden rounded-2xl border-4 transition-colors disabled:cursor-default ${STATE_LOOKS[state]}`}
    >
      <CoverMask src={src} mask={mask} left={left} blur={COVER_BLUR} />
      <span
        className="absolute left-2 top-2 flex size-6 items-center justify-center rounded-full bg-black/60 text-xs font-semibold text-white"
        aria-hidden
      >
        {number}
      </span>
    </button>
  )
}

function ChoiceButton({
  libraryId,
  question,
  choice,
  number,
  pictured,
  big = false,
  state,
  disabled,
  onChoose,
}: {
  libraryId: number
  question: QuizQuestion
  choice: QuizChoice
  number: number
  /** A place for a picture: the question's choices have some. */
  pictured: boolean
  /** On the remote: bigger, for a thumb across the room from the TV. */
  big?: boolean
  state: ChoiceState
  disabled: boolean
  onChoose: () => void
}) {
  const picture = choice.photo ?? (choice.picture ? imageUrl(libraryId, choice.picture, 128) : null)
  const label = choice.country ? countryName(choice.country) : choice.label
  const round = !choice.country && !SQUARE.has(question.kind)
  return (
    <button
      type="button"
      onClick={onChoose}
      disabled={disabled}
      // The same height whatever's in them: two lines of text, or a picture.
      className={`flex w-full items-center gap-3 rounded-2xl border-2 px-3 text-left transition-colors disabled:cursor-default ${big ? 'h-24' : 'h-[4.75rem]'} ${STATE_LOOKS[state]}`}
    >
      <span className="w-4 shrink-0 text-center text-xs text-muted tabular-nums" aria-hidden>
        {number}
      </span>
      {pictured && (
        <span
          className={`flex size-12 shrink-0 items-center justify-center overflow-hidden bg-surface-2 ${round ? 'rounded-full' : 'rounded-lg'}`}
          aria-hidden
        >
          {choice.country ? (
            <span className="text-3xl leading-none">{countryFlag(choice.country)}</span>
          ) : picture ? (
            <img src={picture} alt="" className="size-full object-cover" />
          ) : (
            <span className="font-display text-lg font-semibold text-muted">{label.slice(0, 1).toUpperCase()}</span>
          )}
        </span>
      )}
      <span className="min-w-0">
        <span className={`font-semibold ${choice.sub ? 'block truncate' : 'line-clamp-2 leading-snug'} ${big ? 'text-xl' : 'text-base'}`}>
          {label}
        </span>
        {choice.sub && <span className="block truncate text-sm text-muted">{choice.sub}</span>}
      </span>
    </button>
  )
}
