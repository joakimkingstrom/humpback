import { CoverMask } from './CoverMask'
import { SQUARE } from '../api/quiz'
import { useContext, useEffect, useState } from 'react'
import type { ChoiceState, QuizChoice } from '../api/quiz'
import { medal, ranked, winnerLine } from '../api/parties'
import { DIRECTION_WORDS, endHeadline, type SixDegreesArtist } from '../api/sixDegrees'
import { formatCount } from '../format'
import { countryFlag, countryName } from '../places'
import { TvPictures } from './tvPictures'
import { clockElapsed, type TvClock, type TvDegrees, type TvGame, type TvIntro, type TvParty, type TvQuiz } from '../player/tvGame'

/**
 * A game on the TV window (player/tvGame.ts): the quiz, Six degrees, or Guess the intro, big,
 * without controls.
 * The game's own window plays it (the remote); this draws what it says, and runs the clock.
 * Always dark, like the rest of the TV window, so its colours are its own.
 */
export function TvGameView({ view }: { view: TvGame }) {
  if (view.game === 'intro')
    return (
      <div className="absolute inset-0 flex flex-col gap-[1.6vw] px-[6vw] py-[3vw]">
        <Intro view={view} />
      </div>
    )
  const name = view.game === 'quiz' ? `The quiz · ${view.level}` : 'Six degrees'
  const party = view.party
  return (
    <div className="absolute inset-0 flex flex-col gap-[1.6vw] px-[6vw] py-[3vw]">
      {party && view.over ? (
        <PartyOver name={name} party={party} />
      ) : party && !party.ready ? (
        <Handover name={name} party={party} first={view.number === 1} />
      ) : view.game === 'quiz' ? (
        <Quiz view={view} />
      ) : (
        <Degrees view={view} />
      )}
    </div>
  )
}

function Standings({ party }: { party: TvParty }) {
  return (
    <ol className="mx-auto w-[44vw] space-y-[0.6vw]" aria-label="The scores">
      {ranked(party.players, party.scores).map((r) => (
        <li key={r.name} className="flex items-center gap-[1.4vw] rounded-[1vw] bg-white/[.06] px-[1.4vw] py-[0.8vw] text-[2vw]">
          <span className="w-[3vw] text-center">
            {r.score > 0 && (medal(r) ?? <span className="tabular-nums text-[#f1efe9]/50">{r.place}</span>)}
          </span>
          <span className="min-w-0 flex-1 truncate text-left font-semibold">{r.name}</span>
          <span className="tabular-nums">{formatCount(r.score)}</span>
        </li>
      ))}
    </ol>
  )
}

/** Between turns: whose turn it is, and the scores so far. */
function Handover({ name, party, first }: { name: string; party: TvParty; first: boolean }) {
  return (
    <div className="flex flex-1 flex-col items-center justify-center gap-[2.4vw] text-center">
      <p className="text-[1.6vw] font-bold uppercase tracking-[.18em] text-accent">{name}</p>
      <div>
        <p className="text-[2vw] text-[#f1efe9]/65">{first ? 'First up' : 'Next up'}</p>
        <h1 className="font-display text-[7vw] font-extrabold leading-none">{party.turn}</h1>
      </div>
      {!first && <Standings party={party} />}
    </div>
  )
}

/** The end of a game taken in turns: who won, and everyone's score. */
function PartyOver({ name, party }: { name: string; party: TvParty }) {
  return (
    <div className="flex flex-1 flex-col items-center justify-center gap-[2.4vw] text-center">
      <p className="text-[1.6vw] font-bold uppercase tracking-[.18em] text-accent">{name}</p>
      <h1 className="font-display text-[6vw] font-extrabold leading-none">{winnerLine(party.players, party.scores)}</h1>
      <Standings party={party} />
    </div>
  )
}

/** A choice card's colours on the TV: before the answer, after it, and while it counts down. */
const CHOICE_LOOKS: Record<ChoiceState, string> = {
  open: 'border-white/15 bg-white/[.07]',
  chosen: 'border-accent bg-accent/20',
  right: 'border-ok bg-ok/25',
  wrong: 'border-danger bg-danger/25',
  other: 'border-white/10 bg-white/[.04] opacity-50',
}
const DIRECTION_LOOKS = {
  closer: 'border-ok/70 bg-ok/15',
  same: 'border-warn/70 bg-warn/15',
  further: 'border-danger/70 bg-danger/15',
  none: 'border-white/15 bg-white/[.05]',
} as const
const DIRECTION_TEXT = { closer: 'text-ok', same: 'text-warn', further: 'text-danger' } as const
const TONE_TEXT = { ok: 'text-ok', danger: 'text-danger', muted: 'text-[#f1efe9]/60' } as const
const COVER_BLUR = 40 // px at the start, clear by the last tenth (as in the game)

function Top({ name, where, score, party }: { name: string; where: string; score: number; party: TvParty | null }) {
  return (
    <div className="flex items-baseline justify-between text-[1.6vw]">
      <span>
        <b className="font-display font-bold text-accent">{name}</b>
        <span className="text-[#f1efe9]/65"> · {where}</span>
        {party && (
          <span className="text-[#f1efe9]/65">
            {' '}
            · <b className="text-[#f1efe9]">{party.turn}</b>&rsquo;s turn
          </span>
        )}
      </span>
      <span className="tabular-nums text-[#f1efe9]/65">
        <b className="font-display text-[2.4vw] font-bold text-[#f1efe9]">{formatCount(score)}</b> points
      </span>
    </div>
  )
}

/** The points shown: the game's, or taking turns, the player's whose turn it is. */
function turnScore(view: TvQuiz | TvDegrees): number {
  const p = view.party
  return p ? (p.scores[(view.number - 1) % p.players.length] ?? 0) : view.score
}

/** Seconds gone on the clock, a few times a second. */
function useElapsed(clock: TvClock | null): number {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (!clock) return
    const tick = window.setInterval(() => setNow(Date.now()), 100)
    return () => window.clearInterval(tick)
  }, [clock])
  return clock ? clockElapsed(clock, now) : 0
}

function Clock({ clock, elapsed }: { clock: TvClock | null; elapsed: number }) {
  if (!clock) return <div className="h-[0.6vw]" />
  const left = Math.max(0, clock.seconds - elapsed)
  return (
    <div className="h-[0.6vw] overflow-hidden rounded-full bg-white/10" role="timer" aria-label={`${Math.ceil(left)} seconds left`}>
      <div
        className={`h-full rounded-full ${left <= 5 ? 'bg-danger' : 'bg-accent'}`}
        style={{ width: `${(left / clock.seconds) * 100}%` }}
      />
    </div>
  )
}

function Dots({ marks, label }: { marks: boolean[]; label: string }) {
  return (
    <ol className="flex justify-center gap-[0.8vw]" aria-label={label}>
      {marks.map((good, i) => (
        <li key={i} className={`size-[1.2vw] rounded-full ${good ? 'bg-ok' : 'bg-danger'}`} />
      ))}
    </ol>
  )
}

function Over({ name, score, line, marks }: { name: string; score: number; line: string; marks: boolean[] }) {
  return (
    <div className="flex flex-1 flex-col items-center justify-center gap-[2vw] text-center">
      <p className="text-[1.6vw] font-bold uppercase tracking-[.18em] text-accent">{name}</p>
      <p className="font-display text-[10vw] font-extrabold leading-none tabular-nums">{formatCount(score)}</p>
      <p className="text-[2.4vw] text-[#f1efe9]/80">{line}</p>
      <Dots marks={marks} label={line} />
    </div>
  )
}

// --- the quiz ---------------------------------------------------------------------------------

function Quiz({ view }: { view: TvQuiz }) {
  const elapsed = useElapsed(view.clock)
  const pictureOf = useContext(TvPictures)
  if (view.over)
    return (
      <Over
        name={`The quiz · ${view.level}`}
        score={view.over.score}
        line={`${view.over.right.filter(Boolean).length} of ${view.of} right`}
        marks={view.over.right}
      />
    )
  const q = view.question
  // (Once answered, the cover with its words too.)
  const answered = view.choices.some((state) => state !== 'open')
  const picture = pictureOf(view.libraryId, (answered && q.whole) || q.picture, 1200)
  const cover = q.kind === 'cover'
  // Four covers to choose from: big, side by side, in place of the choices' cards.
  const covers = q.kind === 'covers'
  const hidden = (cover || covers) && view.clock ? Math.max(0, 1 - elapsed / (view.clock.seconds * 0.9)) : 0
  const pictured = q.choices.some((c) => c.photo || c.picture || c.country)
  return (
    <>
      <Top name="The quiz" where={`Question ${view.number} of ${view.of}`} score={turnScore(view)} party={view.party} />
      <Clock clock={view.clock} elapsed={elapsed} />
      <div className="flex min-h-0 flex-1 items-center gap-[4vw]">
        {picture && (
          <div className="aspect-square h-full max-h-[34vw] shrink-0 overflow-hidden rounded-[1.4vw] bg-white/5 shadow-[0_3vw_6vw_rgba(0,0,0,.55)]">
            {cover ? (
              <CoverMask key={view.number} src={picture} mask={q.mask} left={hidden} blur={COVER_BLUR} />
            ) : (
              <img src={picture} alt="" className="size-full object-cover" />
            )}
          </div>
        )}
        <div className="min-w-0 flex-1 space-y-[1.5vw]">
          <h1 className="font-display text-[3.6vw] font-extrabold leading-[1.1] tracking-tight">{q.prompt}</h1>
          {q.quote && (
            <blockquote className="whitespace-pre-line font-display text-[2.4vw] italic text-[#f1efe9]/75">“{q.quote}”</blockquote>
          )}
        </div>
      </div>
      <ul className={covers ? 'grid grid-cols-4 gap-[1.8vw]' : 'grid grid-cols-2 gap-[1.4vw]'}>
        {q.choices.map((choice, i) => (
          <li key={i}>
            {covers ? (
              <div
                className={`relative aspect-square overflow-hidden rounded-[1.4vw] border-[0.4vw] transition-colors ${CHOICE_LOOKS[view.choices[i]]}`}
                data-state={view.choices[i]}
                aria-label={choice.label}
                role="img"
              >
                <CoverMask
                  key={view.number}
                  src={pictureOf(view.libraryId, (answered && choice.whole) || choice.picture, 600) ?? ''}
                  mask={q.mask}
                  left={hidden}
                  blur={COVER_BLUR}
                />
                <span
                  className="absolute left-[0.8vw] top-[0.8vw] flex size-[3vw] items-center justify-center rounded-full bg-black/60 text-[1.6vw] font-semibold"
                  aria-hidden
                >
                  {i + 1}
                </span>
              </div>
            ) : (
              <QuizChoiceCard
                libraryId={view.libraryId}
                choice={choice}
                number={i + 1}
                pictured={pictured}
                round={!choice.country && !SQUARE.has(q.kind)}
                state={view.choices[i]}
              />
            )}
          </li>
        ))}
      </ul>
      <p
        className={`h-[3vw] text-center font-display text-[2.4vw] font-bold ${view.verdict ? TONE_TEXT[view.verdict.tone] : ''}`}
        aria-live="polite"
      >
        {view.verdict?.text}
      </p>
    </>
  )
}

function QuizChoiceCard({
  libraryId,
  choice,
  number,
  pictured,
  round,
  state,
}: {
  libraryId: number
  choice: QuizChoice
  number: number
  pictured: boolean
  round: boolean
  state: ChoiceState
}) {
  const pictureOf = useContext(TvPictures)
  const picture = choice.photo ?? pictureOf(libraryId, choice.picture, 256)
  const label = choice.country ? countryName(choice.country) : choice.label
  return (
    <div
      className={`flex h-[7vw] items-center gap-[1.4vw] rounded-[1.2vw] border-[0.2vw] px-[1.4vw] transition-colors ${CHOICE_LOOKS[state]}`}
      data-state={state}
    >
      <span className="w-[1.6vw] shrink-0 text-center text-[1.4vw] tabular-nums text-[#f1efe9]/50">{number}</span>
      {pictured && (
        <span
          className={`flex size-[5vw] shrink-0 items-center justify-center overflow-hidden bg-white/10 ${round ? 'rounded-full' : 'rounded-[0.6vw]'}`}
        >
          {choice.country ? (
            <span className="text-[3.4vw] leading-none">{countryFlag(choice.country)}</span>
          ) : picture ? (
            <img src={picture} alt="" className="size-full object-cover" />
          ) : (
            <span className="font-display text-[2vw] font-semibold text-[#f1efe9]/50">{label.slice(0, 1).toUpperCase()}</span>
          )}
        </span>
      )}
      <span className="min-w-0">
        <span
          className={`font-semibold ${choice.sub ? 'block truncate text-[2.2vw]' : label.length > 28 ? 'line-clamp-2 text-[1.8vw] leading-tight' : 'block truncate text-[2.2vw]'}`}
        >
          {label}
        </span>
        {choice.sub && <span className="block truncate text-[1.5vw] text-[#f1efe9]/60">{choice.sub}</span>}
      </span>
    </div>
  )
}

// --- Six degrees ------------------------------------------------------------------------------

function Degrees({ view }: { view: TvDegrees }) {
  const elapsed = useElapsed(view.clock)
  if (view.over)
    return (
      <Over
        name="Six degrees"
        score={view.over.score}
        line={`${view.over.reached.filter(Boolean).length} of ${view.of} reached`}
        marks={view.over.reached}
      />
    )
  const { round, end } = view
  const at = round.path[round.path.length - 1]
  return (
    <>
      <Top
        name="Six degrees"
        where={`Round ${view.number} of ${view.of} · ${round.clicks} ${round.clicks === 1 ? 'step' : 'steps'}`}
        score={turnScore(view)}
        party={view.party}
      />
      <Clock clock={view.clock} elapsed={elapsed} />
      <div className="flex items-center justify-center gap-[3vw]">
        <Face libraryId={view.libraryId} artist={round.start} label="From" />
        <span className="text-[3vw] text-[#f1efe9]/50" aria-hidden>
          →
        </span>
        <Face libraryId={view.libraryId} artist={round.goal} label="To" />
      </div>
      <Trail path={round.path} />
      {end ? (
        <div className="flex flex-1 flex-col items-center justify-center gap-[1.2vw] text-center">
          <p className={`font-display text-[5vw] font-extrabold ${end.outcome === 'reached' ? 'text-ok' : 'text-danger'}`}>
            {endHeadline(end)}
          </p>
          <p className="text-[2vw] text-[#f1efe9]/75">
            {end.outcome === 'reached' ? `${end.clicks} ${end.clicks === 1 ? 'step' : 'steps'}` : `${at.title} was as far as it got`}
            {end.points ? ` · ${formatCount(end.points.total)} points` : ''}
          </p>
          {!(end.outcome === 'reached' && end.clicks === end.shortest) && (
            <div className="space-y-[0.6vw]">
              <p className="text-[1.3vw] uppercase tracking-[.18em] text-[#f1efe9]/55">The shortest way: {end.shortest} steps</p>
              <Trail path={end.way} />
            </div>
          )}
        </div>
      ) : (
        <div
          className={`flex flex-col gap-[1vw] rounded-[1.4vw] border-[0.25vw] p-[1.2vw] transition-colors duration-500 ${DIRECTION_LOOKS[view.direction ?? 'none']}`}
        >
          <div className="flex items-baseline justify-between">
            <h2 className="font-display text-[2.4vw] font-bold">
              Sounds like <span className="text-accent">{at.title}</span>
            </h2>
            {view.direction && (
              <p className={`font-display text-[2.2vw] font-bold ${DIRECTION_TEXT[view.direction]}`} aria-live="polite">
                {DIRECTION_WORDS[view.direction]}
              </p>
            )}
          </div>
          <ul className={`grid gap-[1.2vw] ${round.choices.length === 4 ? 'grid-cols-2' : 'grid-cols-3'}`}>
            {round.choices.map((artist) => (
              <li
                key={artist.key}
                className={`flex h-[7vw] items-center gap-[1.2vw] rounded-[1.2vw] border-[0.2vw] px-[1.2vw] ${artist.key === round.goal.key ? 'border-accent bg-accent/20' : 'border-white/10 bg-white/[.06]'}`}
              >
                <Picture libraryId={view.libraryId} artist={artist} className="size-[5vw] text-[2vw]" />
                <span className="line-clamp-2 min-w-0 text-[2.2vw] font-semibold leading-tight">{artist.title}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </>
  )
}

function Picture({ libraryId, artist, className }: { libraryId: number; artist: SixDegreesArtist; className: string }) {
  const picture = useContext(TvPictures)(libraryId, artist.thumb, 256)
  return (
    <span className={`flex shrink-0 items-center justify-center overflow-hidden rounded-full bg-white/10 ${className}`} aria-hidden>
      {picture ? (
        <img src={picture} alt="" className="size-full object-cover" />
      ) : (
        <span className="font-display font-semibold text-[#f1efe9]/50">{artist.title.slice(0, 1).toUpperCase()}</span>
      )}
    </span>
  )
}

/** The round's start or goal: the picture, and the name beside it. */
function Face({ libraryId, artist, label }: { libraryId: number; artist: SixDegreesArtist; label: string }) {
  return (
    <div className="flex min-w-0 items-center gap-[1.2vw]">
      <Picture libraryId={libraryId} artist={artist} className="size-[6vw] text-[2.4vw] shadow-[0_1.5vw_3vw_rgba(0,0,0,.5)]" />
      <div className="min-w-0">
        <span className="block text-[1.1vw] font-bold uppercase tracking-[.18em] text-[#f1efe9]/55">{label}</span>
        <span className="block max-w-[28vw] truncate font-display text-[2.6vw] font-bold">{artist.title}</span>
      </div>
    </div>
  )
}

function Trail({ path }: { path: SixDegreesArtist[] }) {
  if (path.length < 2) return <div className="h-[2vw]" />
  return (
    <ol className="flex flex-wrap items-center justify-center gap-x-[0.8vw] text-[1.6vw]" aria-label="The way">
      {path.map((artist, i) => (
        <li key={`${i}-${artist.key}`} className="flex items-center gap-[0.8vw]">
          {i > 0 && (
            <span className="text-[#f1efe9]/40" aria-hidden>
              ›
            </span>
          )}
          <span className={i === path.length - 1 ? 'font-semibold' : 'text-[#f1efe9]/60'}>{artist.title}</span>
        </li>
      ))}
    </ol>
  )
}

// --- Guess the intro --------------------------------------------------------------------------

const INTRO_ASKS = { track: 'Which track is it?', album: 'Which album is it?', artist: 'Which artist is it?' } as const
const INTRO_BLUR = 2.6 // vw at the start (the card's blur, for a picture this big), clear at the end
const FEEDBACK_TEXT = { good: 'text-ok', bad: 'text-danger' } as const

/** The card, big: its picture comes into focus as the clock runs down, the artist shows late in
 * the round, and the answer once it's over. */
function Intro({ view }: { view: TvIntro }) {
  const elapsed = useElapsed(view.clock)
  const picture = useContext(TvPictures)(view.libraryId, view.thumb, 1200)
  const over = view.phase === 'won' || view.phase === 'lost'
  const blur =
    view.phase === 'loading' ? INTRO_BLUR : view.clock ? INTRO_BLUR * Math.max(0, 1 - elapsed / view.clock.seconds) : over ? 0 : INTRO_BLUR
  const round = view.mode === 'artist'
  return (
    <>
      <Top name="Guess the intro" where={`Streak ${formatCount(view.streak)}`} score={view.score} party={null} />
      <Clock clock={view.clock} elapsed={elapsed} />
      <div className="flex min-h-0 flex-1 items-center gap-[4vw]">
        <div
          className={`aspect-square h-full max-h-[36vw] shrink-0 overflow-hidden bg-white/5 shadow-[0_3vw_6vw_rgba(0,0,0,.55)] ${round ? 'rounded-full' : 'rounded-[1.4vw]'}`}
        >
          {picture && (
            <img
              src={picture}
              alt=""
              className="size-full object-cover"
              style={blur > 0 ? { filter: `blur(${blur.toFixed(2)}vw)`, transform: 'scale(1.1)' } : undefined}
            />
          )}
        </div>
        <div className="min-w-0 flex-1 space-y-[1.4vw]">
          {over ? (
            <>
              <p className={`font-display text-[2.4vw] font-bold ${view.phase === 'won' ? 'text-ok' : 'text-[#f1efe9]/60'}`} role="status">
                {view.result}
              </p>
              <h1 className="font-display text-[4.4vw] font-extrabold leading-[1.05] tracking-tight">{view.title}</h1>
            </>
          ) : (
            <h1 className="font-display text-[3.6vw] font-extrabold leading-[1.1] tracking-tight">
              {view.phase === 'loading' ? 'Getting the track…' : INTRO_ASKS[view.mode]}
            </h1>
          )}
          {view.details && <p className="text-[2.2vw] text-[#f1efe9]/75">{view.details}</p>}
          {view.song && (
            <p className="text-[2vw]">
              <span className="text-[#f1efe9]/55">Playing: </span>
              {view.song}
            </p>
          )}
        </div>
      </div>
      <p
        className={`h-[3vw] text-center font-display text-[2.4vw] font-bold ${view.feedback ? FEEDBACK_TEXT[view.feedback.tone] : ''}`}
        aria-live="polite"
      >
        {!over && view.feedback?.text}
      </p>
    </>
  )
}
