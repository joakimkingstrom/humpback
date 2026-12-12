import { useState } from 'react'
import { Link } from 'react-router'
import { errorMessage, type Schemas } from '../api/client'
import { bulk, useLyricsPlan, useRefreshFiles, type LyricsDestinations, type LyricsLookupMode } from '../api/files'
import { formatCount } from '../format'
import { Dialog } from './Dialog'
import { statTile } from './looks'
import { Select } from './Select'
import { Button, Notice, Spinner } from './ui'

const DESTINATIONS: [keyof LyricsDestinations, string, string][] = [
  [
    'sidecar',
    'Next to each track as .lrc or .txt',
    'Synced lyrics as .lrc, plain ones as .txt. Humpback reads these, and so do most other players.',
  ],
  [
    'lyricsfile',
    'Next to each track as a Lyricsfile',
    '.lyricsfile.yaml, timed word by word when LRCLIB has that. LRCGET and some players read these.',
  ],
  ['embedded', "In each track's tags", 'The lyrics as plain text, inside the file.'],
]

type Progress = { done?: number; total?: number; looked_up?: number; written?: number }

function songs(n: number) {
  return `${formatCount(n)} ${n === 1 ? 'track' : 'tracks'}`
}

const history = (
  <Link to="/settings/common/library/history" className="underline">
    Settings → Library → Tag history
  </Link>
)

/**
 * Lyrics for some albums or the whole library from LRCLIB. Either written as they're found
 * (one edit, written along the way: a long lookup that stops keeps what it wrote), or looked
 * up first and written afterwards. Both can be undone. `jobId` continues an earlier lookup.
 */
const LOOKUP_MODES: { value: LyricsLookupMode; label: string }[] = [
  { value: 'new', label: 'Tracks not looked up yet' },
  { value: 'missing', label: 'Tracks without lyrics' },
  { value: 'unsynced', label: 'Tracks without synced lyrics' },
  { value: 'all', label: 'Every track, again' },
]

export function LyricsPanel({
  libraryId,
  albums,
  canWrite,
  jobId: startJob = null,
}: {
  libraryId: number
  /** Album keys; empty for the whole library. */
  albums: number[]
  canWrite: boolean
  jobId?: number | null
}) {
  const [mode, setMode] = useState<LyricsLookupMode>('new')
  const [asFound, setAsFound] = useState(canWrite)
  const [jobId, setJobId] = useState<number | null>(startJob)
  const [starting, setStarting] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [to, setTo] = useState<LyricsDestinations>({ sidecar: true, lyricsfile: false, embedded: false })
  const [overwrite, setOverwrite] = useState(false)
  const [written, setWritten] = useState<Schemas['TagChangeSetOut'] | null>(null)
  const [writing, setWriting] = useState(false)
  const [stopping, setStopping] = useState<'stop' | 'cancel' | null>(null)
  const [confirmCancel, setConfirmCancel] = useState(false)
  const [undoWritten, setUndoWritten] = useState(true)
  const plan = useLyricsPlan(libraryId, jobId, to, overwrite)
  const nowhere = !to.sidecar && !to.lyricsfile && !to.embedded

  const start = async () => {
    setStarting(true)
    setError(null)
    setWritten(null)
    try {
      const write = asFound && canWrite ? { ...to, overwrite } : null
      setJobId((await bulk.lookUpLyrics(libraryId, albums, mode, write)).id)
    } catch (e) {
      setError(errorMessage(e))
    } finally {
      setStarting(false)
    }
  }
  const write = async () => {
    setWriting(true)
    setError(null)
    try {
      setWritten(await bulk.writeLyrics(libraryId, jobId!, to, overwrite))
    } catch (e) {
      setError(errorMessage(e))
    } finally {
      setWriting(false)
    }
  }

  const stop = async (cancel: boolean) => {
    setStopping(cancel ? 'cancel' : 'stop')
    setConfirmCancel(false)
    setError(null)
    try {
      await bulk.stopLyrics(libraryId, jobId!, cancel, undoWritten)
      await plan.refetch()
    } catch (e) {
      setError(errorMessage(e))
      setStopping(null)
    }
  }

  const p = plan.data
  const busy = p ? p.job.status === 'queued' || p.job.status === 'running' : jobId !== null
  const progress = p?.job.progress as Progress | undefined
  // Written along the way (this lookup made its own edit), or afterwards from here.
  const wroteAsFound = Boolean(p?.applied_set_id) && !written
  // Writing afterwards: for a lookup that didn't write as it went, unless the next one will.
  const writeAfterwards = !wroteAsFound && !written && !(asFound && canWrite)
  if (stopping && !busy) setStopping(null) // done: the job says how it ended

  const destinations = (
    <div className="space-y-3">
      <fieldset className="space-y-2">
        <legend className="mb-1 font-medium">Where to write lyrics</legend>
        {DESTINATIONS.map(([key, label, hint]) => (
          <label key={key} className="flex items-start gap-2">
            <input
              type="checkbox"
              className="mt-0.5"
              checked={to[key]}
              onChange={(e) => setTo((t) => ({ ...t, [key]: e.target.checked }))}
            />
            <span>
              {label}
              <span className="block text-xs text-muted">{hint}</span>
            </span>
          </label>
        ))}
      </fieldset>
      <label className="flex items-center gap-2">
        <input type="checkbox" checked={overwrite} onChange={(e) => setOverwrite(e.target.checked)} />
        Replace lyrics tracks already have
      </label>
    </div>
  )
  const lookUp = (
    <div className="space-y-3">
      <label className={`flex items-start gap-2 ${canWrite ? '' : 'text-muted'}`}>
        <input
          type="checkbox"
          className="mt-0.5"
          disabled={!canWrite}
          checked={asFound && canWrite}
          onChange={(e) => setAsFound(e.target.checked)}
        />
        <span>
          Write lyrics as they're found
          <span className="block text-xs text-muted">
            One edit, written 50 tracks at a time while the lookup runs: if it stops, what it found is written already. Tracks looked up
            before are written too, without asking LRCLIB again.
          </span>
        </span>
      </label>
      <div className="flex flex-wrap items-center gap-3">
        <Select label="Which tracks" value={mode} onChange={setMode} options={LOOKUP_MODES} />
        <Button
          variant={jobId === null ? 'primary' : 'secondary'}
          busy={starting}
          disabled={asFound && canWrite && nowhere}
          onClick={() => void start()}
        >
          {jobId === null ? 'Look up lyrics' : 'Look up again'}
        </Button>
      </div>
    </div>
  )
  const writeOff = !canWrite && (
    <Notice tone="warn">
      Writing to the files is off. Turn on tag editing on{' '}
      <Link to="/settings/common/library/folders" className="underline">
        Settings → Library → Folders
      </Link>
      .
    </Notice>
  )

  return (
    <div className="space-y-4 text-sm">
      {error && <Notice tone="error">{error}</Notice>}
      {jobId === null ? (
        <>
          {destinations}
          {writeOff}
          {lookUp}
        </>
      ) : !p ? (
        <Spinner />
      ) : (
        <>
          {busy ? (
            <div>
              <p className="mb-1.5">
                {p.applied_set_id ? 'Looking up and writing lyrics…' : 'Looking up lyrics…'}{' '}
                {progress?.total ? `${formatCount(progress.done ?? 0)} of ${songs(progress.total)}` : ''}
                {p.applied_set_id && progress?.written ? ` · ${formatCount(progress.written)} files written` : ''}
              </p>
              <div className="h-1.5 overflow-hidden rounded-full bg-surface-2" aria-hidden>
                <div
                  className="h-full rounded-full bg-accent transition-[width]"
                  style={{ width: `${progress?.total ? ((progress.done ?? 0) / progress.total) * 100 : 5}%` }}
                />
              </div>
              <div className="mt-3 flex flex-wrap items-center gap-2">
                {stopping ? (
                  <span className="flex items-center gap-2 text-muted">
                    <Spinner small /> {stopping === 'cancel' ? 'Cancelling…' : 'Stopping…'}
                  </span>
                ) : (
                  <>
                    <Button size="sm" onClick={() => void stop(false)}>
                      Stop
                    </Button>
                    <Button size="sm" variant="ghost" onClick={() => setConfirmCancel(true)}>
                      Cancel…
                    </Button>
                    <span className="text-xs text-muted">
                      Stop keeps what it found{p.applied_set_id ? ' and wrote' : ''}; starting again carries on.
                    </span>
                  </>
                )}
              </div>
              {confirmCancel && (
                <Dialog title="Cancel the lookup?" onClose={() => setConfirmCancel(false)}>
                  <div className="space-y-4 text-sm">
                    <p>The lyrics this lookup has found are thrown away: a later lookup asks LRCLIB for them again.</p>
                    {p.applied_set_id && (
                      <label className="flex items-start gap-2">
                        <input
                          type="checkbox"
                          className="mt-0.5"
                          checked={undoWritten}
                          onChange={(e) => setUndoWritten(e.target.checked)}
                        />
                        <span>
                          Take out the lyrics it wrote too
                          <span className="block text-xs text-muted">
                            {formatCount(progress?.written ?? 0)} files so far, undone as one edit.
                          </span>
                        </span>
                      </label>
                    )}
                    <div className="flex flex-wrap gap-2">
                      <Button variant="danger" onClick={() => void stop(true)}>
                        Cancel the lookup
                      </Button>
                      <Button variant="ghost" onClick={() => setConfirmCancel(false)}>
                        Keep it running
                      </Button>
                    </div>
                  </div>
                </Dialog>
              )}
            </div>
          ) : p.job.status === 'failed' ? (
            <Notice tone="warn">{p.job.error ?? 'The lookup stopped.'}</Notice>
          ) : null}
          <dl className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            {(
              [
                ['Word-synced', p.word_synced],
                ['Synced by line', p.synced - p.word_synced],
                ['Plain only', p.plain],
                ['Not found', p.none + p.untagged + p.errors],
              ] as const
            ).map(([label, n]) => (
              <div key={label} className={`${statTile} px-3 py-2`}>
                <dt className="text-xs text-muted">{label}</dt>
                <dd className="font-display text-lg font-bold tabular-nums">{formatCount(n)}</dd>
              </div>
            ))}
          </dl>
          <p className="text-xs text-muted">
            Of {songs(p.files)}
            {p.instrumental > 0 && `; ${formatCount(p.instrumental)} instrumental`}
            {p.had_lyrics > 0 && `; ${formatCount(p.had_lyrics)} already had lyrics`}
            {p.untagged > 0 && `; ${formatCount(p.untagged)} have no artist or title to look up`}.
          </p>

          {wroteAsFound ? (
            <Notice>
              {busy ? "Lyrics are written as they're found" : `Written as they were found: ${formatCount(progress?.written ?? 0)} files`},
              as one edit. Undo it from the edit history on {history}.
            </Notice>
          ) : written ? (
            <Notice>
              Writing lyrics to {songs(p.songs)}. Undo it from the edit history on {history}.
            </Notice>
          ) : !writeAfterwards ? null : (
            <div className="space-y-3 border-t border-border pt-4">
              {destinations}
              <p>
                {nowhere
                  ? 'Choose where to write them.'
                  : p.songs === 0
                    ? busy
                      ? 'Nothing to write yet.'
                      : 'Nothing to write: the tracks have these lyrics already, or none were found.'
                    : `Writing changes ${songs(p.songs)}: ${[
                        p.lrc && `${formatCount(p.lrc)} .lrc`,
                        p.txt && `${formatCount(p.txt)} .txt`,
                        p.lyricsfile && `${formatCount(p.lyricsfile)} Lyricsfiles`,
                        p.lyrics && `${formatCount(p.lyrics)} in tags`,
                      ]
                        .filter(Boolean)
                        .join(', ')}.`}
              </p>
              {p.sample.length > 0 && (
                <ul className="max-h-60 divide-y divide-border overflow-y-auto rounded-lg border border-border">
                  {p.sample.map((s) => (
                    <li key={s.path} className="px-3 py-2">
                      <p className="truncate text-xs font-medium">{s.path}</p>
                      <p className="truncate text-xs text-muted">
                        {[s.lrc && '.lrc', s.txt && '.txt', s.lyricsfile && 'Lyricsfile', s.lyrics && 'tags'].filter(Boolean).join(' + ')}
                        {s.word_synced && ' · word-synced'}
                        {s.had_lyrics && ' · replaces lyrics it had'}
                        {s.preview && ` · ${s.preview.split('\n')[0]}`}
                      </p>
                    </li>
                  ))}
                </ul>
              )}
              {writeOff}
              <Button
                variant="primary"
                disabled={!canWrite || busy || nowhere || p.songs === 0}
                busy={writing}
                onClick={() => void write()}
              >
                Write lyrics to {songs(p.songs)}
              </Button>
            </div>
          )}
          {!busy && (
            <div className="space-y-3 border-t border-border pt-4">
              {!writeAfterwards && destinations}
              {!writeAfterwards && writeOff}
              {lookUp}
            </div>
          )}
        </>
      )}
    </div>
  )
}

/** The lyrics panel for some albums (Library → Edit → Tags). */
export function LyricsDialog({
  libraryId,
  albums,
  canWrite,
  onClose,
}: {
  libraryId: number
  albums: number[]
  canWrite: boolean
  onClose: () => void
}) {
  const refresh = useRefreshFiles(libraryId)
  const what = albums.length ? `${formatCount(albums.length)} ${albums.length === 1 ? 'album' : 'albums'}` : 'the whole library'
  return (
    <Dialog
      title="Lyrics"
      subtitle={`From LRCLIB, for ${what}. Nothing is written until you say so, and the edit can be undone.`}
      onClose={() => {
        void refresh()
        onClose()
      }}
    >
      <LyricsPanel libraryId={libraryId} albums={albums} canWrite={canWrite} />
    </Dialog>
  )
}
