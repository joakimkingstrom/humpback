import { MOST_PLAYERS, medal, namesProblem, playerNames, ranked, winnerLine, type Players } from '../api/parties'
import { formatCount } from '../format'
import { fieldClass, iconButton } from './looks'
import { Segmented } from './Segmented'
import { Tooltip } from './Tooltip'
import { Button, Card } from './ui'

/**
 * Taking turns (Play → Games): two to six players on one screen, each with their own questions
 * or rounds. Their names are kept in this browser; games played this way count among the
 * parties, not on the scoreboards.
 */
export function PlayersCard({ players, onChange }: { players: Players; onChange: (next: Players) => void }) {
  const names = players.names
  const problem = players.on ? namesProblem(playerNames(players)) : null
  const set = (i: number, name: string) => onChange({ ...players, names: names.map((n, k) => (k === i ? name : n)) })
  return (
    <Card
      title="Players"
      help="Take turns on one screen: each player gets their own questions or rounds, and their own score. Games played taking turns show under Parties, not on the scoreboards."
    >
      <div className="space-y-3">
        <Segmented
          label="Players"
          value={players.on ? 'turns' : 'alone'}
          options={[
            ['alone', 'Just me'],
            ['turns', 'Take turns'],
          ]}
          onChange={(v) => onChange({ ...players, on: v === 'turns' })}
        />
        {players.on && (
          <>
            <ol className="grid gap-2 sm:grid-cols-2" aria-label="Who plays, in order">
              {names.map((name, i) => (
                <li key={i} className="flex items-center gap-2">
                  <span className="w-4 shrink-0 text-right text-xs tabular-nums text-muted" aria-hidden>
                    {i + 1}
                  </span>
                  <input
                    value={name}
                    maxLength={30}
                    onChange={(e) => set(i, e.target.value)}
                    placeholder={`Player ${i + 1}`}
                    aria-label={`Player ${i + 1}`}
                    autoComplete="off"
                    className={`${fieldClass} min-w-0 flex-1`}
                  />
                  {names.length > 2 && (
                    <Tooltip content={`Take ${name.trim() || `player ${i + 1}`} out`}>
                      <button
                        type="button"
                        className={iconButton}
                        aria-label={`Take ${name.trim() || `player ${i + 1}`} out`}
                        onClick={() => onChange({ ...players, names: names.filter((_, k) => k !== i) })}
                      >
                        <CrossIcon />
                      </button>
                    </Tooltip>
                  )}
                </li>
              ))}
            </ol>
            <div className="flex items-center gap-3">
              {names.length < MOST_PLAYERS && (
                <Tooltip content="Add a player (six at most)">
                  <button
                    type="button"
                    className={iconButton}
                    aria-label="Add a player"
                    onClick={() => onChange({ ...players, names: [...names, ''] })}
                  >
                    <PlusIcon />
                  </button>
                </Tooltip>
              )}
              {problem && <p className="text-sm text-warn">{problem}</p>}
            </div>
          </>
        )}
      </div>
    </Card>
  )
}

/** The players by score, the most first, with medals for the top three places. */
export function PartyScores({ players, scores, big = false }: { players: string[]; scores: number[]; big?: boolean }) {
  return (
    <ol className={`mx-auto w-full max-w-sm divide-y divide-border ${big ? 'text-lg' : 'text-sm'}`} aria-label="The scores">
      {ranked(players, scores).map((r) => (
        <li key={r.name} className="flex items-center gap-3 py-1.5">
          <span className="w-7 text-center" aria-label={`Place ${r.place}`}>
            {r.score > 0 && (medal(r) ?? <span className="tabular-nums text-muted">{r.place}</span>)}
          </span>
          <span className="min-w-0 flex-1 truncate text-left font-semibold">{r.name}</span>
          <span className="tabular-nums">{formatCount(r.score)}</span>
        </li>
      ))}
    </ol>
  )
}

/**
 * Between turns: whose turn it is next, the scores so far, and Ready, so the clock only starts
 * once the next player has the screen.
 */
export function Handover({
  name,
  players,
  scores,
  first,
  onReady,
}: {
  name: string
  players: string[]
  scores: number[]
  /** The game's first turn: no scores yet. */
  first: boolean
  onReady: () => void
}) {
  return (
    <section aria-label={`${name}'s turn`} className="mx-auto max-w-md space-y-6 py-6 text-center">
      <div className="space-y-1">
        <p className="text-sm uppercase tracking-wider text-muted">{first ? 'First up' : 'Next up'}</p>
        <h2 className="font-display text-4xl font-bold">{name}</h2>
        <p className="text-muted">Hand it to {name}. The clock starts on Ready (or Enter).</p>
      </div>
      <Button variant="primary" size="none" className="px-10 py-4 text-lg" onClick={onReady}>
        Ready
      </Button>
      {!first && <PartyScores players={players} scores={scores} />}
    </section>
  )
}

/** The end of a game taken in turns: who won, and everyone's score. */
export function PartyOver({
  title,
  players,
  scores,
  onAgain,
  onClose,
}: {
  title: string
  players: string[]
  scores: number[]
  onAgain: () => void
  onClose: () => void
}) {
  return (
    <section aria-label="The scores" className="mx-auto max-w-xl space-y-6 text-center">
      <p className="text-sm uppercase tracking-wider text-muted">{title}</p>
      <p className="font-display text-5xl font-bold">{winnerLine(players, scores)}</p>
      <PartyScores players={players} scores={scores} big />
      <div className="flex justify-center gap-3">
        <Button variant="primary" onClick={onAgain}>
          Play again
        </Button>
        <Button onClick={onClose}>Back to Games</Button>
      </div>
    </section>
  )
}

function CrossIcon() {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" aria-hidden className="size-4">
      <path d="M6 6l12 12M18 6 6 18" />
    </svg>
  )
}

function PlusIcon() {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" aria-hidden className="size-5">
      <path d="M12 5v14M5 12h14" />
    </svg>
  )
}
