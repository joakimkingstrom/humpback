import { useEffect, useState, type ReactNode } from 'react'
import { errorMessage } from '../api/client'
import { useMe } from '../api/hooks'
import { useActiveLibrary } from '../api/library'
import { streamUrl, useLevels } from '../api/player'
import { usePlaylistSearch } from '../api/playlists'
import {
  useAnswerHeavier,
  useAnswerHear,
  useDropOwnDial,
  useHearResults,
  useHearStartOver,
  useHeavierResults,
  useInstruments,
  useInstrumentTracks,
  useMakeOwnDial,
  useNextHear,
  useNextHeavier,
  useOwnDials,
  useAnalyser,
  useChooseAnalyser,
  useChooseSonicModel,
  useSonicModels,
  useNameDialEnds,
  useShowOnTuner,
  useSonicStatus,
  useStartOver,
  type HearResults,
  type HearRound,
  type HeavierRound,
  type OwnDial,
  type SonicDial,
  type SonicTrack,
} from '../api/sonic'
import { playClip, seekAudio, stopAudio, useAudioPosition } from '../audio'
import { SeekBar } from '../components/controls'
import { PlayButton } from '../components/PlayButton'
import { Along } from '../components/Along'
import { useConfirm } from '../components/Confirm'
import { Dialog } from '../components/Dialog'
import { DIALS as DJ_DIALS, ownDialInfo, PRESETS as PRESET_DIALS } from '../dials'
import { fieldClass, iconButton } from '../components/looks'
import { Removable } from '../components/Removable'
import { SearchPick } from '../components/SearchPick'
import { Segmented } from '../components/Segmented'
import { Switch, SwitchRow } from '../components/Switch'
import { Select } from '../components/Select'
import { Tooltip } from '../components/Tooltip'
import { Badge, Button, Card, Help, Notice, Spinner } from '../components/ui'
import { formatAbout, formatCount, formatCountInText, formatRelative, formatShare } from '../format'
import { useQueryClient } from '@tanstack/react-query'

const PROBLEMS: Record<string, string> = {
  'no-folder': 'The music folder isn’t set up (Settings → Library), so analysed files can’t be matched to the library’s tracks.',
  unreadable: 'The analyser’s results file couldn’t be read.',
  'newer-format': 'The analyser’s results file is from a newer humpback-sonic than this version of Humpback can read.',
}
type Level = 'quick' | 'good' | 'thorough'
const LEVELS: [Level, string][] = [
  ['quick', 'Quick'],
  ['good', 'Good'],
  ['thorough', 'Thorough'],
]
const LEVEL_TIPS: Record<Level, string> = {
  quick:
    'Analyses each track’s start and end for smooth fades, and gets a first idea of what it sounds like from its loudest 30 seconds.\n\nTakes about a quarter of the time of the thorough option: two to three hours for a library of 20,000 tracks.',
  good: 'Analyses each track in ten-second intervals, like the thorough option, but with a different model.\n\nAbout 20% quicker than thorough: eight to ten hours for a library of 20,000 tracks.',
  thorough:
    'Analyses each track in ten-second intervals. Needed for the improved sound curve, and takes a few seconds per track.\n\nAbout twelve hours for a library of 20,000 tracks, depending on the CPU.',
}
/** As many tracks at once as can be asked for here (a core and about a gigabyte each). */
const MOST_JOBS = 16
const JOBS = [{ value: 0, label: 'Automatic' }, ...Array.from({ length: MOST_JOBS }, (_, i) => ({ value: i + 1, label: String(i + 1) }))]

/** What's asked of the analyser (admins): how much of each track it hears, whether everything
 * gets the quick level first, how many tracks at once; and how many tracks are at each level.
 * The worker writes the choices beside the analyser's results, where it looks before each
 * round, with the most played tracks to do first. */
/** Get started's last question (admins): whether to start the analysis now. */
export function AnalysisStart() {
  const found = useAnalyser(true)
  const choose = useChooseAnalyser()
  const now = found.data
  if (!now) return null
  return (
    <Card title="Start the analysis?">
      <div className="space-y-3 text-sm">
        <p className="text-muted">
          {now.on
            ? 'It’s switched on: it starts with what you play most.'
            : 'Humpback’s analyser processes every track, so the DJs and radios know what to play next and smooth fades work. This can take a long time, so it waits for you to start it.'}
        </p>
        {!now.on && (
          <Button
            variant="primary"
            busy={choose.isPending}
            onClick={() => choose.mutate({ level: now.level, quick_first: now.quick_first, jobs: now.jobs, on: true })}
          >
            Start it
          </Button>
        )}
      </div>
    </Card>
  )
}

export function Analyser() {
  const found = useAnalyser(true)
  const choose = useChooseAnalyser()
  if (found.isPending) return null
  if (found.isError) return <Notice tone="error">{errorMessage(found.error)}</Notice>
  const now = found.data
  const set = (patch: Partial<Pick<typeof now, 'level' | 'quick_first' | 'jobs' | 'on'>>) =>
    choose.mutate({ level: now.level, quick_first: now.quick_first, jobs: now.jobs, on: now.on, ...patch })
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
        <div className="flex items-start justify-between gap-4">
          <span>
            <span id="sonic-on" className="block font-medium">
              <Help text="When this is off, radios, DJs, and smooth fades won’t work.">Analysing</Help>
            </span>
          </span>
          <Switch on={now.on === true} onChange={(on) => set({ on })} labelledBy="sonic-on" />
        </div>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <span>
            <span className="block font-medium">How much of each track is analysed</span>
            <span className="block text-muted">
              {now.level
                ? 'Tracks already analysed at a lower level are done again.'
                : 'Not chosen here yet: the analyser uses its start-up setting.'}
            </span>
          </span>
          <Segmented<Level | ''>
            value={now.level ?? ''}
            options={LEVELS}
            tips={LEVEL_TIPS}
            onChange={(level) => level && set({ level })}
            label="How much of each track is analysed"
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
              <Help text="Do a quick pass first to get radios, DJs, and smooth fades up and running. Once it’s done, Humpback can do a deeper second pass to improve the radios and DJs, and to let you turn on the improved sound curve.">
                Quick first
              </Help>
            </span>
          </span>
          <Switch on={now.quick_first === true} onChange={(on) => set({ quick_first: on })} labelledBy="sonic-quick-first" />
        </div>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <span>
            <span id="sonic-jobs" className="block font-medium">
              <Help text="Each track needs about 1 GB of RAM and uses one CPU core.">Tracks at once</Help>
            </span>
          </span>
          <Select value={now.jobs ?? 0} options={JOBS} onChange={(jobs) => set({ jobs: jobs || null })} labelledBy="sonic-jobs" size="sm" />
        </div>
        <p className="text-muted">
          {counted.length > 0
            ? `Analysed so far: ${counted.map(([level, name]) => `${formatCount(levels[level])} ${name.toLowerCase()}`).join(' · ')}.`
            : 'Nothing analysed yet.'}{' '}
          {(now.first ?? 0) > 0 && `The most played go first: ${formatCount(now.first ?? 0)} tracks are on the list. `}
          {now.looked_at && `Counted ${formatRelative(now.looked_at)}. `}A change reaches the analyser within a minute or two: it finishes
          the current tracks and restarts.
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
    <Card
      help="Some tracks have numbers from more than one model (from a newer analyser, or from other servers). The app uses one at a time. The others are kept, so you can switch back."
      title="Models"
    >
      <div className="space-y-4 text-sm">
        {kinds.map((kind) => (
          <div key={kind.kind} className="flex flex-wrap items-center justify-between gap-3">
            <span>
              <span id={`sonic-model-${kind.kind}`} className="block font-medium">
                {MODEL_KINDS[kind.kind] ?? kind.kind}
              </span>
              <span className="block text-muted">
                {kind.going_by && kind.chosen && kind.going_by !== kind.chosen
                  ? 'Switching: the numbers are being loaded again.'
                  : `Using ${kind.going_by ?? 'none yet'}.`}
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
  words: 'Not taught: the words at each end',
  network: 'Taught on the network: what listeners on humpback.network taught it',
}
/** The dials taught by rounds, in words. */
type DialWords = { question: string; about: string; name: string; more: string; top: string; bottom: string }
const DIALS: Record<'heavy' | 'energy', DialWords> = {
  heavy: {
    question: 'Which is heavier?',
    about: 'Two tracks, both some kind of rock. Choose the heavier one.',
    name: 'soft-to-heavy',
    more: 'Heavier',
    top: 'The heaviest in the whole library',
    bottom: '…and the softest',
  },
  energy: {
    question: 'Which is more energetic?',
    about:
      'Two tracks of any kind. Choose the one with more energy: faster, busier, more driven. A slow track can be heavy without being energetic.',
    name: 'calm-to-energetic',
    more: 'More energetic',
    top: 'The most energetic in the whole library',
    bottom: '…and the calmest',
  },
}
/** The ready-made dials' rounds, in words (the rest of what they are comes from the server). */
/** The ready-made dials' names, as the DJ button shows them. */
const PRESET_NAMES: Record<string, string> = { bright: 'Brightness', electronic: 'Electronic', happy: 'Mood' }

const PRESET_WORDS: Record<string, DialWords> = {
  bright: {
    question: 'Which is brighter?',
    about: 'Two tracks of any kind. Choose the brighter one: lighter, airier, more open.',
    name: 'dark-to-bright',
    more: 'Brighter',
    top: 'The brightest in the whole library',
    bottom: '…and the darkest',
  },
  electronic: {
    question: 'Which is more electronic?',
    about:
      'Two tracks of any kind. Choose the more electronic one: synths, drum machines, and programmed sounds rather than played instruments.',
    name: 'acoustic-to-electronic',
    more: 'More electronic',
    top: 'The most electronic in the whole library',
    bottom: '…and the most acoustic',
  },
  happy: {
    question: 'Which is happier?',
    about: 'Two tracks of any kind. Choose the happier-sounding one, whatever the lyrics are about.',
    name: 'sad-to-happy',
    more: 'Happier',
    top: 'The happiest in the whole library',
    bottom: '…and the saddest',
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
function playFrom(libraryId: number, track: SonicTrack, startMs: number, seconds?: number) {
  void playClip(
    `track:${libraryId}:${track.item_key}`,
    { item_key: track.item_key, url: streamUrl(libraryId, track.item_key), start_ms: Math.round(startMs), quiet_intro: false },
    seconds,
  ).catch(() => undefined)
}

function Listen({ libraryId, track, label }: { libraryId: number; track: SonicTrack; label: string }) {
  return (
    <PlayButton
      libraryId={libraryId}
      itemKey={track.item_key}
      title={label}
      onPlay={() => playFrom(libraryId, track, middle(track), CLIP_SECONDS)}
    />
  )
}

/** A bar to move about in a round's track: it plays on from wherever it's let go of. Always the
 * loudness curve, never the sound curve: that's drawn from the analysis the rounds test, and
 * it would give the answer away. */
function Seek({ libraryId, track, label }: { libraryId: number; track: SonicTrack; label: string }) {
  const at = useAudioPosition(`track:${libraryId}:${track.item_key}`)
  const levels = useLevels(libraryId, track.item_key)
  if (!track.duration_ms) return null
  return (
    <SeekBar
      label={`Position in ${label}`}
      seconds={at ?? middle(track) / 1000}
      length={track.duration_ms / 1000}
      levels={levels.data}
      onSeek={(seconds) => (at === null ? playFrom(libraryId, track, seconds * 1000) : seekAudio(seconds))}
    />
  )
}

/** Throw away one listening test's answers: for trying it out before much is analysed. */
function StartOver({
  libraryId,
  test,
  question,
  then,
}: {
  libraryId: number
  test: 'follow' | SonicDial
  /** A dial's question, in words (the likeness rounds have their own). */
  question?: string
  then: () => void
}) {
  const startOver = useStartOver(libraryId, test)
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
                ? 'All your “which sounds more like it?” answers are removed, for every set of numbers.'
                : `All your “${question.toLowerCase()}” answers are removed, along with the dial.`,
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

// What everyone's answers about an instrument have taught the analysis (it learns once
// there are enough; playlists and radios follow at the next hourly look).
function taughtText(tally: HearResults, instrument: string): string {
  const answers = formatCountInText(tally.answers)
  const follow = 'Playlists and radios follow within the hour.'
  switch (tally.taught) {
    case 'stricter':
      return `Taught by ${answers} answers on this server, the analysis now needs to hear ${instrument} more clearly before it says yes. ${follow}`
    case 'looser':
      return `Taught by ${answers} answers on this server, the analysis now says yes to ${instrument} heard more faintly. ${follow}`
    case 'same':
      return `The ${answers} answers on this server show the analysis was right as it was.`
    default:
      return `The analysis learns from these answers once there are ${formatCountInText(tally.needed)} about ${instrument} on this server. So far: ${formatCount(tally.answers)}.`
  }
}

function percent(share: number): string {
  return `${Math.round(share * 100)}%`
}

export type SonicPartName = 'general' | 'training' | 'dials' | 'instruments'

/** Settings → Common → Sonic analysis, a page for each part: how far our own analysis has got
 * and what the analyser is asked to do; the rounds that teach it; the dials made up here;
 * and the instruments it hears. For the server's owner. */
export function SonicPart({ part }: { part: SonicPartName }) {
  const { active } = useActiveLibrary()
  const status = useSonicStatus(active?.id)
  const me = useMe()
  useEffect(() => () => stopAudio(), [])
  if (!active || status.isPending) return <Spinner />
  if (!active.is_owner) return <Notice>This is for the server’s owner.</Notice>
  if (status.isError) return <Notice tone="error">{errorMessage(status.error)}</Notice>
  const found = status.data
  if (part === 'general')
    return (
      <div className="space-y-4">
        {me.data?.is_admin && <Analyser />}
        {me.data?.is_admin && <AnalyserModels />}
        <Card title="Analysis">
          {found.problem ? (
            <Notice tone="warn">{PROBLEMS[found.problem] ?? found.problem}</Notice>
          ) : !found.available ? (
            <p className="text-sm text-muted">
              No results yet. Start the analyser (<code>docker compose --profile sonic up -d</code>). The worker imports its results every
              hour.
            </p>
          ) : (
            <p className="text-sm">
              <span className="font-semibold tabular-nums">
                {formatCount(found.matched)} of {formatCount(found.tracks)}
              </span>{' '}
              tracks analysed ({formatShare(found.matched, found.tracks)})
              <span className="text-muted">
                {found.imported_at && ` · imported ${formatRelative(found.imported_at)}`}
                {found.unreadable > 0 && ` · ${formatCount(found.unreadable)} files couldn’t be read`}
              </span>
            </p>
          )}
        </Card>
      </div>
    )
  if (!found.available) return <Notice>Nothing to show yet. This fills in once the analyser has results (Sonic analysis → General).</Notice>
  if (part === 'training')
    return (
      <div className="space-y-4">
        {(['heavy', 'energy'] as const).map((d) => (
          <Heavier
            key={d}
            libraryId={active.id}
            dial={d}
            words={DIALS[d]}
            title={DIALS[d].question}
            collapsible={`sonic-train-${d}`}
            extra={<DialChoices libraryId={active.id} dial={d} name={d === 'heavy' ? 'Heaviness' : 'Energy'} />}
          />
        ))}
        <Presets libraryId={active.id} />
        <Untrained libraryId={active.id} />
      </div>
    )
  if (part === 'dials')
    return (
      <div className="space-y-4">
        <OwnDials libraryId={active.id} />
      </div>
    )
  return (
    <div className="space-y-4">
      <IsItThere libraryId={active.id} />
      <Instruments libraryId={active.id} />
    </div>
  )
}

/** A dial's two ends as it stands: the tracks it puts at each. */
function Ends({
  libraryId,
  words,
  dial,
}: {
  libraryId: number
  words: DialWords
  dial: { heaviest: SonicTrack[]; softest: SonicTrack[] }
}) {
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
                <li key={t.item_key} className="flex items-center gap-2">
                  <Listen libraryId={libraryId} track={t} label={name(t)} />
                  <span className="truncate">{name(t)}</span>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
      <p className="text-xs text-muted">From a few thousand tracks chosen at random, so the lists change each time.</p>
    </>
  )
}

/** One dial's rounds, and the dial as the answers have taught it. */
function Heavier({
  libraryId,
  dial: which,
  words,
  title,
  extra,
  collapsible,
}: {
  libraryId: number
  dial: SonicDial
  words: DialWords
  title: string
  /** More for the card's corner, there open or closed (whether it's on the DJ button, taking
   * one of the server's own dials away). */
  extra?: ReactNode
  /** Closed until opened (Dial presets' cards), remembered under this name. */
  collapsible?: string
}) {
  const qc = useQueryClient()
  const next = useNextHeavier(libraryId, which)
  const answer = useAnswerHeavier(libraryId)
  const [round, setRound] = useState<HeavierRound | null>(null)
  const [nothing, setNothing] = useState(false)
  const [answered, setAnswered] = useState(0)
  // The dial is worked out when asked for (and again every ten answers): it takes a moment.
  const [shown, setShown] = useState(false)
  const results = useHeavierResults(libraryId, which, shown)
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
          if (shown && count % 10 === 0) void qc.invalidateQueries({ queryKey: ['sonic', libraryId, 'heavier', which] })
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
      summary={extra}
    >
      <p className="mb-3 text-sm text-muted">
        {words.about} Your answers teach a {words.name} dial, and the dial is good enough when it agrees with {percent(DIAL_TARGET)} of the
        answers it wasn’t taught with. A few dozen answers is often enough.
      </p>
      {next.isError && <Notice tone="error">{errorMessage(next.error)}</Notice>}
      {answer.isError && <Notice tone="error">{errorMessage(answer.error)}</Notice>}
      {nothing && <p className="text-sm text-muted">Nothing to ask about yet: fewer than two tracks have been analysed.</p>}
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
              <Listen libraryId={libraryId} track={round[side]} label={name(round[side])} />
              <div className="min-w-0 flex-1">
                <p className="truncate font-medium">{name(round[side])}</p>
                {round[side].album && <p className="truncate text-xs text-muted">{round[side].album}</p>}
                <Seek libraryId={libraryId} track={round[side]} label={name(round[side])} />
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
          libraryId={libraryId}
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
              A first guess, from{' '}
              {dial.guess_from === 'words'
                ? 'the words at each end'
                : dial.guess_from === 'network'
                  ? 'what listeners on other humpback.network servers taught it'
                  : 'the artists you added'}
              {dial.placed > 0
                ? `: ${formatCount(dial.placed)} tracks have their place on it.`
                : ': tracks are placed on it within the hour.'}{' '}
              Nothing says how good it is until {formatCount(dial.needed)} answers name a track ({formatCount(dial.decided)} so far). After
              that, it has to agree with 75% of them to stay in use.
            </p>
            <Ends libraryId={libraryId} words={words} dial={dial} />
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
                  ? `In use: ${formatCount(dial.placed)} tracks are placed on it, updated every hour.`
                  : 'Not in use yet. Once it agrees with 75%, the library’s tracks are placed on it within the hour.'}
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
              <Ends libraryId={libraryId} words={words} dial={dial} />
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
  libraryId,
  end,
  chosen,
  taken,
  onChange,
}: {
  libraryId: number
  end: string
  chosen: PickedArtist[]
  /** Artists already standing for either end. */
  taken: Set<number>
  onChange: (artists: PickedArtist[]) => void
}) {
  const [q, setQ] = useState('')
  const search = usePlaylistSearch(libraryId, q.trim())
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
          found={(search.data?.artists ?? []).filter((a) => !taken.has(a.item_key)).map((a) => ({ key: a.item_key, label: a.title }))}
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

/** The three ready-made dials beside the two above: taught the same way. */
function Presets({ libraryId }: { libraryId: number }) {
  const dials = useOwnDials(libraryId)
  return (
    <>
      {dials.isError && <Notice tone="error">{errorMessage(dials.error)}</Notice>}
      {(dials.data ?? [])
        .filter((d) => d.preset)
        .map((d) => {
          const words = PRESET_WORDS[d.slug] ?? ownWords(d)
          return (
            <Heavier
              key={d.slug}
              libraryId={libraryId}
              dial={d.slug}
              words={words}
              title={words.question}
              collapsible={`sonic-train-${d.slug}`}
              extra={<DialChoices libraryId={libraryId} dial={d.slug} name={PRESET_NAMES[d.slug] ?? `${d.low} to ${d.high}`} />}
            />
          )
        })}
    </>
  )
}

/** The words at a dial's two ends, wherever it's turned (for everyone here): the dial's own
 * until the owner gives it others. */
function DialEnds({ libraryId, dial, name }: { libraryId: number; dial: string; name: string }) {
  const status = useSonicStatus(libraryId).data
  const save = useNameDialEnds(libraryId)
  const [open, setOpen] = useState(false)
  const [low, setLow] = useState('')
  const [high, setHigh] = useState('')
  const fixed = DJ_DIALS.find((d) => d.name === dial)
  const own = status?.own_dials?.find((d) => d.slug === dial)
  const preset = PRESET_DIALS[dial]
  const positions = fixed?.positions ?? (own ? ownDialInfo(own).positions : preset?.positions)
  if (!positions) return null
  const ends = [positions[0], positions[positions.length - 1]]
  const words = status?.dial_words?.[dial]
  const show = () => {
    setLow(words?.low ?? '')
    setHigh(words?.high ?? '')
    save.reset()
    setOpen(true)
  }
  const fields = [
    { id: 'low', label: 'Turned all the way down', own: ends[0], value: low, set: setLow },
    { id: 'high', label: 'Turned all the way up', own: ends[1], value: high, set: setHigh },
  ]
  return (
    <>
      <Tooltip content="The words at its two ends">
        <button type="button" aria-label={`${name}: the words at its ends`} onClick={show} className={iconButton}>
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
            <path d="M12 20h9" />
            <path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z" />
          </svg>
        </button>
      </Tooltip>
      {open && (
        <Dialog
          title={`${name}: the words at its ends`}
          subtitle="Everyone here sees them on the dial. Leave one empty for the dial’s own."
          onClose={() => setOpen(false)}
          panelClassName="w-full max-w-md"
        >
          <form
            className="space-y-4"
            onSubmit={(e) => {
              e.preventDefault()
              save.mutate({ dial, low, high }, { onSuccess: () => setOpen(false) })
            }}
          >
            {fields.map((f) => (
              <label key={f.id} className="block text-sm">
                <span className="mb-1 block">{f.label}</span>
                <input
                  value={f.value}
                  maxLength={40}
                  placeholder={f.own}
                  onChange={(e) => f.set(e.target.value)}
                  className={`w-full ${fieldClass}`}
                />
              </label>
            ))}
            {save.isError && <Notice tone="error">{errorMessage(save.error)}</Notice>}
            <div className="flex justify-end gap-2">
              <Button type="button" variant="ghost" onClick={() => setOpen(false)}>
                Cancel
              </Button>
              <Button type="submit" variant="primary" busy={save.isPending}>
                Save
              </Button>
            </div>
          </form>
        </Dialog>
      )}
    </>
  )
}

/** Whether a dial shows on the DJ button, with a playing station's other dials (for
 * everyone here). Left off, it still shows there while turned. */
function OnTuner({ libraryId, dial, name }: { libraryId: number; dial: string; name: string }) {
  const hidden = useSonicStatus(libraryId).data?.tuner_hidden ?? []
  const show = useShowOnTuner(libraryId)
  const on = !hidden.includes(dial)
  return (
    <Tooltip
      content={
        show.isError
          ? errorMessage(show.error)
          : on
            ? 'On the DJ button while a station plays. Click to leave it off.'
            : 'Not on the DJ button. Click to show it there.'
      }
    >
      <span className="flex items-center gap-1.5 text-muted">
        <TunerIcon />
        <Switch on={on} disabled={show.isPending} label={`${name} on the DJ button`} onChange={(shown) => show.mutate({ dial, shown })} />
      </span>
    </Tooltip>
  )
}

/** What the owner sets for a dial, for everyone: its ends' words, and whether it's on the DJ
 * button. */
function DialChoices({ libraryId, dial, name }: { libraryId: number; dial: string; name: string }) {
  return (
    <span className="flex items-center gap-2">
      <DialEnds libraryId={libraryId} dial={dial} name={name} />
      <OnTuner libraryId={libraryId} dial={dial} name={name} />
    </span>
  )
}

/** The DJ button's dial, small. */
function TunerIcon() {
  return (
    <svg viewBox="0 0 24 24" className="size-4" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" aria-hidden>
      <circle cx="12" cy="12" r="9" />
      <circle cx="12" cy="12" r="3" />
      <path d="M12 3v3" />
    </svg>
  )
}

/** The two dials with nothing to teach (they go by scrobbles and ratings): only whether
 * they're on the DJ button. */
function Untrained({ libraryId }: { libraryId: number }) {
  const hidden = useSonicStatus(libraryId).data?.tuner_hidden ?? []
  const show = useShowOnTuner(libraryId)
  return (
    <Card
      title="Popularity and Your rating"
      help="These two go by scrobbles and ratings, so there’s nothing to teach them. A dial that’s off isn’t on the DJ button while a station plays, unless the station has it turned."
    >
      <div className="space-y-3">
        {(
          [
            ['popularity', 'Popularity'],
            ['rating', 'Your rating'],
          ] as const
        ).map(([dial, name]) => (
          <div key={dial} className="flex items-center gap-2">
            <div className="min-w-0 flex-1">
              <SwitchRow
                label={`${name} on the DJ button`}
                on={!hidden.includes(dial)}
                disabled={show.isPending}
                onChange={(shown) => show.mutate({ dial, shown })}
              />
            </div>
            <DialEnds libraryId={libraryId} dial={dial} name={name} />
          </div>
        ))}
        {show.isError && <Notice tone="error">{errorMessage(show.error)}</Notice>}
      </div>
    </Card>
  )
}

/** What one of the server's own dials asks, in words. */
function ownWords(dial: OwnDial): DialWords {
  const [low, high] = [dial.low.toLowerCase(), dial.high.toLowerCase()]
  return {
    question: `Which is more ${high}?`,
    about: `Two tracks of any kind. Choose the more ${high} and less ${low} one.`,
    name: `${low}-to-${high}`,
    more: `More ${high}`,
    top: `The most ${high} in the whole library`,
    bottom: `…and the most ${low}`,
  }
}

/** Dials the owner makes up, beside the two everyone has: two ends with names, started off
 * from a few artists for each and taught by rounds like the others. */
function OwnDials({ libraryId }: { libraryId: number }) {
  const dials = useOwnDials(libraryId)
  const make = useMakeOwnDial(libraryId)
  const drop = useDropOwnDial(libraryId)
  const [ask, dialog] = useConfirm()
  const [low, setLow] = useState('')
  const [high, setHigh] = useState('')
  const [lowArtists, setLowArtists] = useState<PickedArtist[]>([])
  const [highArtists, setHighArtists] = useState<PickedArtist[]>([])
  const taken = new Set([...lowArtists, ...highArtists].map((a) => a.key))
  const made = (dials.data ?? []).filter((d) => !d.preset)
  const ready = low.trim() !== '' && high.trim() !== '' && low.trim().toLowerCase() !== high.trim().toLowerCase()
  const ends = [
    { id: 'low', label: 'One end', hint: 'Dark', value: low, set: setLow, artists: lowArtists, setArtists: setLowArtists },
    { id: 'high', label: 'The other end', hint: 'Bright', value: high, set: setHigh, artists: highArtists, setArtists: setHighArtists },
  ]
  return (
    <>
      <Card
        help="Create your own dial: name its two ends and, if you like, add a few artists that sound like each end. With artists at both ends it can guess straight away. Without, it makes a first guess from the two names within a couple of hours. Your answers then train it, as with the Dial presets."
        title="Dials of your own"
      >
        {dials.isError && <Notice tone="error">{errorMessage(dials.error)}</Notice>}
        {made.length >= MOST_DIALS ? (
          <p className="text-sm text-muted">That’s as many as a server has: {MOST_DIALS}. Remove one to create another.</p>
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
                    libraryId={libraryId}
                    end={end.value.trim().toLowerCase() || 'like this end'}
                    chosen={end.artists}
                    taken={taken}
                    onChange={end.setArtists}
                  />
                </div>
              ))}
            </div>
            <Button type="submit" variant="primary" busy={make.isPending} disabled={!ready}>
              Create the dial
            </Button>
            {make.isError && <Notice tone="error">{errorMessage(make.error)}</Notice>}
          </form>
        )}
        {drop.isError && <Notice tone="error">{errorMessage(drop.error)}</Notice>}
      </Card>
      {made.map((dial) => (
        <Heavier
          key={dial.slug}
          libraryId={libraryId}
          dial={dial.slug}
          words={ownWords(dial)}
          title={`${dial.low} to ${dial.high}`}
          extra={
            <>
              <DialChoices libraryId={libraryId} dial={dial.slug} name={`${dial.low} to ${dial.high}`} />
              <Tooltip content="Remove this dial">
                <button
                  type="button"
                  aria-label={`Remove the ${dial.low} to ${dial.high} dial`}
                  disabled={drop.isPending}
                  className={iconButton}
                  onClick={() =>
                    ask({
                      title: 'Remove this dial?',
                      body: `The ${dial.low.toLowerCase()}-to-${dial.high.toLowerCase()} dial is removed, with every answer given for it and every track’s place on it.`,
                      yes: 'Remove',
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
            </>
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
function Instruments({ libraryId }: { libraryId: number }) {
  const found = useInstruments(libraryId)
  const [picked, setPicked] = useState<string | null>(null)
  const instruments = found.data ?? []
  const chosen = picked ?? instruments.find((i) => i.name === 'Hammond organ')?.name ?? instruments[0]?.name ?? null
  const tracks = useInstrumentTracks(libraryId, chosen)
  return (
    <Card
      help="The analysis’s guess at where each instrument plays: from words alone, until answers to Is it there? teach it. Listen to what it finds: each track plays from where the instrument is clearest. It’s updated every hour, once the analyser has downloaded its word model (500 MB, once)."
      title="Instruments list"
    >
      {found.isPending ? (
        <Spinner />
      ) : instruments.length === 0 || chosen === null ? (
        <p className="text-sm text-muted">
          Nothing yet: the analyser hasn’t worked out the instruments’ words, or the worker hasn’t processed them.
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
            <p className="text-muted">Not detected in a fifth or more of any track.</p>
          ) : (
            <ul className="space-y-1">
              {(tracks.data ?? []).map((t) => {
                // From its clearest stretch (each is ten seconds).
                const clearest = Math.max(0, [...t.along].indexOf([...t.along].sort().at(-1) ?? '0'))
                return (
                  <li key={t.track.item_key} className="flex items-center gap-2">
                    <PlayButton
                      libraryId={libraryId}
                      itemKey={t.track.item_key}
                      title={name(t.track)}
                      onPlay={() => playFrom(libraryId, t.track, clearest * 10_000, CLIP_SECONDS)}
                    />
                    <span className="min-w-0 flex-[2] truncate">{name(t.track)}</span>
                    <Along along={t.along} label={`Where it’s detected in ${name(t.track)}`} />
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
function IsItThere({ libraryId }: { libraryId: number }) {
  const instruments = useInstruments(libraryId).data ?? []
  const [picked, setPicked] = useState<string | null>(null)
  const chosen = picked ?? instruments.find((i) => i.name === 'Hammond organ')?.name ?? instruments[0]?.name ?? null
  if (chosen === null) return null
  return (
    <Card
      help="Ten seconds of a track: can you hear the instrument? You’re asked about parts the analysis is sure of, unsure of, parts where it hears another instrument, and random parts, one per track. Your answers show how often it’s right, and teach it: once there are 30 about an instrument on this server, it learns where that instrument plays."
      title="Instruments tuning"
    >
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
        <HearRounds key={chosen} libraryId={libraryId} instrument={chosen} />
      </div>
    </Card>
  )
}

function HearRounds({ libraryId, instrument }: { libraryId: number; instrument: string }) {
  const next = useNextHear(libraryId, instrument)
  const answer = useAnswerHear(libraryId, instrument)
  const startOver = useHearStartOver(libraryId, instrument)
  const results = useHearResults(libraryId, instrument)
  const [ask, dialog] = useConfirm()
  const [round, setRound] = useState<HearRound | null>(null)
  const [nothing, setNothing] = useState(false)
  // What the analysis had made of the last stretch answered, and what you said.
  const [last, setLast] = useState<{ heard: boolean; said: boolean } | null>(null)
  const listen = (found: HearRound) => playFrom(libraryId, found.track, found.start_ms, found.seconds)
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
      {nothing && <p className="text-muted">Nothing left to ask about. You’ve heard a part of every analysed track.</p>}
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
              libraryId={libraryId}
              itemKey={round.track.item_key}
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
          Last one: you said {last.heard ? 'yes' : 'no'}, and the analysis said {last.said ? 'yes' : 'no'}.
        </p>
      )}
      {tally && answered > 0 && (
        <div className="space-y-1 border-t border-border pt-3">
          <p>
            Where the analysis said yes, you heard it in {formatCount(tally.right_yes)} of {formatCount(tally.said_yes)}
            {tally.said_yes > 0 && ` (${percent(tally.right_yes / tally.said_yes)})`}.
          </p>
          <p>
            Where the analysis said no, you heard it in {formatCount(tally.missed)} of {formatCount(tally.said_no)}
            {tally.said_no > 0 && ` (${percent(tally.missed / tally.said_no)})`}.
          </p>
          <p className="text-muted">{taughtText(tally, instrument)}</p>
          <Button
            size="sm"
            variant="ghost"
            busy={startOver.isPending}
            onClick={() =>
              ask({
                title: 'Start over?',
                body: `All your answers about ${instrument} are removed.`,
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
