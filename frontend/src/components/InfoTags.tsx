import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import type { Schemas } from '../api/client'
import { errorMessage } from '../api/client'
import { useEditorSelection } from '../api/editor'
import { useEditTags, useFilesSummary, useTagHistory } from '../api/files'
import { useMbCompare, type MbCompare } from '../api/info'
import { formatCount, formatCountInText } from '../format'
import {
  acceptAll,
  cancelAll,
  DIFFERS,
  noChoices,
  TAG_GROUPS,
  tagCell,
  tagWrites,
  totals,
  type TagCell,
  type TagChoices,
} from '../infoTags'
import { noteWritten, rememberSaved, withSaved } from '../savedTags'
import { fieldLabel, releaseFacts } from '../tags'
import { fieldFrame } from './looks'
import { Cover, ReleaseSearch } from './MusicBrainzLookup'
import { Tooltip } from './Tooltip'
import { Button, Notice, Spinner } from './ui'

type Album = Schemas['AlbumDetail']
type Track = Album['tracks'][number]

const LABELS: Record<string, string> = { tracknumber: 'Track', discnumber: 'Disc' }
const label = (field: string) => LABELS[field] ?? fieldLabel(field).replace(/ ID$/, '')

const FOUND: Record<string, string> = {
  tags: 'named in the files',
  sound: 'found by what the files sound like',
  search: 'found by searching',
}

/**
 * The Tags tab (the server's owner): the tags of the track's file, or of all
 * the album's files at once, to edit. Check MusicBrainz finds the release and compares: a
 * tick where the files say the same, MusicBrainz's value below a field where it differs, and
 * in an empty field straight away (lit up, × to say no). Written on Save, as an edit that
 * can be undone in Edit → Tags → History.
 */
export function InfoTags({
  libraryId,
  album,
  track,
  onUnsaved,
  onSaved,
}: {
  libraryId: number
  album: Album
  track: Track | null
  /** How many fields are changed and not saved (0 once saved, and when it goes away). */
  onUnsaved?: (fields: number) => void
  /** Saved: the server has taken the changes, to write to the files. */
  onSaved?: () => void
}) {
  const albumKey = album.item_key
  const selection = useEditorSelection(libraryId, { album_keys: [albumKey] })
  const summary = useFilesSummary(libraryId)
  const [ask, setAsk] = useState<{ releaseId: string | null } | null>(null)
  const [picking, setPicking] = useState(false)
  const [search, setSearch] = useState({ album: album.title, artist: album.artist_title ?? '' })
  const compare = useMbCompare(libraryId, albumKey, ask)
  const [choices, setChoices] = useState<TagChoices>(noChoices)
  const edit = useEditTags(libraryId)
  const history = useTagHistory(libraryId, { album: albumKey })
  const [setId, setSetId] = useState<number | null>(null)
  // (The choices as they were saved: they're saved, whether or not the worker has written them.)
  const [sent, setSent] = useState<TagChoices | null>(null)
  const written = setId === null ? undefined : history.data?.find((s) => s.id === setId)
  // (Only while the server takes it: once it has, it's saved, however long the files take.)
  const saving = edit.isPending

  // Written: compared again, as the files now say what was picked.
  const status = written?.status
  const refetch = compare.refetch
  const asked = ask !== null
  useEffect(() => {
    if (asked && (status === 'applied' || status === 'partial')) void refetch()
  }, [asked, status, refetch])

  // Saved is saved: what was saved shows until the files are read again after it's written.
  const qc = useQueryClient()
  useEffect(() => {
    if (noteWritten(history.data)) void qc.invalidateQueries({ queryKey: ['servers', libraryId, 'files', 'editor'] })
  }, [history.data, qc, libraryId])
  const all = selection.data ? withSaved(selection.data.files, selection.dataUpdatedAt) : []
  const files = track ? all.filter((f) => f.item_key === track.item_key) : all
  const canWrite = (summary.data?.tag_editing ?? false) && files.some((f) => !f.read_only)
  const mb = compare.data
  const cells = new Map(TAG_GROUPS.flatMap((g) => g.rows.flat()).map((f) => [f, tagCell(f, files, mb, choices)]))
  const changed = [...cells.values()].filter((c) => c.changed).length
  const changes = sent === choices && status !== 'partial' && status !== 'failed' ? 0 : changed
  const open = [...cells.values()].filter((c) => c.offer !== null && !c.taking && c.typed === undefined).length
  const writes = tagWrites(files, mb, choices)
  const many = !track
  const of = totals(album.tracks, track)

  const save = () =>
    edit.mutate(
      { description: `${track ? track.title : album.title}: tags from the info panel`, changes: writes },
      {
        onSuccess: (set) => {
          rememberSaved(set.id, writes)
          setSetId(set.id)
          setSent(choices)
          onSaved?.()
        },
      },
    )

  useEffect(() => onUnsaved?.(changes), [onUnsaved, changes])
  useEffect(() => () => onUnsaved?.(0), [onUnsaved])

  const said = (() => {
    if (edit.isError) return `Not saved: ${errorMessage(edit.error)}`
    if (changes) return `${formatCount(changes)} ${changes === 1 ? 'change' : 'changes'}`
    if (saving) return 'Saving…'
    if (setId === null) return ''
    if (!written || (written.status !== 'partial' && written.status !== 'failed')) return 'Saved'
    if (written.status === 'partial') return 'Partly saved: see Edit → Tags → History'
    return `Not saved${written.error ? `: ${written.error}` : ''}`
  })()

  return (
    <>
      <div className="min-h-0 flex-1 overflow-y-auto px-6 pb-6 pt-5 text-sm">
        {selection.isPending ? (
          <Spinner />
        ) : selection.isError ? (
          <Notice tone="error">{errorMessage(selection.error)}</Notice>
        ) : files.length === 0 ? (
          <p className="text-muted">None of its files are in your music folders: a friend’s music can’t be edited here.</p>
        ) : picking ? (
          <div className="space-y-3">
            <Button size="sm" variant="ghost" onClick={() => setPicking(false)}>
              ← Back to the tags
            </Button>
            <ReleaseSearch
              libraryId={libraryId}
              albumKey={albumKey}
              search={search}
              onSearch={setSearch}
              fileCount={all.length}
              onPick={(r) => {
                setPicking(false)
                // (What was typed stays; what was taken or turned down was the other release's.)
                setChoices((c) => ({ ...noChoices(), typed: c.typed }))
                setAsk({ releaseId: r.id })
              }}
            />
          </div>
        ) : (
          <>
            <div className="mb-3.5 flex flex-wrap items-center justify-between gap-2">
              <p className="text-muted">
                {many ? `The tags of all ${formatCountInText(files.length)} tracks, changed together.` : 'The tags in this track’s file.'}
              </p>
              <Tooltip content="Finds this release on MusicBrainz and compares its tags with the files’. Nothing changes until you save.">
                <Button size="sm" busy={compare.isFetching} onClick={() => (ask ? void compare.refetch() : setAsk({ releaseId: null }))}>
                  <SearchIcon /> Check MusicBrainz
                </Button>
              </Tooltip>
            </div>
            {selection.data && selection.data.unread > 0 && (
              <p className="mb-3 flex items-center gap-2 text-muted" role="status">
                <Spinner small /> Reading every tag of {formatCountInText(selection.data.unread)}{' '}
                {selection.data.unread === 1 ? 'file' : 'files'}…
              </p>
            )}
            {!canWrite && <Notice tone="warn">Writing to the files is off: you can look, not change.</Notice>}
            {compare.isError && <Notice tone="error">{errorMessage(compare.error)}</Notice>}
            {mb && <Match libraryId={libraryId} mb={mb} onAnother={() => setPicking(true)} />}
            {TAG_GROUPS.map((g) => (
              <section key={g.name} aria-label={g.name} className="mb-4">
                <h3 className="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-muted">{g.name}</h3>
                {g.rows.map((row) =>
                  Array.isArray(row) ? (
                    <div key={row.join()} className="grid gap-x-2 py-1 sm:grid-cols-[8.5rem_1fr]">
                      <span className="pt-2 text-muted">{label(row[0])}</span>
                      <div className="flex min-w-0 items-start gap-2.5">
                        <Field cell={cells.get(row[0])!} many={many} short of={of[row[0]]} readOnly={!canWrite} onChoose={setChoices} />
                        <span className="pt-2 text-muted">{label(row[1])}</span>
                        <Field cell={cells.get(row[1])!} many={many} short of={of[row[1]]} readOnly={!canWrite} onChoose={setChoices} />
                      </div>
                    </div>
                  ) : (
                    <label key={row} className="grid gap-x-2 py-1 sm:grid-cols-[8.5rem_1fr]">
                      <span className="pt-2 text-muted">{label(row)}</span>
                      <Field cell={cells.get(row)!} many={many} readOnly={!canWrite} onChoose={setChoices} />
                    </label>
                  ),
                )}
              </section>
            ))}
          </>
        )}
      </div>
      {files.length > 0 && !picking && (
        <div className="flex items-center gap-2.5 border-t border-border px-4 py-3">
          <Tooltip
            content={`Saving writes the tags to the ${many ? 'files' : 'file'}. Every change can be undone in Edit → Tags → History.`}
          >
            <button
              type="button"
              aria-label="About saving"
              className="flex size-8 items-center justify-center rounded-full text-muted hover:bg-surface-2 hover:text-text"
            >
              <svg
                viewBox="0 0 24 24"
                className="size-[18px]"
                fill="none"
                stroke="currentColor"
                strokeWidth={2}
                strokeLinecap="round"
                aria-hidden
              >
                <circle cx="12" cy="12" r="9" />
                <path d="M12 11v6M12 7.5v.01" />
              </svg>
            </button>
          </Tooltip>
          <span className="min-w-0 flex-1 truncate text-xs text-muted" role="status">
            {said}
          </span>
          <Button variant="ghost" disabled={!changes || saving} onClick={() => setChoices((c) => cancelAll(files, mb, c))}>
            Cancel
          </Button>
          {mb?.release && (
            <Button disabled={!open || saving} onClick={() => setChoices((c) => acceptAll(files, mb, c))}>
              Accept all
            </Button>
          )}
          <Button variant="primary" busy={saving} disabled={!changes || !canWrite || writes.length === 0} onClick={save}>
            Save
          </Button>
        </div>
      )}
    </>
  )
}

function SearchIcon() {
  return (
    <svg viewBox="0 0 24 24" className="size-4" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" aria-hidden>
      <circle cx="11" cy="11" r="7" />
      <path d="m20 20-3.5-3.5" />
    </svg>
  )
}

/** The release it was compared with, and a way to pick another. */
function Match({ libraryId, mb, onAnother }: { libraryId: number; mb: MbCompare; onAnother: () => void }) {
  const r = mb.release
  if (!r)
    return (
      <div className="mb-3.5 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-border p-3">
        <p className="text-muted">MusicBrainz has no release that fits{mb.note ? `: ${mb.note}` : '.'}</p>
        <Button size="sm" variant="ghost" onClick={onAnother}>
          Find one…
        </Button>
      </div>
    )
  return (
    <div className="mb-3.5 grid grid-cols-[3.25rem_1fr_auto] items-center gap-3 rounded-xl border border-accent bg-accent/10 p-3">
      <Cover libraryId={libraryId} id={r.id} className="size-[3.25rem]" />
      <div className="min-w-0">
        <p className="truncate font-semibold">
          {r.title} · {r.artist}
        </p>
        <p className="text-xs text-muted">
          MusicBrainz: {releaseFacts(r)} · {mb.source ? FOUND[mb.source] : 'picked'}
          {mb.note ? ` (${mb.note})` : ''}
        </p>
      </div>
      <Button size="sm" variant="ghost" onClick={onAnother}>
        Another release…
      </Button>
    </div>
  )
}

function Field({
  cell,
  many,
  short = false,
  of: outOf,
  readOnly,
  onChoose,
}: {
  cell: TagCell
  many: boolean
  short?: boolean
  /** Out of how many (a track's number, its disc's), shown at the field's end. */
  of?: number
  readOnly: boolean
  onChoose: (change: (c: TagChoices) => TagChoices) => void
}) {
  const { field } = cell
  // (Many files say it themselves, "6/20": not said twice.)
  const of = cell.value.includes('/') ? undefined : outOf
  const keep = many ? 'Keep what the files have' : 'Keep what the file has'
  const placeholder =
    cell.typed === undefined && cell.taking && cell.offer === DIFFERS
      ? short
        ? '(each its own)'
        : '(one for each track, from MusicBrainz)'
      : cell.file === DIFFERS
        ? short
          ? '(differs)'
          : '(differs between tracks)'
        : ''
  const type = (value: string) => onChoose((c) => ({ ...c, typed: new Map(c.typed).set(field, value) }))
  const use = () =>
    onChoose((c) => {
      const refused = new Set(c.refused)
      refused.delete(field)
      return { ...c, taken: new Set(c.taken).add(field), refused }
    })
  const clear = () =>
    onChoose((c) => {
      const typed = new Map(c.typed)
      typed.delete(field)
      const taken = new Set(c.taken)
      taken.delete(field)
      return { typed, taken, refused: new Set(c.refused).add(field) }
    })
  const tick = cell.checked && cell.agrees && cell.typed === undefined
  const hint = cell.checked && cell.offer !== null && !cell.taking && cell.typed === undefined
  return (
    <span className={`grid min-w-0 grid-cols-[1.625rem_1fr] items-center ${short ? 'shrink-0' : 'flex-1'}`}>
      <span className="flex h-9 items-center text-accent">
        {tick && (
          <Tooltip content={many ? 'Same as MusicBrainz, on every track' : 'Same as MusicBrainz'}>
            <span tabIndex={0} aria-label="Same as MusicBrainz" role="img" className="flex rounded-sm">
              <svg
                viewBox="0 0 24 24"
                className="size-5"
                fill="none"
                stroke="currentColor"
                strokeWidth={2.6}
                strokeLinecap="round"
                strokeLinejoin="round"
                aria-hidden
              >
                <path d="M5 12.5l4.5 4.5L19 7.5" />
              </svg>
            </span>
          </Tooltip>
        )}
      </span>
      <span className="relative min-w-0">
        <input
          value={cell.value}
          placeholder={placeholder}
          readOnly={readOnly}
          aria-label={label(field)}
          aria-description={of ? `of ${of}` : undefined}
          onChange={(e) => type(e.target.value)}
          className={`${fieldFrame} ${short ? (of ? 'w-28' : 'w-24') : 'w-full'} px-2.5 py-2 ${
            of ? (cell.changed && !readOnly ? 'pr-[4.5rem]' : 'pr-12') : 'pr-8'
          } text-sm placeholder:italic placeholder:text-muted ${cell.changed ? 'border-accent bg-accent/10' : ''}`}
        />
        {of ? (
          <span
            aria-hidden
            className={`pointer-events-none absolute top-1/2 -translate-y-1/2 text-sm tabular-nums text-muted ${
              cell.changed && !readOnly ? 'right-8' : 'right-2.5'
            }`}
          >
            / {of}
          </span>
        ) : null}
        {cell.changed && !readOnly && (
          <Tooltip content={keep} className="absolute right-1.5 top-1/2 -translate-y-1/2">
            <button
              type="button"
              aria-label={`${keep}: ${label(field)}`}
              onClick={clear}
              className="flex size-6 items-center justify-center rounded-full text-muted hover:bg-surface hover:text-text"
            >
              ×
            </button>
          </Tooltip>
        )}
      </span>
      {hint && (
        <span className="col-start-2 flex flex-wrap items-center gap-x-2.5 gap-y-1 pb-0.5 pt-1 text-xs text-muted">
          MusicBrainz: <span className="font-medium text-text">{cell.offer === DIFFERS ? 'one for each track' : cell.offer}</span>
          {!readOnly && (
            <button type="button" onClick={use} className="font-semibold text-accent hover:underline">
              Use
            </button>
          )}
        </span>
      )}
    </span>
  )
}
