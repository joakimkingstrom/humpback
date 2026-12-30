import { useState, type ReactNode } from 'react'
import { Link } from 'react-router'
import { errorMessage } from '../api/client'
import {
  LEVELS,
  MOVE_ON,
  MOVE_ON_KEY,
  useQuizKinds,
  useQuizLeaderboard,
  useStartQuiz,
  type Quiz,
  type QuizKind,
  type QuizLeaderboardRow,
  type QuizLevel,
} from '../api/quiz'
import { useGameStats, type GameMode } from '../api/game'
import { useParties, useStoredPlayers, turnsFrom, winnerLine, type Party } from '../api/parties'
import {
  DEGREES_LEVEL_HELP,
  DEGREES_LEVELS,
  useSixDegreesLeaderboard,
  useSixDegreesReady,
  useStartSixDegrees,
  type SixDegrees,
  type SixDegreesLevel,
} from '../api/sixDegrees'
import { unlockAudio } from '../audio'
import { buttonClass } from '../components/looks'
import { QuizGame } from '../components/QuizGame'
import { SixDegreesGame } from '../components/SixDegreesGame'
import { SwitchRow } from '../components/Switch'
import { Segmented } from '../components/Segmented'
import { Tooltip } from '../components/Tooltip'
import { PartyScores, PlayersCard } from '../components/Turns'
import { TvWindowButton } from '../components/TvWindowButton'
import { Avatar, Badge, Button, Card, Notice, PageTitle, Spinner } from '../components/ui'
import { useLibrary } from '../components/useLibrary'
import { formatCount, formatRelative } from '../format'
import { useStoredChoice } from '../storedChoice'

const LEVEL_KEYS = LEVELS.map(([l]) => l)
const DEGREES_LEVEL_KEYS = DEGREES_LEVELS.map(([l]) => l)
const LEVEL_HELP: Record<QuizLevel, string> = {
  easy: 'What you play most, and what’s best known.',
  medium: 'A mix of what you know and what you don’t play much.',
  hard: 'What you hardly play, and what’s less known.',
  adaptive:
    'Follows how you do: harder after quick right answers, easier after wrong ones, so about four in five are right. It carries on from your last game.',
}

/** Each kind of question: its name, what it needs (one, and more), and where that comes from. */
const KINDS: Record<QuizKind, { name: string; one: string; more: string; from?: string }> = {
  members: { name: 'Band members', one: 'band with its members listed', more: 'bands with their members listed' },
  album_year: { name: 'Albums and years', one: 'studio album with a year', more: 'studio albums with a year' },
  lyrics: { name: 'Lyrics', one: 'track with lyrics', more: 'tracks with lyrics' },
  country: { name: 'Where artists are from', one: 'country', more: 'countries' },
  started: { name: 'Years active', one: 'artist with their years active', more: 'artists with their years active' },
  cover: { name: 'Album covers', one: 'studio album with a cover', more: 'studio albums with a cover' },
  names: { name: 'First names', one: 'well-known band with its members listed', more: 'well-known bands with their members listed' },
  life: { name: 'Births and deaths', one: 'well-known musician with a birthday', more: 'well-known musicians with a birthday' },
  released: {
    name: 'Whose albums',
    one: 'well-known artist with albums from three years',
    more: 'well-known artists with albums from three years',
  },
  tracklist: {
    name: 'Tracks on albums',
    one: 'well-known artist’s album with every track',
    more: 'well-known artists’ albums with every track',
  },
  covers: { name: 'Four covers', one: 'studio album with a cover', more: 'studio albums with a cover' },
  originals: { name: 'Cover versions', one: 'cover whose original artist is known', more: 'covers whose original artist is known' },
  next_line: { name: 'The next line', one: 'track with lyrics', more: 'tracks with lyrics' },
  longest: { name: 'The longest track', one: 'popular track', more: 'popular tracks' },
  history: { name: 'Your scrobbles (alone)', one: 'question about your scrobbles', more: 'questions about your scrobbles' },
  backwards: { name: 'Played backwards', one: 'popular track', more: 'popular tracks' },
  number_one: {
    name: 'Number ones',
    one: 'chart number one',
    more: 'chart number ones',
    from: 'From the charts you have in Today in music, on Play’s home.',
  },
}

const MEDALS = ['🥇', '🥈', '🥉']
// Taking turns: how many questions (the quiz) or rounds (Six degrees) each player has.
const QUIZ_EACH = ['3', '5', '10'] as const
const DEGREES_EACH = ['1', '2', '3'] as const

/** Play's Games: the quiz, Guess the intro, Six degrees, and the scores. */
export function GamesPage() {
  const { active, blocker } = useLibrary()
  if (blocker) return blocker
  return <Games libraryId={active!.id} />
}

function Games({ libraryId }: { libraryId: number }) {
  const [level, setLevel] = useStoredChoice<QuizLevel>('quiz-level', LEVEL_KEYS, 'medium')
  const [moveOn, setMoveOn] = useStoredChoice(MOVE_ON_KEY, MOVE_ON, 'off')
  const [game, setGame] = useState<Quiz | null>(null)
  const [degrees, setDegrees] = useState<SixDegrees | null>(null)
  const [players, setPlayers] = useStoredPlayers()
  const [quizEach, setQuizEach] = useStoredChoice('quiz-each', QUIZ_EACH, '5')
  const [degreesEach, setDegreesEach] = useStoredChoice('six-degrees-each', DEGREES_EACH, '2')
  const [degreesLevel, setDegreesLevel] = useStoredChoice<SixDegreesLevel>('six-degrees-level', DEGREES_LEVEL_KEYS, 'medium')
  const start = useStartQuiz(libraryId)
  const startDegrees = useStartSixDegrees(libraryId)
  const quizTurns = turnsFrom(players, Number(quizEach))
  const degreesTurns = turnsFrom(players, Number(degreesEach))
  // Taking turns with names that won't do: not until they're put right.
  const held = players.on && !quizTurns
  const play = () => {
    unlockAudio() // (some questions have a sound)
    start.mutate({ level, turns: quizTurns }, { onSuccess: setGame })
  }
  const playDegrees = () => startDegrees.mutate({ level: degreesLevel, turns: degreesTurns }, { onSuccess: setDegrees })

  if (degrees)
    return (
      <SixDegreesGame
        key={degrees.id}
        libraryId={libraryId}
        game={degrees}
        onAgain={() => {
          setDegrees(null)
          playDegrees()
        }}
        onClose={() => setDegrees(null)}
      />
    )

  if (game)
    return (
      <QuizGame
        key={game.id}
        libraryId={libraryId}
        quiz={game}
        onAgain={() => {
          setGame(null)
          play()
        }}
        onClose={() => setGame(null)}
      />
    )

  return (
    <div className="space-y-8">
      <PageTitle help="Games made from your library and what you play." action={<TvWindowButton game />}>
        Games
      </PageTitle>
      <PlayersCard players={players} onChange={setPlayers} />
      <div className="grid gap-4 md:grid-cols-2">
        <Card
          title="The quiz"
          help="Ten questions about the music in your library, four choices each. A right answer gets 100 points, and up to 100 more for answering quickly."
        >
          <div className="space-y-4">
            <Segmented label="Level" value={level} options={LEVELS} onChange={setLevel} tips={LEVEL_HELP} />
            {players.on && (
              <Segmented
                label="Questions each"
                prefix="Questions each"
                value={quizEach}
                options={QUIZ_EACH.map((n) => [n, n])}
                onChange={setQuizEach}
                size="sm"
              />
            )}
            <QuizKinds libraryId={libraryId} />
            {start.isError && <Notice tone="error">{errorMessage(start.error)}</Notice>}
            <div className="flex flex-wrap items-center gap-x-6 gap-y-3">
              <Button variant="primary" busy={start.isPending} disabled={held} onClick={play}>
                Start the quiz
              </Button>
              <SwitchRow
                label="Next question automatically"
                help="The next question comes up two seconds after each answer."
                on={moveOn === 'on'}
                onChange={(on) => setMoveOn(on ? 'on' : 'off')}
                className="text-sm"
              />
            </div>
          </div>
        </Card>
        <Card
          title="Guess the intro"
          help="A track starts playing with its card hidden: guess the track, album, or artist before the time runs out."
        >
          <div className="space-y-4">
            <IntroBest />
            <div className="flex flex-wrap items-center gap-3">
              {/* (The tap also lets iPhones play the music.) */}
              <Link to="/play/games/intro" className={buttonClass('primary')} onClick={unlockAudio}>
                Play Guess the intro
              </Link>
              <Link to="/history/scores" className="text-sm font-medium text-accent underline">
                Scores
              </Link>
            </div>
          </div>
        </Card>
        <Card
          title="Six degrees"
          help="Get from one artist to another through who they sound like. The fewer steps, the more points. Harder levels earn more."
        >
          <div className="space-y-4">
            <Segmented
              label="Six degrees’ level"
              value={degreesLevel}
              options={DEGREES_LEVELS}
              onChange={setDegreesLevel}
              tips={DEGREES_LEVEL_HELP}
            />
            <DegreesReady libraryId={libraryId} />
            {players.on && (
              <div>
                <Segmented
                  label="Rounds each"
                  prefix="Rounds each"
                  value={degreesEach}
                  options={DEGREES_EACH.map((n) => [n, n])}
                  onChange={setDegreesEach}
                  size="sm"
                />
              </div>
            )}
            {startDegrees.isError && <Notice tone="error">{errorMessage(startDegrees.error)}</Notice>}
            {/* (The tap also lets iPhones play the music.) */}
            <Button
              variant="primary"
              busy={startDegrees.isPending}
              disabled={held}
              onClick={() => {
                unlockAudio()
                playDegrees()
              }}
            >
              Play Six degrees
            </Button>
          </div>
        </Card>
      </div>
      <Parties />
      <Scores />
      <DegreesScores />
    </div>
  )
}

/** What Six degrees goes by, and whether there's enough of it yet. */
function DegreesReady({ libraryId }: { libraryId: number }) {
  const ready = useSixDegreesReady(libraryId)
  if (ready.isPending) return <Spinner small />
  if (ready.isError) return <Notice tone="error">{errorMessage(ready.error)}</Notice>
  const { have, need } = ready.data
  if (have >= need)
    return <p className="text-sm text-muted">Five rounds through the {formatCount(have)} artists with Sounds like artists.</p>
  return (
    <p className="text-sm text-muted">
      Playable once {formatCount(need)} artists have Sounds like artists: there {have === 1 ? 'is' : 'are'}{' '}
      {have === 0 ? 'none' : formatCount(have)} so far. They come from the sonic analysis.
    </p>
  )
}

const MODE_NAMES: Record<GameMode, string> = { track: 'Tracks', album: 'Albums', artist: 'Artists' }

/** Your own points and best streak in each mode of Guess the intro you've played. */
function IntroBest() {
  const stats = useGameStats()
  const played = (stats.data ?? []).filter((s) => s.rounds > 0)
  if (played.length === 0)
    return <p className="text-sm text-muted">Guess the track, the album, or the artist. Then rate it and swipe on.</p>
  return (
    <ul className="space-y-1 text-sm" aria-label="Your points">
      {(['track', 'album', 'artist'] as const).map((mode) => {
        const s = played.find((p) => p.mode === mode)
        if (!s) return null
        return (
          <li key={mode} className="flex justify-between gap-3">
            <span className="text-muted">{MODE_NAMES[mode]}</span>
            <span className="tabular-nums">
              {formatCount(s.points)} points · best streak {formatCount(s.best_streak)}
            </span>
          </li>
        )
      })}
    </ul>
  )
}

/** What the quiz asks about here, and what each kind still waits for. */
function QuizKinds({ libraryId }: { libraryId: number }) {
  const kinds = useQuizKinds(libraryId)
  if (kinds.isPending) return <Spinner small />
  if (kinds.isError) return <Notice tone="error">{errorMessage(kinds.error)}</Notice>
  return (
    <ul className="flex flex-wrap gap-2" aria-label="What it asks about">
      {kinds.data.map((k) => {
        const about = KINDS[k.kind]
        const ready = k.have >= k.need
        const what = (n: number) => `${formatCount(n)} ${n === 1 ? about.one : about.more}`
        const tip = ready
          ? `Asked about ${what(k.have)}.`
          : `Asked once there are ${what(k.need)}. ${k.have === 0 ? 'None so far.' : `There ${k.have === 1 ? 'is' : 'are'} ${what(k.have)} so far.`}`
        const tipFrom = about.from ? `${tip} ${about.from}` : tip
        return (
          <li key={k.kind}>
            <Tooltip content={tipFrom}>
              <span
                className={`inline-block rounded-full px-3 py-1 text-xs font-medium ${ready ? 'bg-accent/15 text-accent' : 'border border-dashed border-border text-muted'}`}
              >
                {about.name}
              </span>
            </Tooltip>
          </li>
        )
      })}
    </ul>
  )
}

const GAME_NAMES: Record<Party['game'], string> = { quiz: 'The quiz', six_degrees: 'Six degrees' }

/** Your latest games played taking turns: who won, and everyone's score. */
function Parties() {
  const parties = useParties()
  if (!parties.data?.length) return null
  return (
    <section className="space-y-3" aria-label="Parties">
      <h2 className="font-display text-lg font-semibold">Parties</h2>
      <ol className="grid gap-3 md:grid-cols-2">
        {parties.data.map((p) => (
          <li key={`${p.game}-${p.id}`} className="space-y-2 rounded-2xl border border-border bg-surface p-3">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <span className="font-semibold">{winnerLine(p.players, p.scores)}</span>
              <span className="text-xs text-muted">
                {GAME_NAMES[p.game]}
                {p.level ? ` · ${LEVELS.find(([l]) => l === p.level)?.[1] ?? p.level}` : ''} · {formatRelative(p.finished_at)}
              </span>
            </div>
            <PartyScores players={p.players} scores={p.scores} />
          </li>
        ))}
      </ol>
    </section>
  )
}

function Scores() {
  const [level, setLevel] = useState<QuizLevel | 'all'>('all')
  const board = useQuizLeaderboard(level === 'all' ? null : level)
  const options: [QuizLevel | 'all', ReactNode][] = [['all', 'All levels'], ...LEVELS]
  return (
    <section className="space-y-3" aria-label="The quiz’s scores">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="font-display text-lg font-semibold">The quiz’s scores</h2>
        <Segmented label="Level" value={level} options={options} onChange={setLevel} size="sm" />
      </div>
      {board.isPending ? (
        <Spinner />
      ) : board.isError ? (
        <Notice tone="error">{errorMessage(board.error)}</Notice>
      ) : board.data.length === 0 ? (
        <p className="text-sm text-muted">No scores yet{level === 'all' ? '' : ' at this level'}.</p>
      ) : (
        <ScoreRows rows={board.data} faded={board.isPlaceholderData} last="Right" share={(row) => share(row.correct, row.questions)} />
      )}
    </section>
  )
}

function DegreesScores() {
  const board = useSixDegreesLeaderboard()
  return (
    <section className="space-y-3" aria-label="Six degrees’ scores">
      <h2 className="font-display text-lg font-semibold">Six degrees’ scores</h2>
      {board.isPending ? (
        <Spinner />
      ) : board.isError ? (
        <Notice tone="error">{errorMessage(board.error)}</Notice>
      ) : board.data.length === 0 ? (
        <p className="text-sm text-muted">No scores yet.</p>
      ) : (
        <ScoreRows rows={board.data} faded={false} last="Reached" share={(row) => share(row.reached, row.rounds)} />
      )}
    </section>
  )
}

type ScoreRow = Pick<
  QuizLeaderboardRow,
  'user_id' | 'username' | 'thumb_url' | 'you' | 'points' | 'best_score' | 'last_score' | 'last_played_at'
>

/** A game's scoreboard: each player's points, best and latest game, and a share of their own. */
function ScoreRows<R extends ScoreRow>({
  rows,
  faded,
  last,
  share,
}: {
  rows: R[]
  faded: boolean
  last: string
  share: (row: R) => string
}) {
  return (
    <ol className={`space-y-2 ${faded ? 'opacity-70' : ''}`}>
      {rows.map((row, i) => (
        <li
          key={row.user_id}
          className={`flex flex-wrap items-center gap-x-6 gap-y-2 rounded-2xl border border-border p-3 ${row.you ? 'bg-accent/5' : 'bg-surface'}`}
        >
          <span className="w-7 text-center text-sm text-muted tabular-nums">{MEDALS[i] ?? i + 1}</span>
          <span className="flex min-w-0 flex-1 items-center gap-2">
            <Avatar url={row.thumb_url} name={row.username} />
            <span className="truncate font-medium">{row.username}</span>
            {row.you && <Badge tone="accent">You</Badge>}
          </span>
          <dl className="flex flex-wrap gap-x-6 gap-y-1 text-sm">
            <Stat label="Points" value={formatCount(row.points)} strong />
            <Stat label="Best game" value={formatCount(row.best_score)} />
            <Stat label="Latest game" value={<Latest row={row} />} />
            <Stat label={last} value={share(row)} />
          </dl>
        </li>
      ))}
    </ol>
  )
}

function share(some: number, of: number): string {
  if (!of) return '–'
  return `${Math.round((some / of) * 100)}% of ${formatCount(of)}`
}

function Latest({ row }: { row: ScoreRow }) {
  if (row.last_score === null || row.last_score === undefined) return '–'
  return (
    <>
      {formatCount(row.last_score)}
      {row.last_played_at && <span className="text-muted"> · {formatRelative(row.last_played_at)}</span>}
    </>
  )
}

function Stat({ label, value, strong = false }: { label: string; value: ReactNode; strong?: boolean }) {
  return (
    <div className="text-right">
      <dt className="text-xs text-muted">{label}</dt>
      <dd className={`tabular-nums ${strong ? 'font-display text-lg font-bold' : ''}`}>{value}</dd>
    </div>
  )
}
