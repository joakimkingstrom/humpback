import { useState, type ReactNode } from 'react'
import { Link } from 'react-router'
import { errorMessage } from '../api/client'
import {
  LEVELS,
  useQuizKinds,
  useQuizLeaderboard,
  useStartQuiz,
  type Quiz,
  type QuizKind,
  type QuizLeaderboardRow,
  type QuizLevel,
} from '../api/quiz'
import { useGameStats, type GameMode } from '../api/game'
import { unlockAudio } from '../audio'
import { buttonClass } from '../components/looks'
import { QuizGame } from '../components/QuizGame'
import { Segmented } from '../components/Segmented'
import { Tooltip } from '../components/Tooltip'
import { Avatar, Badge, Button, Card, Notice, PageTitle, Spinner } from '../components/ui'
import { useLibrary } from '../components/useLibrary'
import { formatCount, formatRelative } from '../format'
import { useStoredChoice } from '../storedChoice'

const LEVEL_KEYS = LEVELS.map(([l]) => l)
const LEVEL_HELP: Record<QuizLevel, string> = {
  easy: 'What you play most, and what’s best known.',
  medium: 'A mix of what you know and what you don’t play much.',
  hard: 'What you hardly play, and what’s less known.',
}

/** Each kind of question: its name, and what it needs (one, and more). */
const KINDS: Record<QuizKind, { name: string; one: string; more: string }> = {
  members: { name: 'Band members', one: 'band with its members listed', more: 'bands with their members listed' },
  album_year: { name: 'Albums and years', one: 'studio album with a year', more: 'studio albums with a year' },
  lyrics: { name: 'Lyrics', one: 'track with lyrics', more: 'tracks with lyrics' },
  country: { name: 'Where artists are from', one: 'country', more: 'countries' },
  started: { name: 'Years active', one: 'artist with their years active', more: 'artists with their years active' },
}

const MEDALS = ['🥇', '🥈', '🥉']

/** Play's Games: the quiz, Guess the intro, and the quiz's scores. */
export function GamesPage() {
  const { active, blocker } = useLibrary()
  if (blocker) return blocker
  return <Games libraryId={active!.id} />
}

function Games({ libraryId }: { libraryId: number }) {
  const [level, setLevel] = useStoredChoice<QuizLevel>('quiz-level', LEVEL_KEYS, 'medium')
  const [game, setGame] = useState<Quiz | null>(null)
  const start = useStartQuiz(libraryId)
  const play = () => start.mutate(level, { onSuccess: setGame })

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
      <PageTitle help="Games made from your library and what you play.">Games</PageTitle>
      <div className="grid gap-4 md:grid-cols-2">
        <Card
          title="The quiz"
          help="Ten questions about the music in your library, four choices each. A right answer gets 100 points, and up to 100 more for answering quickly."
        >
          <div className="space-y-4">
            <Segmented label="Level" value={level} options={LEVELS} onChange={setLevel} tips={LEVEL_HELP} />
            <QuizKinds libraryId={libraryId} />
            {start.isError && <Notice tone="error">{errorMessage(start.error)}</Notice>}
            <Button variant="primary" busy={start.isPending} onClick={play}>
              Start the quiz
            </Button>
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
      </div>
      <Scores />
    </div>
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
        return (
          <li key={k.kind}>
            <Tooltip content={tip}>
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
        <ol className={`space-y-2 ${board.isPlaceholderData ? 'opacity-70' : ''}`}>
          {board.data.map((row, i) => (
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
                <Stat label="Right" value={right(row)} />
              </dl>
            </li>
          ))}
        </ol>
      )}
    </section>
  )
}

function right(row: QuizLeaderboardRow): string {
  if (!row.questions) return '–'
  return `${Math.round((row.correct / row.questions) * 100)}% of ${formatCount(row.questions)}`
}

function Latest({ row }: { row: QuizLeaderboardRow }) {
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
