import { useEffect, useState, type ReactNode } from 'react'
import { errorMessage } from '../api/client'
import { useMe } from '../api/hooks'
import { useActiveServer } from '../api/library'
import { streamUrl, useLevels } from '../api/player'
import { usePlaylistSearch } from '../api/playlists'
import {
  useAnswerFollow,
  useAnswerHeavier,
  useAnswerHear,
  useDropOwnDial,
  useFollowResults,
  useHearResults,
  useHearStartOver,
  useHeavierResults,
  useInstruments,
  useInstrumentTracks,
  useMakeOwnDial,
  useNextFollow,
  useNextHear,
  useNextHeavier,
  useOwnDials,
  useSonicCompare,
  useAnalyser,
  useChooseAnalyser,
  useChooseSonicModel,
  useSonicModels,
  useSonicStatus,
  useSoundCurves,
  useStartOver,
  type FollowRound,
  type HearRound,
  type HeavierRound,
  type OwnDial,
  type SonicDial,
  type SonicKind,
  type SonicTrack,
} from '../api/sonic'
import { playClip, seekAudio, stopAudio, useAudioPosition } from '../audio'
import { SeekBar } from '../components/controls'
import { PlayButton } from '../components/PlayButton'
import { Along } from '../components/Along'
import { useConfirm } from '../components/Confirm'
import { fieldClass, iconButton } from '../components/looks'
import { Removable } from '../components/Removable'
import { SearchPick } from '../components/SearchPick'
import { Segmented } from '../components/Segmented'
import { Switch } from '../components/Switch'
import { Select } from '../components/Select'
import { Tooltip } from '../components/Tooltip'
import { Badge, Button, Card, Notice, Spinner } from '../components/ui'
import { formatAbout, formatCount, formatRelative, formatShare } from '../format'
import { useQueryClient } from '@tanstack/react-query'

/** Our sets of numbers for comparing tracks, as the analyser names them. */
const KINDS: [SonicKind, string][] = [
  ['effnet_track', 'EffNet, by track'],
  ['effnet', 'EffNet'],
  ['clap', 'CLAP'],
]
const KIND_TIPS: Record<SonicKind, string> = {
  effnet_track: 'Discogs-EffNet’s numbers trained to tell one track from another.',
  effnet: 'Discogs-EffNet’s general numbers, which its styles are read from.',
  clap: 'CLAP’s numbers: the model that matches sound to descriptions in words.',
}
/** One of those compared, by name: Plex, or one of our sets of numbers. */
function source(name: string): string {
  return name === 'plex' ? 'Plex' : (KINDS.find(([kind]) => kind === name)?.[1] ?? name)
}
const PROBLEMS: Record<string, string> = {
  'no-folder': 'The music folder isn’t set up (Settings → Library), so analysed files can’t be matched to the library’s tracks.',
  unreadable: 'The analyser’s results file couldn’t be read.',
  'newer-format': 'The analyser’s results file is from a newer humpback-sonic than this Humpback can read.',
}
type Level = 'quick' | 'good' | 'thorough'
const LEVELS: [Level, string][] = [
  ['quick', 'Quick'],
  ['good', 'Good'],
  ['thorough', 'Thorough'],
]
const LEVEL_TIPS: Record<Level, string> = {
  quick:
    'Where each track starts and ends, how loud it is, and a first idea of what it sounds like, from its loudest half-minute. About a quarter of the time.',
  good: 'The whole track, with every other ten seconds through the slower model. About four-fifths of the time.',
  thorough: 'Everything, every ten seconds: what the sound curve and the instruments need.',
}
/** As many tracks at once as can be asked for here (a core and about a gigabyte each). */
const MOST_JOBS = 16
const JOBS = [
  { value: 0, label: 'As many as fit' },
  ...Array.from({ length: MOST_JOBS }, (_, i) => ({ value: i + 1, label: String(i + 1) })),
]

/** What's asked of the analyser (admins): how much of each track it hears, whether everything
 * gets the quick level first, how many tracks at once; and how many tracks are at each level.
 * The worker writes the choices beside the analyser's results, where it looks before each
 * round, with the most played tracks to do first. */
export function Analyser() {
  const found = useAnalyser(true)
  const choose = useChooseAnalyser()
  if (found.isPending) return null
  if (found.isError) return <Notice tone="error">{errorMessage(found.error)}</Notice>
  const now = found.data
  const set = (patch: Partial<Pick<typeof now, 'level' | 'quick_first' | 'jobs'>>) =>
    choose.mutate({ level: now.level, quick_first: now.quick_first, jobs: now.jobs, ...patch })
  const levels = now.levels ?? {}
  // The analyser's own timings, once it has them: real times for this library.
  const timed = now.benchmark
  const at = Math.max(1, now.jobs ?? timed?.jobs ?? 1)
  const counted = LEVELS.filter(([level]) => levels[level])
  return (
    <Card title="Analyser">
      <div className="space-y-4 text-sm">
        {now.problem === 'read-only' && (
          <Notice tone="warn">
            The worker can’t write to the analyser’s folder, so these choices don’t reach it: mount the <code>sonic</code> volume without{' '}
            <code>:ro</code> in the worker (as <code>compose.yaml</code> has it now).
          </Notice>
        )}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <span>
            <span className="block font-medium">How much of each track it hears</span>
            <span className="block text-muted">
              {now.level
                ? 'Tracks already analysed at a lower level are done again.'
                : 'Not chosen here yet: it goes by how it was started.'}
            </span>
          </span>
          <Segmented<Level | ''>
            value={now.level ?? ''}
            options={LEVELS}
            tips={LEVEL_TIPS}
            onChange={(level) => level && set({ level })}
            label="How much of each track the analyser hears"
          />
        </div>
        {timed && (
          <p className="text-muted">
            On this machine, all {formatCount(timed.files)} tracks with {at} at once:{' '}
            {LEVELS.map(([level, name]) => `${name.toLowerCase()} ${formatAbout((timed.seconds[level] * timed.files) / at)}`).join(' · ')}.
            Timed on {timed.tracks} of your own tracks.
          </p>
        )}
        <div className="flex items-start justify-between gap-4">
          <span>
            <span id="sonic-quick-first" className="block font-medium">
              Quick first
            </span>
            <span className="block text-muted">
              Everything gets the quick level before anything gets a better one, so the whole library has starts, ends and a first idea of
              its sound early.
            </span>
          </span>
          <Switch on={now.quick_first === true} onChange={(on) => set({ quick_first: on })} labelledBy="sonic-quick-first" />
        </div>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <span>
            <span id="sonic-jobs" className="block font-medium">
              Tracks at once
            </span>
            <span className="block text-muted">A core and about a gigabyte of memory each.</span>
          </span>
          <Select value={now.jobs ?? 0} options={JOBS} onChange={(jobs) => set({ jobs: jobs || null })} labelledBy="sonic-jobs" size="sm" />
        </div>
        <p className="text-muted">
          {counted.length > 0
            ? `Analysed so far: ${counted.map(([level, name]) => `${formatCount(levels[level])} ${name.toLowerCase()}`).join(' · ')}.`
            : 'Nothing analysed yet.'}{' '}
          {(now.first ?? 0) > 0 && `The most played go first: ${formatCount(now.first ?? 0)} tracks are on its list. `}
          {now.looked_at && `Counted ${formatRelative(now.looked_at)}. `}A change reaches the analyser within a minute or two: it finishes
          the tracks in hand and starts again.
        </p>
        {choose.isError && <Notice tone="error">{errorMessage(choose.error)}</Notice>}
      </div>
    </Card>
  )
}

/** What each kind of numbers is for, in words. */
const MODEL_KINDS: Record<string, string> = {
  effnet_track: 'What sounds alike',
  effnet: 'What kind of music it is',
  clap: 'The dials and the map',
}

/** The models the numbers are by (admins). Numbers of different models can't be compared, so
 * the app goes by one for each kind; the others' numbers are kept, and going by another is
 * a choice here, with nothing analysed again. Not shown until there's a choice to make. */
export function AnalyserModels() {
  const found = useSonicModels()
  const choose = useChooseSonicModel()
  const kinds = (found.data ?? []).filter((kind) => kind.models.length > 1)
  if (kinds.length === 0) return null
  return (
    <Card title="Models">
      <div className="space-y-4 text-sm">
        <p className="text-muted">
          Tracks here have numbers by more than one model (from a newer analyser, or from other servers). The app goes by one at a time; the
          others are kept, so you can change back.
        </p>
        {kinds.map((kind) => (
          <div key={kind.kind} className="flex flex-wrap items-center justify-between gap-3">
            <span>
              <span id={`sonic-model-${kind.kind}`} className="block font-medium">
                {MODEL_KINDS[kind.kind] ?? kind.kind}
              </span>
              <span className="block text-muted">
                {kind.going_by && kind.chosen && kind.going_by !== kind.chosen
                  ? 'Changing: the numbers are being read again.'
                  : `Going by ${kind.going_by ?? 'none yet'}.`}
              </span>
            </span>
            <Select
              value={kind.chosen ?? ''}
              options={[
                { value: '', label: 'The one most tracks have' },
                ...kind.models.map((m) => ({ value: m.model, label: `${m.model} (${formatCount(m.tracks)} tracks)` })),
              ]}
              onChange={(model) => choose.mutate({ kind: kind.kind as 'effnet_track' | 'effnet' | 'clap', model: model || null })}
              labelledBy={`sonic-model-${kind.kind}`}
              size="sm"
            />
          </div>
        ))}
        {choose.isError && <Notice tone="error">{errorMessage(choose.error)}</Notice>}
      </div>
    </Card>
  )
}

/** The dial's sets of numbers, in words. */
const SETS: Record<string, string> = {
  measures: 'Measurements (loudness, bass, tempo, moods…)',
  clap: 'CLAP',
  effnet: 'EffNet, by track',
  all: 'All of them together',
  words: 'Not taught: the words at its two ends',
}
/** The dials taught by rounds, in words. */
type DialWords = { question: string; about: string; name: string; more: string; top: string; bottom: string }
const DIALS: Record<'heavy' | 'energy', DialWords> = {
  heavy: {
    question: 'Which is heavier?',
    about: 'Two tracks, both rock of some kind; say which is heavier.',
    name: 'soft-to-heavy',
    more: 'Heavier',
    top: 'The heaviest in the whole library',
    bottom: '…and the softest',
  },
  energy: {
    question: 'Which is more energetic?',
    about:
      'Two tracks of any kind; say which has more energy: faster, busier, more driven. A slow track can be heavy without being energetic.',
    name: 'calm-to-energetic',
    more: 'More energetic',
    top: 'The most energetic in the whole library',
    bottom: '…and the calmest',
  },
}
const CLIP_SECONDS = 20
/** The most dials of its own a server has, and artists that stand for one end of one. */
const MOST_DIALS = 8
const MOST_ARTISTS = 10
/** What the gate asks of the dial: this share of held-back answers agreed with. */
const DIAL_TARGET = 0.8

function name(track: SonicTrack): string {
  return track.artist ? `${track.artist} · ${track.title}` : track.title
}

/** Where a track's clip starts: in its middle, where it's most itself (not its intro). */
function middle(track: SonicTrack): number {
  return track.duration_ms ? Math.max(0, Math.min(track.duration_ms * 0.4, track.duration_ms - CLIP_SECONDS * 1000)) : 30_000
}

/** Play a track from `startMs`: for `seconds`, or until it's stopped. */
function playFrom(serverId: number, track: SonicTrack, startMs: number, seconds?: number) {
  void playClip(
    `track:${serverId}:${track.rating_key}`,
    { rating_key: track.rating_key, url: streamUrl(serverId, track.rating_key), start_ms: Math.round(startMs), quiet_intro: false },
    seconds,
  ).catch(() => undefined)
}

function Listen({ serverId, track, label }: { serverId: number; track: SonicTrack; label: string }) {
  return (
    <PlayButton
      serverId={serverId}
      ratingKey={track.rating_key}
      title={label}
      onPlay={() => playFrom(serverId, track, middle(track), CLIP_SECONDS)}
    />
  )
}

/** A bar to move about in a round's track: it plays on from wherever it's let go of. */
function Seek({ serverId, track, label }: { serverId: number; track: SonicTrack; label: string }) {
  const at = useAudioPosition(`track:${serverId}:${track.rating_key}`)
  const levels = useLevels(serverId, track.rating_key)
  const sound = useSoundCurves(serverId, track.rating_key)
  if (!track.duration_ms) return null
  return (
    <SeekBar
      label={`Position in ${label}`}
      seconds={at ?? middle(track) / 1000}
      length={track.duration_ms / 1000}
      levels={levels.data}
      sound={sound}
      onSeek={(seconds) => (at === null ? playFrom(serverId, track, seconds * 1000) : seekAudio(seconds))}
    />
  )
}

/** Flag one of a round's picks as an odd one (whatever the answer): until it's answered. */
function OddFlag({ on, label, locked, onChange }: { on: boolean; label: string; locked: boolean; onChange: (on: boolean) => void }) {
  return (
    <Tooltip content={on ? 'Flagged as an odd pick' : 'Flag as an odd pick'}>
      <button
        type="button"
        aria-label={`Flag ${label} as an odd pick`}
        aria-pressed={on}
        disabled={locked}
        onClick={() => onChange(!on)}
        className={`${iconButton} ${on ? 'text-accent! disabled:opacity-100!' : ''}`}
      >
        <svg
          viewBox="0 0 24 24"
          className="size-4"
          fill={on ? 'currentColor' : 'none'}
          stroke="currentColor"
          strokeWidth={2}
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden
        >
          <path d="M5 22V4M5 4h13l-3 4.5 3 4.5H5" />
        </svg>
      </button>
    </Tooltip>
  )
}

/** Throw away one listening test's answers: for trying it out before much is analysed. */
function StartOver({
  serverId,
  test,
  question,
  then,
}: {
  serverId: number
  test: 'follow' | SonicDial
  /** A dial's question, in words (the likeness rounds have their own). */
  question?: string
  then: () => void
}) {
  const startOver = useStartOver(serverId, test)
  const [ask, dialog] = useConfirm()
  return (
    <>
      <Button
        size="sm"
        variant="ghost"
        busy={startOver.isPending}
        onClick={() =>
          ask({
            title: 'Start over?',
            body:
              question === undefined
                ? 'All your “which sounds more like it?” answers are thrown away, for every set of numbers.'
                : `All your “${question.toLowerCase()}” answers are thrown away, and the dial with them.`,
            yes: 'Throw them away',
            danger: true,
            then: () => startOver.mutate(undefined, { onSuccess: then }),
          })
        }
      >
        Start over
      </Button>
      {startOver.isError && <Notice tone="error">{errorMessage(startOver.error)}</Notice>}
      {dialog}
    </>
  )
}

function percent(share: number): string {
  return `${Math.round(share * 100)}%`
}

export type SonicPartName = 'general' | 'training' | 'dials' | 'instruments'

/** Settings → Common → Sonic analysis, a page for each part: how far our own analysis has got
 * and what the analyser is asked to do; the rounds that teach it; the dials made up here;
 * and the instruments it hears. For the server's owner. */
export function SonicPart({ part }: { part: SonicPartName }) {
  const { active } = useActiveServer()
  const status = useSonicStatus(active?.id)
  const me = useMe()
  const [by, setBy] = useState<SonicKind>('effnet_track')
  useEffect(() => () => stopAudio(), [])
  if (!active || status.isPending) return <Spinner />
  if (!active.is_owner) return <Notice>This is for the server’s owner.</Notice>
  if (status.isError) return <Notice tone="error">{errorMessage(status.error)}</Notice>
  const found = status.data
  // A music folder has no Plex analysis to measure against: only the tests of its own.
  const own = active.kind === 'own'
  const compare = !own && (
    <div className="flex flex-wrap items-center gap-3">
      <Segmented value={by} options={KINDS} tips={KIND_TIPS} onChange={setBy} label="Compare tracks by" prefix="Compare by" />
    </div>
  )
  if (part === 'general')
    return (
      <div className="space-y-4">
        <p className="text-sm text-muted">
          {own ? (
            <>
              Humpback’s own sonic analysis (the <code>sonic</code> service): how much of the library it has listened to and what it’s asked
              to do. The dials and instruments it learns from your answers are on the pages beside this one.
            </>
          ) : (
            <>
              Humpback’s own sonic analysis (the <code>sonic</code> service), measured against Plex’s. Three things decide whether it’s good
              enough to build on: how much the two agree, which one you prefer when you can’t tell them apart, and whether a soft-to-heavy
              dial can learn your ear.
            </>
          )}
        </p>
        {me.data?.is_admin && <Analyser />}
        {me.data?.is_admin && <AnalyserModels />}
        <Card title="Analysis">
          {found.problem ? (
            <Notice tone="warn">{PROBLEMS[found.problem] ?? found.problem}</Notice>
          ) : !found.available ? (
            <p className="text-sm text-muted">
              No results yet. Start the analyser (<code>docker compose --profile sonic up -d</code>); the worker reads what it has found
              every hour.
            </p>
          ) : (
            <p className="text-sm">
              <span className="font-semibold tabular-nums">
                {formatCount(found.matched)} of {formatCount(found.tracks)}
              </span>{' '}
              tracks analysed ({formatShare(found.matched, found.tracks)})
              <span className="text-muted">
                {found.imported_at && ` · read ${formatRelative(found.imported_at)}`}
                {found.unreadable > 0 && ` · ${formatCount(found.unreadable)} files couldn’t be read`}
              </span>
            </p>
          )}
        </Card>
      </div>
    )
  if (!found.available)
    return <Notice>Nothing to go by yet: this fills in once the analyser has results (Sonic analysis → General).</Notice>
  if (part === 'training')
    return (
      <div className="space-y-4">
        {compare}
        {!own && <Follow key={`follow-${by}`} serverId={active.id} by={by} />}
        {(['heavy', 'energy'] as const).map((d) => (
          <Heavier key={d} serverId={active.id} dial={d} words={DIALS[d]} title={DIALS[d].question} collapsible={`sonic-train-${d}`} />
        ))}
      </div>
    )
  if (part === 'dials')
    return (
      <div className="space-y-4">
        <OwnDials serverId={active.id} />
        {compare}
        {!own && <Overlap serverId={active.id} by={by} />}
      </div>
    )
  return (
    <div className="space-y-4">
      <IsItThere serverId={active.id} />
      <Instruments serverId={active.id} />
    </div>
  )
}

function Overlap({ serverId, by }: { serverId: number; by: SonicKind }) {
  const [asked, setAsked] = useState(false)
  const compare = useSonicCompare(serverId, by, asked)
  const found = compare.data
  return (
    <Card title="How much they agree" collapsible="sonic-agree">
      <p className="mb-3 text-sm text-muted">
        For tracks whose nearest tracks were taken from Plex: of Plex’s 5 nearest, the share that’s among our 5 nearest too, and the same
        between every two of them. Only analysed tracks count, and a track of which Plex knows fewer than 5 is left out. A low number means
        different, not worse; the listening below says which is better.
      </p>
      {!asked ? (
        <Button onClick={() => setAsked(true)}>Work it out</Button>
      ) : compare.isPending ? (
        <Spinner />
      ) : compare.isError ? (
        <Notice tone="error">{errorMessage(compare.error)}</Notice>
      ) : !found || found.tracks === 0 ? (
        <p className="text-sm text-muted">Nothing to compare yet: no analysed track has Plex’s nearest tracks.</p>
      ) : (
        <div className="space-y-3 text-sm">
          <p>
            <span className="text-2xl font-bold tabular-nums">{percent(found.overlap)}</span>{' '}
            <span className="text-muted">of Plex’s nearest are ours too, over {formatCount(found.tracks)} tracks.</span>
          </p>
          <p className="text-muted">
            By the track’s own artist: {percent(found.plex_same_artist)} of Plex’s nearest, {percent(found.ours_same_artist)} of ours.
          </p>
          {found.pairs.length > 1 && (
            <table className="w-full max-w-md text-left tabular-nums">
              <thead className="text-xs text-muted">
                <tr>
                  <th className="py-1 font-medium">Between</th>
                  <th className="py-1 text-right font-medium">Agree</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {found.pairs.map((p) => (
                  <tr key={`${p.one}-${p.other}`}>
                    <td className="py-1">
                      {source(p.one)} and {source(p.other)}
                    </td>
                    <td className="py-1 text-right">{percent(p.overlap)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {found.genres.length > 0 && (
            <table className="w-full max-w-md text-left tabular-nums">
              <thead className="text-xs text-muted">
                <tr>
                  <th className="py-1 font-medium">Genre</th>
                  <th className="py-1 text-right font-medium">Tracks</th>
                  <th className="py-1 text-right font-medium">Agree</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {found.genres.slice(0, 25).map((g) => (
                  <tr key={g.genre}>
                    <td className="py-1">{g.genre}</td>
                    <td className="py-1 text-right text-muted">{formatCount(g.tracks)}</td>
                    <td className="py-1 text-right">{percent(g.overlap)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}
    </Card>
  )
}

function Follow({ serverId, by }: { serverId: number; by: SonicKind }) {
  const next = useNextFollow(serverId)
  const answer = useAnswerFollow(serverId)
  const results = useFollowResults(serverId, true)
  const [round, setRound] = useState<FollowRound | null>(null)
  const [nothing, setNothing] = useState(false)
  // Once answered: which of the two was ours.
  const [ours, setOurs] = useState<'first' | 'second' | null>(null)
  // The picks flagged as odd ones, sent with the answer.
  const [odd, setOdd] = useState<('first' | 'second')[]>([])
  const deal = () => {
    stopAudio()
    setOurs(null)
    setOdd([])
    next.mutate(by, {
      onSuccess: (found) => {
        setRound(found ?? null)
        setNothing(!found)
      },
    })
  }
  const pick = (which: 'first' | 'second' | 'both' | 'neither') => {
    if (!round) return
    stopAudio()
    answer.mutate({ id: round.id, pick: which, odd }, { onSuccess: (found) => setOurs(found.ours) })
  }
  const mine = results.data?.find((r) => r.by === by)
  // Neither says nothing about ours against Plex's; a tie that's good does.
  const decided = mine ? mine.ours + mine.plex + mine.both : 0
  const who = (which: 'first' | 'second') => (ours === null ? null : ours === which ? 'Ours' : 'Plex’s')
  return (
    <Card
      title="Which sounds more like it?"
      collapsible="sonic-train-like"
      action={mine ? <Badge>{formatCount(decided + mine.neither)} answered</Badge> : undefined}
    >
      <p className="mb-3 text-sm text-muted">
        A track, then two that should sound like it: one picked by Plex, one by ours. Judge the likeness, not which track you like more. You
        aren’t told which is which, or what they are, until you’ve answered. Never by the first track’s own artist. Tracks you’ve played and
        rated come up more often: they’re easier to judge. A few hundred answers give a clear result.
      </p>
      {next.isError && <Notice tone="error">{errorMessage(next.error)}</Notice>}
      {answer.isError && <Notice tone="error">{errorMessage(answer.error)}</Notice>}
      {nothing && (
        <p className="text-sm text-muted">Nothing to ask about yet: no analysed track has Plex’s nearest tracks and ours, differing.</p>
      )}
      {!round ? (
        !nothing && (
          <Button variant="primary" busy={next.isPending} onClick={deal}>
            Start
          </Button>
        )
      ) : (
        <div className="space-y-3">
          <div className="flex items-center gap-3">
            <Listen serverId={serverId} track={round.track} label={name(round.track)} />
            <div className="min-w-0 flex-1">
              <p className="text-xs text-muted">The track</p>
              <p className="truncate font-medium">{name(round.track)}</p>
              <Seek serverId={serverId} track={round.track} label={name(round.track)} />
            </div>
          </div>
          {(['first', 'second'] as const).map((which) => (
            <div key={which} className="flex items-center gap-3 pl-6">
              <Listen serverId={serverId} track={round[which]} label={`the ${which} track`} />
              <div className="min-w-0 flex-1">
                <p className="truncate">{ours === null ? (which === 'first' ? 'The first' : 'The second') : name(round[which])}</p>
                <Seek serverId={serverId} track={round[which]} label={`the ${which} track`} />
              </div>
              <OddFlag
                on={odd.includes(which)}
                label={`the ${which} track`}
                locked={ours !== null}
                onChange={(on) => setOdd(on ? [...odd, which] : odd.filter((o) => o !== which))}
              />
              {who(which) && <Badge tone={ours === which ? 'accent' : 'muted'}>{who(which)}</Badge>}
            </div>
          ))}
          {ours === null ? (
            <div className="flex flex-wrap gap-2 pt-1">
              <Button busy={answer.isPending} onClick={() => pick('first')}>
                The first sounds more like it
              </Button>
              <Button busy={answer.isPending} onClick={() => pick('second')}>
                The second sounds more like it
              </Button>
              <Button busy={answer.isPending} onClick={() => pick('both')}>
                Equally good
              </Button>
              <Button variant="ghost" busy={answer.isPending} onClick={() => pick('neither')}>
                Neither, or can’t say
              </Button>
            </div>
          ) : (
            <Button variant="primary" busy={next.isPending} onClick={deal}>
              Next
            </Button>
          )}
        </div>
      )}
      {mine && decided + mine.neither > 0 && (
        <div className="mt-4 space-y-2 border-t border-border pt-3 text-sm">
          <p>
            <span className="font-semibold tabular-nums">Ours {formatCount(mine.ours)}</span> ·{' '}
            <span className="tabular-nums">Plex’s {formatCount(mine.plex)}</span> ·{' '}
            <span className="tabular-nums">equally good {formatCount(mine.both)}</span> ·{' '}
            <span className="tabular-nums text-muted">neither {formatCount(mine.neither)}</span>
            {decided > 0 && (
              <span className="text-muted">
                {' '}
                · ours as good or better in {percent((mine.ours + mine.both) / decided)}, leaving out neither
              </span>
            )}
          </p>
          {mine.ours_odd + mine.plex_odd > 0 && (
            <div>
              <p className="tabular-nums">
                Odd picks: ours {formatCount(mine.ours_odd)} · Plex’s {formatCount(mine.plex_odd)}
              </p>
              <ul className="mt-1 space-y-0.5 text-muted">
                {mine.odd.map((o, i) => (
                  <li key={i} className="truncate">
                    <span className="text-text">{o.whose === 'ours' ? 'Ours' : 'Plex’s'}:</span> {name(o.pick)} after {name(o.track)}
                  </li>
                ))}
              </ul>
            </div>
          )}
          <StartOver
            serverId={serverId}
            test="follow"
            then={() => {
              stopAudio()
              setRound(null)
              setOurs(null)
            }}
          />
          {mine.genres.length > 0 && (
            <table className="w-full max-w-md text-left tabular-nums">
              <thead className="text-xs text-muted">
                <tr>
                  <th className="py-1 font-medium">Genre</th>
                  <th className="py-1 text-right font-medium">Ours</th>
                  <th className="py-1 text-right font-medium">Plex’s</th>
                  <th className="py-1 text-right font-medium">Equally good</th>
                  <th className="py-1 text-right font-medium">Neither</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {mine.genres.slice(0, 25).map((g) => (
                  <tr key={g.genre}>
                    <td className="py-1">{g.genre}</td>
                    <td className="py-1 text-right">{formatCount(g.ours)}</td>
                    <td className="py-1 text-right">{formatCount(g.plex)}</td>
                    <td className="py-1 text-right">{formatCount(g.both)}</td>
                    <td className="py-1 text-right text-muted">{formatCount(g.neither)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}
    </Card>
  )
}

/** A dial's two ends as it stands: the tracks it puts at each. */
function Ends({ serverId, words, dial }: { serverId: number; words: DialWords; dial: { heaviest: SonicTrack[]; softest: SonicTrack[] } }) {
  return (
    <>
      <div className="grid gap-4 sm:grid-cols-2">
        {(
          [
            [words.top, dial.heaviest],
            [words.bottom, dial.softest],
          ] as const
        ).map(([title, tracks]) => (
          <div key={title} className="min-w-0">
            <p className="mb-1 text-xs text-muted">{title}</p>
            <ul className="space-y-1">
              {tracks.map((t) => (
                <li key={t.rating_key} className="flex items-center gap-2">
                  <Listen serverId={serverId} track={t} label={name(t)} />
                  <span className="truncate">{name(t)}</span>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
      <p className="text-xs text-muted">Out of a few thousand tracks drawn at random, so the lists change each time.</p>
    </>
  )
}

/** One dial's rounds, and the dial as the answers have taught it. */
function Heavier({
  serverId,
  dial: which,
  words,
  title,
  extra,
  collapsible,
}: {
  serverId: number
  dial: SonicDial
  words: DialWords
  title: string
  /** More for the card's corner (taking one of the server's own dials away). */
  extra?: ReactNode
  /** Closed until opened (Model training's cards), remembered under this name. */
  collapsible?: string
}) {
  const qc = useQueryClient()
  const next = useNextHeavier(serverId, which)
  const answer = useAnswerHeavier(serverId)
  const [round, setRound] = useState<HeavierRound | null>(null)
  const [nothing, setNothing] = useState(false)
  const [answered, setAnswered] = useState(0)
  // The dial is worked out when asked for (and again every ten answers): it takes a moment.
  const [shown, setShown] = useState(false)
  const results = useHeavierResults(serverId, which, shown)
  const deal = () => {
    stopAudio()
    next.mutate(undefined, {
      onSuccess: (found) => {
        setRound(found ?? null)
        setNothing(!found)
      },
    })
  }
  const pick = (chosen: 'a' | 'b' | 'same') => {
    if (!round) return
    answer.mutate(
      { id: round.id, pick: chosen },
      {
        onSuccess: () => {
          const count = answered + 1
          setAnswered(count)
          if (shown && count % 10 === 0) void qc.invalidateQueries({ queryKey: ['sonic', serverId, 'heavier', which] })
          deal()
        },
      },
    )
  }
  const dial = results.data
  const best = dial?.sets.find((s) => s.name === dial.best)
  const busy = answer.isPending || next.isPending
  return (
    <Card
      title={title}
      collapsible={collapsible}
      action={
        answered > 0 || extra ? (
          <span className="flex items-center gap-2">
            {answered > 0 && <Badge>{formatCount(answered)} answered now</Badge>}
            {extra}
          </span>
        ) : undefined
      }
    >
      <p className="mb-3 text-sm text-muted">
        {words.about} Your answers teach a {words.name} dial, and the dial is good enough when it agrees with {percent(DIAL_TARGET)} of the
        answers it wasn’t taught with. A few hundred answers should do.
      </p>
      {next.isError && <Notice tone="error">{errorMessage(next.error)}</Notice>}
      {answer.isError && <Notice tone="error">{errorMessage(answer.error)}</Notice>}
      {nothing && <p className="text-sm text-muted">Nothing to ask about yet: fewer than two tracks are analysed.</p>}
      {!round ? (
        !nothing && (
          <Button variant="primary" busy={next.isPending} onClick={deal}>
            Start
          </Button>
        )
      ) : (
        <div className="space-y-3">
          {(['a', 'b'] as const).map((side) => (
            <div key={side} className="flex items-center gap-3">
              <Listen serverId={serverId} track={round[side]} label={name(round[side])} />
              <div className="min-w-0 flex-1">
                <p className="truncate font-medium">{name(round[side])}</p>
                {round[side].album && <p className="truncate text-xs text-muted">{round[side].album}</p>}
                <Seek serverId={serverId} track={round[side]} label={name(round[side])} />
              </div>
              <Button busy={busy} onClick={() => pick(side)}>
                {words.more}
              </Button>
            </div>
          ))}
          <div className="flex flex-wrap gap-2">
            <Button variant="ghost" busy={busy} onClick={() => pick('same')}>
              About the same
            </Button>
            {/* (A new pair: the one left unanswered is dropped, and teaches nothing.) */}
            <Button variant="ghost" busy={busy} onClick={deal}>
              Skip
            </Button>
          </div>
        </div>
      )}
      <div className="mt-4 space-y-3 border-t border-border pt-3 text-sm">
        <StartOver
          serverId={serverId}
          test={which}
          question={words.question}
          then={() => {
            stopAudio()
            setRound(null)
            setAnswered(0)
          }}
        />
        {!shown ? (
          <Button size="sm" onClick={() => setShown(true)}>
            Show the dial so far
          </Button>
        ) : results.isPending ? (
          <Spinner />
        ) : results.isError ? (
          <Notice tone="error">{errorMessage(results.error)}</Notice>
        ) : dial?.guess ? (
          <>
            <p className="text-muted">
              A first guess, from {dial.guess_from === 'words' ? 'the words at its two ends' : 'the artists you gave it'}
              {dial.placed > 0
                ? `: ${formatCount(dial.placed)} tracks have their place on it.`
                : ': the tracks get their places on it within the hour.'}{' '}
              Nothing says how good it is until {formatCount(dial.needed)} answers name a track ({formatCount(dial.decided)} so far); from
              then on it has to agree with 75% of them to stay in use.
            </p>
            <Ends serverId={serverId} words={words} dial={dial} />
          </>
        ) : dial && !best ? (
          <p className="text-muted">
            {formatCount(dial.decided)} of the {formatCount(dial.needed)} answers naming a track that the dial needs before it says
            anything.
          </p>
        ) : (
          dial &&
          best && (
            <>
              <p>
                <span className="text-2xl font-bold tabular-nums">{percent(best.agreement)}</span>{' '}
                <span className="text-muted">
                  of held-back answers agreed with, after {formatCount(dial.answers)} answers ({formatCount(dial.decided)} naming a track).
                </span>{' '}
                <Badge tone={best.agreement >= DIAL_TARGET ? 'ok' : 'warn'}>
                  {best.agreement >= DIAL_TARGET ? 'Good enough' : `Needs ${percent(DIAL_TARGET)}`}
                </Badge>
              </p>
              <p className="text-muted">
                {dial.placed > 0
                  ? `In use: ${formatCount(dial.placed)} tracks have their place on it, worked out again every hour.`
                  : 'Not in use yet: the library’s tracks get their places on it within the hour, once it agrees with 75%.'}
              </p>
              <table className="w-full max-w-md text-left tabular-nums">
                <thead className="text-xs text-muted">
                  <tr>
                    <th className="py-1 font-medium">Taught from</th>
                    <th className="py-1 text-right font-medium">Agrees</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {dial.sets.map((s) => (
                    <tr key={s.name} className={s.name === dial.best ? 'font-semibold' : ''}>
                      <td className="py-1">{SETS[s.name] ?? s.name}</td>
                      <td className="py-1 text-right">{percent(s.agreement)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <Ends serverId={serverId} words={words} dial={dial} />
            </>
          )
        )}
      </div>
    </Card>
  )
}

type PickedArtist = { key: number; name: string }

/** The artists that stand for one end of a new dial. */
function EndArtists({
  serverId,
  end,
  chosen,
  taken,
  onChange,
}: {
  serverId: number
  end: string
  chosen: PickedArtist[]
  /** Artists already standing for either end. */
  taken: Set<number>
  onChange: (artists: PickedArtist[]) => void
}) {
  const [q, setQ] = useState('')
  const search = usePlaylistSearch(serverId, q.trim())
  return (
    <div className="space-y-1.5">
      {chosen.length > 0 && (
        <ul className="flex flex-wrap gap-1.5">
          {chosen.map((a) => (
            <Removable key={a.key} label={`Remove ${a.name}`} onRemove={() => onChange(chosen.filter((x) => x.key !== a.key))}>
              {a.name}
            </Removable>
          ))}
        </ul>
      )}
      {chosen.length < MOST_ARTISTS && (
        <SearchPick
          placeholder={`Add an artist that sounds ${end}…`}
          query={q}
          onQuery={setQ}
          found={(search.data?.artists ?? []).filter((a) => !taken.has(a.rating_key)).map((a) => ({ key: a.rating_key, label: a.title }))}
          loading={search.isFetching}
          onPick={(f) => {
            onChange([...chosen, { key: f.key, name: f.label }])
            setQ('')
          }}
        />
      )}
    </div>
  )
}

/** What one of the server's own dials asks, in words. */
function ownWords(dial: OwnDial): DialWords {
  const [low, high] = [dial.low.toLowerCase(), dial.high.toLowerCase()]
  return {
    question: `Which is more ${high}?`,
    about: `Two tracks of any kind; say which is more ${high}, and less ${low}.`,
    name: `${low}-to-${high}`,
    more: `More ${high}`,
    top: `The most ${high} in the whole library`,
    bottom: `…and the most ${low}`,
  }
}

/** Dials the owner makes up, beside the two everyone has: two ends with names, started off
 * from a few artists for each and taught by rounds like the others. */
function OwnDials({ serverId }: { serverId: number }) {
  const dials = useOwnDials(serverId)
  const make = useMakeOwnDial(serverId)
  const drop = useDropOwnDial(serverId)
  const [ask, dialog] = useConfirm()
  const [low, setLow] = useState('')
  const [high, setHigh] = useState('')
  const [lowArtists, setLowArtists] = useState<PickedArtist[]>([])
  const [highArtists, setHighArtists] = useState<PickedArtist[]>([])
  const taken = new Set([...lowArtists, ...highArtists].map((a) => a.key))
  const made = dials.data ?? []
  const ready = low.trim() !== '' && high.trim() !== '' && low.trim().toLowerCase() !== high.trim().toLowerCase()
  const ends = [
    { id: 'low', label: 'One end', hint: 'Dark', value: low, set: setLow, artists: lowArtists, setArtists: setLowArtists },
    { id: 'high', label: 'The other end', hint: 'Bright', value: high, set: setHigh, artists: highArtists, setArtists: setHighArtists },
  ]
  return (
    <>
      <Card title="Dials of your own">
        <p className="mb-3 text-sm text-muted">
          Make up a dial: name its two ends, and give each a few artists that sound like it if you like. With artists at both ends it has a
          first guess straight away; without, it gets one from the two names within a couple of hours. Your answers then teach it properly,
          as with the two on Model training.
        </p>
        {dials.isError && <Notice tone="error">{errorMessage(dials.error)}</Notice>}
        {made.length >= MOST_DIALS ? (
          <p className="text-sm text-muted">That’s as many as a server has: {MOST_DIALS}. Delete one to make another.</p>
        ) : (
          <form
            className="space-y-3"
            onSubmit={(e) => {
              e.preventDefault()
              if (!ready) return
              make.mutate(
                {
                  low: low.trim(),
                  high: high.trim(),
                  low_artists: lowArtists.map((a) => a.key),
                  high_artists: highArtists.map((a) => a.key),
                },
                {
                  onSuccess: () => {
                    setLow('')
                    setHigh('')
                    setLowArtists([])
                    setHighArtists([])
                  },
                },
              )
            }}
          >
            <div className="grid gap-4 sm:grid-cols-2">
              {ends.map((end) => (
                <div key={end.id} className="min-w-0 space-y-1.5">
                  <label className="block text-sm">
                    <span className="mb-1 block">{end.label}</span>
                    <input
                      value={end.value}
                      maxLength={24}
                      placeholder={end.hint}
                      onChange={(e) => end.set(e.target.value)}
                      className={`w-full max-w-md ${fieldClass}`}
                    />
                  </label>
                  <EndArtists
                    serverId={serverId}
                    end={end.value.trim().toLowerCase() || 'like this end'}
                    chosen={end.artists}
                    taken={taken}
                    onChange={end.setArtists}
                  />
                </div>
              ))}
            </div>
            <Button type="submit" variant="primary" busy={make.isPending} disabled={!ready}>
              Make the dial
            </Button>
            {make.isError && <Notice tone="error">{errorMessage(make.error)}</Notice>}
          </form>
        )}
        {drop.isError && <Notice tone="error">{errorMessage(drop.error)}</Notice>}
      </Card>
      {made.map((dial) => (
        <Heavier
          key={dial.slug}
          serverId={serverId}
          dial={dial.slug}
          words={ownWords(dial)}
          title={`${dial.low} to ${dial.high}`}
          extra={
            <Tooltip content="Delete this dial">
              <button
                type="button"
                aria-label={`Delete the ${dial.low} to ${dial.high} dial`}
                disabled={drop.isPending}
                className={iconButton}
                onClick={() =>
                  ask({
                    title: 'Delete this dial?',
                    body: `The ${dial.low.toLowerCase()}-to-${dial.high.toLowerCase()} dial goes, with every answer given for it and the tracks’ places on it.`,
                    yes: 'Delete it',
                    danger: true,
                    then: () => drop.mutate(dial.slug),
                  })
                }
              >
                <svg
                  viewBox="0 0 24 24"
                  className="size-4"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth={2}
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  aria-hidden
                >
                  <path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3" />
                </svg>
              </button>
            </Tooltip>
          }
        />
      ))}
      {dialog}
    </>
  )
}

/** Where an instrument is heard along a track: a mark for every ten seconds, stronger the
 * clearer it is there. */
/** Which instruments the analysis hears, and in which tracks: its own guess from words, to be
 * checked by ear before anything is built on it. */
function Instruments({ serverId }: { serverId: number }) {
  const found = useInstruments(serverId)
  const [picked, setPicked] = useState<string | null>(null)
  const instruments = found.data ?? []
  const chosen = picked ?? instruments.find((i) => i.name === 'Hammond organ')?.name ?? instruments[0]?.name ?? null
  const tracks = useInstrumentTracks(serverId, chosen)
  return (
    <Card title="Instruments list">
      <p className="mb-3 text-sm text-muted">
        The analysis’s own guess at where each instrument plays, from words alone (nobody has told it what’s right yet). Listen to what it
        finds: each track plays from where it hears the instrument most clearly. It’s worked out every hour, once the analyser has fetched
        its words (a 500 MB download, once).
      </p>
      {found.isPending ? (
        <Spinner />
      ) : instruments.length === 0 || chosen === null ? (
        <p className="text-sm text-muted">
          Nothing yet: the analyser hasn’t worked out the instruments’ words, or the worker hasn’t read them.
        </p>
      ) : (
        <div className="space-y-3 text-sm">
          <Select
            label="Instrument"
            value={chosen}
            options={instruments.map((i) => ({ value: i.name, label: `${i.name} · ${formatCount(i.tracks)} tracks` }))}
            onChange={setPicked}
          />
          {tracks.isPending ? (
            <Spinner />
          ) : (tracks.data ?? []).length === 0 ? (
            <p className="text-muted">It doesn’t hear this one in a fifth or more of any track.</p>
          ) : (
            <ul className="space-y-1">
              {(tracks.data ?? []).map((t) => {
                // From its clearest stretch (each is ten seconds).
                const clearest = Math.max(0, [...t.along].indexOf([...t.along].sort().at(-1) ?? '0'))
                return (
                  <li key={t.track.rating_key} className="flex items-center gap-2">
                    <PlayButton
                      serverId={serverId}
                      ratingKey={t.track.rating_key}
                      title={name(t.track)}
                      onPlay={() => playFrom(serverId, t.track, clearest * 10_000, CLIP_SECONDS)}
                    />
                    <span className="min-w-0 flex-[2] truncate">{name(t.track)}</span>
                    <Along along={t.along} label={`Where it’s heard in ${name(t.track)}`} />
                    <span className="w-10 shrink-0 text-right text-xs text-muted tabular-nums">{percent(t.share)}</span>
                  </li>
                )
              })}
            </ul>
          )}
        </div>
      )}
    </Card>
  )
}

/** Is it there? Ten seconds of a track and an instrument: say whether you hear it. The
 * stretches are picked as contrasts (what the analysis is sure of, what's at the edge, where
 * it hears other instruments, anywhere), and the answers say how often it's right. */
function IsItThere({ serverId }: { serverId: number }) {
  const instruments = useInstruments(serverId).data ?? []
  const [picked, setPicked] = useState<string | null>(null)
  const chosen = picked ?? instruments.find((i) => i.name === 'Hammond organ')?.name ?? instruments[0]?.name ?? null
  if (chosen === null) return null
  return (
    <Card title="Instruments tuning">
      <p className="mb-3 text-sm text-muted">
        Ten seconds of a track: do you hear the instrument in them? It asks about stretches it’s sure of, stretches it’s in two minds about,
        stretches where it hears another instrument, and stretches from anywhere, one from a track. Your answers say how often it’s right,
        and are kept to teach it with.
      </p>
      <div className="space-y-3 text-sm">
        <div>
          <Select
            label="Instrument to listen for"
            value={chosen}
            options={instruments.map((i) => ({ value: i.name, label: i.name }))}
            onChange={(to) => {
              stopAudio()
              setPicked(to)
            }}
          />
        </div>
        <HearRounds key={chosen} serverId={serverId} instrument={chosen} />
      </div>
    </Card>
  )
}

function HearRounds({ serverId, instrument }: { serverId: number; instrument: string }) {
  const next = useNextHear(serverId, instrument)
  const answer = useAnswerHear(serverId, instrument)
  const startOver = useHearStartOver(serverId, instrument)
  const results = useHearResults(serverId, instrument)
  const [ask, dialog] = useConfirm()
  const [round, setRound] = useState<HearRound | null>(null)
  const [nothing, setNothing] = useState(false)
  // What the analysis had made of the last stretch answered, and what you said.
  const [last, setLast] = useState<{ heard: boolean; said: boolean } | null>(null)
  const listen = (found: HearRound) => playFrom(serverId, found.track, found.start_ms, found.seconds)
  const deal = () => {
    stopAudio()
    next.mutate(undefined, {
      onSuccess: (found) => {
        setRound(found ?? null)
        setNothing(!found)
        // (It plays at once: the press that asked for it lets it.)
        if (found) listen(found)
      },
    })
  }
  const say = (heard: boolean) => {
    if (!round) return
    answer.mutate(
      { id: round.id, heard },
      {
        onSuccess: ({ said }) => {
          setLast({ heard, said })
          deal()
        },
      },
    )
  }
  const busy = answer.isPending || next.isPending
  const tally = results.data
  const answered = tally ? tally.said_yes + tally.said_no : 0
  return (
    <>
      {next.isError && <Notice tone="error">{errorMessage(next.error)}</Notice>}
      {answer.isError && <Notice tone="error">{errorMessage(answer.error)}</Notice>}
      {nothing && <p className="text-muted">Nothing left to ask about: you’ve had a stretch of every analysed track.</p>}
      {!round ? (
        !nothing && (
          <Button variant="primary" busy={next.isPending} onClick={deal}>
            Start
          </Button>
        )
      ) : (
        <div className="space-y-3">
          <div className="flex items-center gap-3">
            <PlayButton
              serverId={serverId}
              ratingKey={round.track.rating_key}
              title={`these ten seconds of ${name(round.track)}`}
              onPlay={() => listen(round)}
            />
            <div className="min-w-0 flex-1">
              <p className="truncate font-medium">{name(round.track)}</p>
              <p className="truncate text-xs text-muted">
                {[round.track.album, `ten seconds from ${clock(round.start_ms)}`].filter(Boolean).join(' · ')}
              </p>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <span>Do you hear {instrument}?</span>
            <Button busy={busy} onClick={() => say(true)}>
              Yes
            </Button>
            <Button busy={busy} onClick={() => say(false)}>
              No
            </Button>
            {/* (Another stretch: the one left unanswered is dropped.) */}
            <Button variant="ghost" busy={busy} onClick={deal}>
              Can’t tell
            </Button>
          </div>
        </div>
      )}
      {last && (
        <p className="text-muted" role="status">
          Last one: you said {last.heard ? 'yes' : 'no'}, and the analysis had said {last.said ? 'yes' : 'no'}.
        </p>
      )}
      {tally && answered > 0 && (
        <div className="space-y-1 border-t border-border pt-3">
          <p>
            Where it said yes, you heard it in {formatCount(tally.right_yes)} of {formatCount(tally.said_yes)}
            {tally.said_yes > 0 && ` (${percent(tally.right_yes / tally.said_yes)})`}.
          </p>
          <p>
            Where it said no, you heard it in {formatCount(tally.missed)} of {formatCount(tally.said_no)}
            {tally.said_no > 0 && ` (${percent(tally.missed / tally.said_no)})`}.
          </p>
          <Button
            size="sm"
            variant="ghost"
            busy={startOver.isPending}
            onClick={() =>
              ask({
                title: 'Start over?',
                body: `All your answers about ${instrument} are thrown away.`,
                yes: 'Throw them away',
                danger: true,
                then: () =>
                  startOver.mutate(undefined, {
                    onSuccess: () => {
                      stopAudio()
                      setRound(null)
                      setNothing(false)
                      setLast(null)
                    },
                  }),
              })
            }
          >
            Start over
          </Button>
          {startOver.isError && <Notice tone="error">{errorMessage(startOver.error)}</Notice>}
        </div>
      )}
      {dialog}
    </>
  )
}

/** A place in a track, as 1:20. */
function clock(ms: number): string {
  const s = Math.floor(ms / 1000)
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`
}
