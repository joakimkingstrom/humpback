import { Select } from './Select'
import { useState } from 'react'
import { Link } from 'react-router'
import { errorMessage } from '../api/client'
import {
  useIdentifyApply,
  useIdentifyPreview,
  useIdentifyStatus,
  useStartIdentify,
  useUnknownFiles,
  type IdentityChoice,
  type UnknownFile,
  type UnknownKind,
} from '../api/files'
import { formatCount } from '../format'
import { fieldLabel, showFieldValue, showOld } from '../tags'
import { Dialog } from './Dialog'
import { JobStop } from './JobStop'
import { Segmented } from './Segmented'
import { Button, Card, Notice, Spinner } from './ui'

const KINDS: [UnknownKind, string][] = [
  ['missing', 'Missing tags'],
  ['unmatched', 'Not in the library'],
  ['no_mbid', 'No MusicBrainz ID'],
]
const EMPTY: Record<UnknownKind, string> = {
  missing: 'Every file has a title, artist, and album.',
  unmatched: 'The library has every file.',
  no_mbid: 'Every file has a MusicBrainz recording ID.',
}
const MAX_FILES = 5000

const choiceValue = (c: { recording_id: string; track_id?: string | null }) => `${c.recording_id}|${c.track_id ?? ''}`

/** Every match for a file, as options: each recording on each of its releases, or alone. */
function options(file: UnknownFile): { value: string; label: string }[] {
  const out = []
  for (const result of file.results) {
    const score = `${Math.round(result.score * 100)}%`
    for (const rec of result.recordings) {
      // Big to small: the artist, the release, the song.
      for (const rel of rec.releases) {
        const facts = [rel.date?.slice(0, 4), rel.country, rel.format].filter(Boolean).join(', ')
        out.push({
          value: choiceValue({ recording_id: rec.id, track_id: rel.track_id }),
          label: `${rec.artist} · ${rel.title}${facts ? ` (${facts})` : ''} · ${rec.title} · ${score}`,
        })
      }
      out.push({ value: choiceValue({ recording_id: rec.id }), label: `${rec.artist} · ${rec.title} (just the track) · ${score}` })
    }
  }
  return out
}

/**
 * Files Plex shows as unknown (missing tags), files Plex doesn't have, or files without a
 * MusicBrainz ID: identify them by what they sound like (AcoustID), pick the matches, preview and
 * write their tags.
 */
export function UnknownFiles({ libraryId, canWrite, isAdmin }: { libraryId: number; canWrite: boolean; isAdmin: boolean }) {
  const [kind, setKind] = useState<UnknownKind>('missing')
  const files = useUnknownFiles(libraryId, kind)
  const status = useIdentifyStatus(libraryId)
  const start = useStartIdentify(libraryId)
  // The folder whose files are shown (one at a time: an album's folder is fixed in one go).
  // (By its music folder too: two of them can each have an "extra".)
  const [open, setOpen] = useState<string | null>(null)

  const active = status.data?.active
  const last = status.data?.last
  const { done = 0, total = 0 } = (active?.progress ?? {}) as { done?: number; total?: number }
  const folders = files.data?.folders ?? []

  return (
    <Card help="Identify tracks by their sound (AcoustID and MusicBrainz), then write their tags." title="Unknown files">
      <div className="space-y-3 text-sm">
        <Segmented
          value={kind}
          options={KINDS}
          onChange={(k) => {
            setKind(k)
            setOpen(null)
          }}
          label="Which files"
          className="w-full"
        />
        {files.isError && <Notice tone="error">{errorMessage(files.error)}</Notice>}
        {files.data && files.data.total === 0 && <p className="text-muted">None. {EMPTY[kind]}</p>}

        {files.data && files.data.total > 0 && (
          <>
            {status.data && !status.data.configured ? (
              <Notice>
                Identifying files needs an AcoustID application key
                {isAdmin ? (
                  <>
                    {' '}
                    (
                    <Link to="/settings/common/services" className="text-accent underline">
                      Settings → Services
                    </Link>
                    )
                  </>
                ) : (
                  ': ask an admin to add one'
                )}
                .
              </Notice>
            ) : active ? (
              <div className="space-y-1">
                <p className="flex justify-between">
                  <span>Identifying by sound…</span>
                  {total > 0 && (
                    <span className="text-muted tabular-nums">
                      {formatCount(done)} / {formatCount(total)}
                    </span>
                  )}
                </p>
                <div className="h-1.5 overflow-hidden rounded-full bg-surface-2">
                  <div
                    className={`h-full rounded-full bg-accent ${total ? '' : 'w-1/4 animate-pulse'}`}
                    style={total ? { width: `${(done / total) * 100}%` } : undefined}
                  />
                </div>
                <div className="pt-1">
                  <JobStop
                    kind="files"
                    jobId={active.id}
                    requested={active.stop_requested}
                    what="identifying"
                    keeps="Stopping keeps the matches found so far."
                    cancel={
                      <p>
                        The matches found so far are discarded, and those files are listed as unidentified again. Nothing has been written
                        to the files yet.
                      </p>
                    }
                  />
                </div>
              </div>
            ) : (
              <div className="flex flex-wrap items-center gap-3">
                <span>
                  {formatCount(files.data.total)} {files.data.total === 1 ? 'file' : 'files'}
                </span>
                {files.data.total > 0 ? (
                  <Button variant="secondary" size="sm" busy={start.isPending} onClick={() => start.mutate({ kind, again: false })}>
                    Identify {files.data.total > MAX_FILES ? `the first ${formatCount(MAX_FILES)}` : 'them'} by sound
                  </Button>
                ) : null}
              </div>
            )}
            {start.isError && <Notice tone="error">{errorMessage(start.error)}</Notice>}
            {last?.status === 'failed' &&
              !active &&
              (last.stop_requested ? <p className="text-xs text-muted">{last.error}</p> : <Notice tone="error">{last.error}</Notice>)}
            {last?.status === 'succeeded' && !active && <LastRun stats={last.stats} />}

            <ul className="divide-y divide-border rounded-lg border border-border" aria-label="Folders">
              {folders.map(({ folder, files: n, music_folder: root = null, music_folder_name: rootName }) => {
                const id = `${root ?? ''}:${folder}`
                const shown = open === id
                return (
                  <li key={id}>
                    <button
                      type="button"
                      aria-expanded={shown}
                      onClick={() => setOpen(shown ? null : id)}
                      className="flex w-full items-center gap-2 px-3 py-2 text-left hover:bg-surface-2/60"
                    >
                      <svg
                        viewBox="0 0 24 24"
                        className={`size-4 shrink-0 text-muted transition-transform ${shown ? 'rotate-90' : ''}`}
                        fill="none"
                        stroke="currentColor"
                        strokeWidth="2"
                        strokeLinecap="round"
                        strokeLinejoin="round"
                        aria-hidden
                      >
                        <path d="M9 6l6 6-6 6" />
                      </svg>
                      <span className="min-w-0 flex-1 truncate">
                        {rootName && <span className="text-muted">{rootName} · </span>}
                        {folder || 'The music folder itself'}
                      </span>
                      <span className="shrink-0 text-xs text-muted tabular-nums">
                        {formatCount(n)} {n === 1 ? 'file' : 'files'}
                      </span>
                    </button>
                    {shown && <FolderFiles libraryId={libraryId} kind={kind} folder={folder} musicFolder={root} canWrite={canWrite} />}
                  </li>
                )
              })}
            </ul>
          </>
        )}
      </div>
    </Card>
  )
}

/** One folder's unknown files: the matches found for each, picked (the suggestion to start
 * with), checked, and written. */
function FolderFiles({
  libraryId,
  kind,
  folder,
  musicFolder,
  canWrite,
}: {
  libraryId: number
  kind: UnknownKind
  folder: string
  musicFolder: number | null
  canWrite: boolean
}) {
  const files = useUnknownFiles(libraryId, kind, folder, musicFolder)
  // Picked matches per file (file id -> "recording|track"); "" leaves the file alone.
  const [picked, setPicked] = useState<Record<number, string>>({})
  const [reviewing, setReviewing] = useState<IdentityChoice[] | null>(null)
  if (files.isPending)
    return (
      <div className="px-3 pb-3">
        <Spinner small />
      </div>
    )
  if (files.isError)
    return (
      <div className="px-3 pb-3">
        <Notice tone="error">{errorMessage(files.error)}</Notice>
      </div>
    )
  const list = files.data.files
  const choice = (f: UnknownFile) => picked[f.file_id] ?? (f.suggestion ? choiceValue(f.suggestion) : '')
  const choices: IdentityChoice[] = list.flatMap((f) => {
    const value = f.status === 'identified' ? choice(f) : ''
    if (!value) return []
    const [recording_id, track_id] = value.split('|')
    return [{ file_id: f.file_id, recording_id, track_id: track_id || null }]
  })
  const inFolder =
    (files.data.folders ?? []).find((f) => f.folder === folder && (f.music_folder ?? null) === musicFolder)?.files ?? list.length
  return (
    <div className="space-y-3 border-t border-border bg-surface-2/30 px-3 py-3">
      {choices.length > 0 &&
        (canWrite ? (
          <div className="flex flex-wrap items-center gap-3">
            <Button variant="primary" size="sm" onClick={() => setReviewing(choices)}>
              Check the changes for {choices.length} {choices.length === 1 ? 'file' : 'files'}
            </Button>
            <span className="text-xs text-muted">The matches chosen below.</span>
          </div>
        ) : (
          <Notice>
            Allow changing files (
            <Link to="/settings/common/library/folders" className="underline">
              Settings → Library → Folders
            </Link>
            ) to write the matches into the files.
          </Notice>
        ))}
      <ul
        className="divide-y divide-border rounded-lg border border-border bg-surface"
        aria-label={`Files in ${folder || 'the music folder'}`}
      >
        {list.map((f) => (
          <FileRow key={f.file_id} file={f} value={choice(f)} onChange={(value) => setPicked((p) => ({ ...p, [f.file_id]: value }))} />
        ))}
      </ul>
      {inFolder > list.length && (
        <p className="text-xs text-muted">The first {list.length} are listed. Write these to see the next ones.</p>
      )}
      {reviewing && <Review libraryId={libraryId} choices={reviewing} onClose={() => setReviewing(null)} />}
    </div>
  )
}

function LastRun({ stats }: { stats: Record<string, unknown> }) {
  const n = (key: string) => Number(stats[key] ?? 0)
  const parts = [
    `${formatCount(n('identified'))} identified`,
    n('no_match') ? `${formatCount(n('no_match'))} not identified` : null,
    n('errors') ? `${formatCount(n('errors'))} couldn’t be read` : null,
  ].filter(Boolean)
  return <p className="text-xs text-muted">Last run: {parts.join(', ')}.</p>
}

function FileRow({ file, value, onChange }: { file: UnknownFile; value: string; onChange: (value: string) => void }) {
  const name = file.path.split('/').at(-1) ?? file.path
  const tags = [file.tags.title, file.tags.artist, file.tags.album].map((t) => (t ? String(t) : '—')).join(' · ')
  return (
    <li className="space-y-1.5 p-2.5">
      <div className="min-w-0">
        <p className="truncate font-mono text-xs" title={file.path}>
          {name}
        </p>
        <p className="truncate text-xs text-muted">
          {tags}
          {!file.in_plex && ' · not in the library'}
        </p>
      </div>
      {file.status === 'identified' ? (
        <Select
          size="sm"
          label={`Match for ${name}`}
          value={value}
          className="w-full min-w-0"
          options={[{ value: '', label: 'Leave this file alone' }, ...options(file)]}
          onChange={onChange}
        />
      ) : (
        <p className={`text-xs ${file.status === 'error' ? 'text-danger' : 'text-muted'}`}>
          {file.status === 'new'
            ? 'Not identified yet.'
            : file.status === 'no_match'
              ? 'AcoustID doesn’t recognise this file.'
              : file.error}
        </p>
      )}
    </li>
  )
}

function Review({ libraryId, choices, onClose }: { libraryId: number; choices: IdentityChoice[]; onClose: () => void }) {
  const preview = useIdentifyPreview(libraryId, choices)
  const apply = useIdentifyApply(libraryId)
  const data = preview.data
  return (
    <Dialog
      title="Write these tags?"
      subtitle={
        data
          ? `${formatCount(data.changes)} ${data.changes === 1 ? 'change' : 'changes'} in ${data.files.length} ${data.files.length === 1 ? 'file' : 'files'}. You can undo them from Edit → Tags → History.`
          : undefined
      }
      onClose={onClose}
    >
      <div className="space-y-4 text-sm">
        {preview.isPending && (
          <div className="flex justify-center py-6">
            <Spinner />
          </div>
        )}
        {preview.isError && <Notice tone="error">{errorMessage(preview.error)}</Notice>}
        {data && data.changes === 0 && <Notice>The files already have these tags.</Notice>}
        {data && data.changes > 0 && (
          <>
            <ul className="max-h-[50dvh] space-y-3 overflow-y-auto">
              {data.files.map((f) => {
                const ids = f.changes.filter((c) => c.field.startsWith('musicbrainz_')).length
                return (
                  <li key={f.file_id}>
                    <p className="truncate font-mono text-xs text-muted" title={f.path}>
                      {f.path}
                    </p>
                    <ul className="mt-1 space-y-0.5 text-xs">
                      {f.changes
                        .filter((c) => !c.field.startsWith('musicbrainz_'))
                        .map((c) => (
                          <li key={c.field} className="flex flex-wrap gap-x-2">
                            <span className="w-28 shrink-0 text-muted">{fieldLabel(c.field)}</span>
                            <span className="text-danger line-through decoration-1">{showOld(c)}</span>
                            <span aria-hidden>→</span>
                            <span className="font-medium text-ok">{showFieldValue(c.field, c.new_value)}</span>
                          </li>
                        ))}
                      {ids > 0 && (
                        <li className="text-muted">
                          + {ids} MusicBrainz {ids === 1 ? 'ID' : 'IDs'}
                        </li>
                      )}
                    </ul>
                  </li>
                )
              })}
            </ul>
            {apply.isError && <Notice tone="error">{errorMessage(apply.error)}</Notice>}
            <div className="flex justify-end gap-2">
              <Button variant="ghost" onClick={onClose}>
                Back
              </Button>
              <Button variant="primary" busy={apply.isPending} onClick={() => apply.mutate(choices, { onSuccess: onClose })}>
                Write {formatCount(data.changes)} {data.changes === 1 ? 'change' : 'changes'}
              </Button>
            </div>
          </>
        )}
      </div>
    </Dialog>
  )
}
