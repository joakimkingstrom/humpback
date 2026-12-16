import { useMemo, useRef, useState, type MouseEvent } from 'react'
import type { EditorFile } from '../api/editor'
import { formatCount, formatDuration } from '../format'
import { EDITOR_ALWAYS, EDITOR_FIELDS, OTHER, fieldLabel, listField, sameValue, songName, type PlannedChange, type TagValue } from '../tags'
import { Select } from './Select'
import { FillFromLibrary } from './FillFromLibrary'
import { ReviewDialog } from './TagEditor'
import { Tooltip } from './Tooltip'
import { Button, Notice } from './ui'
import { fieldFrame, iconButton } from './looks'

const ITUNES = '----:com.apple.iTunes:'

/** An other tag's name across formats: "TXXX:MOOD", "----:com.apple.iTunes:MOOD" and
 * MOOD are one row. */
function otherName(key: string): string {
  if (key.startsWith('TXXX:')) return key.slice(5)
  if (key.startsWith(ITUNES)) return key.slice(ITUNES.length)
  return key
}

/** What a file calls an other tag: the key it has, or the one its format writes it under. */
function otherKey(file: EditorFile, name: string): string | null {
  const folded = name.toLocaleLowerCase()
  const have = Object.keys(file.other).find((k) => otherName(k).toLocaleLowerCase() === folded)
  if (have) return have
  if (file.family === 'id3') return `TXXX:${name}`
  if (file.family === 'mp4') return `${ITUNES}${name}`
  if (file.family === 'vorbis' || file.family === 'ape') return name
  return null // (read only, or not read yet)
}

/** A row's field for one file: a known field, or "other:" its own key for the tag. */
function fieldOf(file: EditorFile, row: string): string | null {
  if (!row.startsWith(OTHER)) return row
  const key = otherKey(file, row.slice(OTHER.length))
  return key === null ? null : OTHER + key
}

function original(file: EditorFile, field: string): TagValue {
  const values = field.startsWith(OTHER) ? file.other[field.slice(OTHER.length)] : file.known[field]
  if (!values?.length) return null
  return listField(field) ? values : values.join('; ')
}

function asInput(value: TagValue): string {
  if (value === null) return ''
  return Array.isArray(value) ? value.join('; ') : value
}

function parse(field: string, text: string): TagValue {
  if (listField(field)) {
    const items = text
      .split(';')
      .map((v) => v.trim())
      .filter(Boolean)
    return items.length ? items : null
  }
  const value = text.trim()
  return value || null
}

type Drafts = Record<number, Record<string, TagValue>>

/**
 * The tag editor's table, Picard-like: every tag of the chosen files, a row each. A value the
 * files share is shown; where they differ, "(different values)" until something is typed,
 * which goes to every file (the files picked below, or all of them). Nothing is written
 * until the changes are reviewed.
 */
export function TagTable({ libraryId, files, canWrite }: { libraryId: number; files: EditorFile[]; canWrite: boolean }) {
  const [drafts, setDrafts] = useState<Drafts>({})
  const [picked, setPicked] = useState<Set<number>>(new Set())
  const [added, setAdded] = useState<string[]>([])
  const [naming, setNaming] = useState(false)
  const [newName, setNewName] = useState('')
  const [reviewing, setReviewing] = useState(false)
  const [filling, setFilling] = useState(false)
  // What's typed in each row as it was typed (spaces and semicolons included), for the files
  // picked when it was typed.
  const [texts, setTexts] = useState<Record<string, string>>({})
  const last = useRef<number | null>(null)
  const changePicked = (update: (p: Set<number>) => Set<number>) => {
    setPicked(update)
    setTexts({})
  }

  const editable = files.filter((f) => !f.error)
  const focused = picked.size ? editable.filter((f) => picked.has(f.file_id)) : editable
  const value = (file: EditorFile, field: string): TagValue =>
    field in (drafts[file.file_id] ?? {}) ? drafts[file.file_id][field] : original(file, field)

  // The rows: the fields always listed, every known field a file has (or is given), then
  // every other tag by its name.
  const rows = useMemo(() => {
    const has = new Set<string>(EDITOR_ALWAYS)
    const others = new Map<string, string>()
    for (const f of focused) {
      for (const field of Object.keys(f.known)) has.add(field)
      for (const key of Object.keys(f.other)) {
        const name = otherName(key)
        if (!others.has(name.toLocaleLowerCase())) others.set(name.toLocaleLowerCase(), name)
      }
      for (const field of Object.keys(drafts[f.file_id] ?? {})) {
        if (field.startsWith(OTHER)) {
          const name = otherName(field.slice(OTHER.length))
          if (!others.has(name.toLocaleLowerCase())) others.set(name.toLocaleLowerCase(), name)
        } else has.add(field)
      }
    }
    for (const row of added) {
      if (row.startsWith(OTHER)) {
        const name = row.slice(OTHER.length)
        if (!others.has(name.toLocaleLowerCase())) others.set(name.toLocaleLowerCase(), name)
      } else has.add(row)
    }
    const known = EDITOR_FIELDS.filter((f) => has.has(f))
    const other = [...others.values()].sort((a, b) => a.localeCompare(b)).map((n) => OTHER + n)
    return { known, other }
  }, [focused, drafts, added])

  const changes: PlannedChange[] = []
  for (const f of editable) {
    for (const [field, typed] of Object.entries(drafts[f.file_id] ?? {})) {
      const old = original(f, field)
      if (!sameValue(old, typed)) changes.push({ file_id: f.file_id, field, value: typed, old, path: f.path, songTitle: songName(f.path) })
    }
  }

  const setRow = (row: string, text: string | null) => {
    setTexts((t) => ({ ...t, [row]: text ?? '' }))
    setDrafts((d) => {
      const next = { ...d }
      for (const f of focused) {
        const field = fieldOf(f, row)
        if (field === null) continue
        next[f.file_id] = { ...next[f.file_id], [field]: text === null ? null : parse(field, text) }
      }
      return next
    })
  }
  const revertRow = (row: string) => {
    setTexts(({ [row]: _gone, ...rest }) => rest)
    setDrafts((d) => {
      const next = { ...d }
      for (const f of focused) {
        const field = fieldOf(f, row)
        if (field === null || !next[f.file_id]) continue
        const { [field]: _gone, ...rest } = next[f.file_id]
        next[f.file_id] = rest
      }
      return next
    })
  }

  const pick = (e: MouseEvent, index: number) => {
    const id = editable[index].file_id
    if (e.shiftKey && last.current !== null) {
      const [from, to] = [Math.min(last.current, index), Math.max(last.current, index)]
      changePicked(() => new Set(editable.slice(from, to + 1).map((f) => f.file_id)))
    } else if (e.metaKey || e.ctrlKey) {
      changePicked((p) => {
        const next = new Set(p)
        if (next.has(id)) next.delete(id)
        else next.add(id)
        return next
      })
      last.current = index
    } else {
      changePicked((p) => (p.size === 1 && p.has(id) ? new Set() : new Set([id])))
      last.current = index
    }
  }

  const readOnly = !canWrite || focused.some((f) => f.read_only)
  const notKnown = EDITOR_FIELDS.filter((f) => !rows.known.includes(f))

  const row = (rowName: string) => {
    const fields = focused.map((f) => fieldOf(f, rowName))
    const values = focused.map((f, i) => (fields[i] === null ? null : value(f, fields[i]!)))
    const same = values.every((v) => sameValue(v, values[0]))
    const changed = focused.some((f, i) => fields[i] !== null && fields[i]! in (drafts[f.file_id] ?? {}))
    const label = fieldLabel(rowName)
    const other = rowName.startsWith(OTHER)
    const id = `tag-${rowName}`
    return (
      <tr key={rowName} className={changed ? 'bg-accent/5' : undefined}>
        <th scope="row" className="w-48 px-2 py-1 text-left align-middle font-normal text-muted">
          <label htmlFor={id} className={`block truncate ${other ? 'font-mono text-xs' : ''}`} title={label}>
            {label}
          </label>
        </th>
        <td className="px-1 py-1">
          <input
            id={id}
            value={rowName in texts ? texts[rowName] : same ? asInput(values[0] ?? null) : ''}
            placeholder={same ? undefined : '(different values)'}
            disabled={readOnly || fields.every((f) => f === null)}
            onChange={(e) => setRow(rowName, e.target.value)}
            className={`w-full ${fieldFrame} px-2 py-1 text-sm ${rowName.startsWith('musicbrainz_') || rowName === 'acoustid_id' ? 'font-mono text-xs' : ''}`}
          />
        </td>
        <td className="w-16 whitespace-nowrap px-1 py-1 text-right">
          {changed && (
            <Tooltip content="Back to what the files have">
              <button type="button" className={iconButton} aria-label={`Undo the change to ${label}`} onClick={() => revertRow(rowName)}>
                <svg viewBox="0 0 16 16" className="size-4" aria-hidden>
                  <path
                    d="M3.5 6.5h6.5a3 3 0 0 1 0 6H6.5M3.5 6.5l3-3M3.5 6.5l3 3"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="1.5"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                  />
                </svg>
              </button>
            </Tooltip>
          )}
          {!readOnly && values.some((v) => v !== null) && (
            <Tooltip content={`Remove ${label} from ${focused.length === 1 ? 'the file' : `the ${formatCount(focused.length)} files`}`}>
              <button type="button" className={iconButton} aria-label={`Remove ${label}`} onClick={() => setRow(rowName, null)}>
                <svg viewBox="0 0 16 16" className="size-4" aria-hidden>
                  <path d="M4 4l8 8M12 4l-8 8" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
                </svg>
              </button>
            </Tooltip>
          )}
        </td>
      </tr>
    )
  }

  if (editable.length === 0) return <p className="text-sm text-muted">None of these files could be read.</p>

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span className="mr-auto text-muted">
          {picked.size
            ? `Editing ${formatCount(focused.length)} of ${formatCount(editable.length)} files`
            : `Editing ${editable.length === 1 ? 'the file' : `all ${formatCount(editable.length)} files`}`}
        </span>
        {picked.size > 0 && (
          <Button size="sm" variant="ghost" onClick={() => changePicked(() => new Set())}>
            Edit all of them
          </Button>
        )}
      </div>
      {!canWrite ? (
        <Notice tone="warn">Writing to the files is off: you can look, not change.</Notice>
      ) : (
        focused.some((f) => f.read_only) && <Notice tone="warn">Some of these files are in a read-only folder.</Notice>
      )}

      <table className="w-full text-sm">
        <tbody>{rows.known.map(row)}</tbody>
      </table>
      {rows.other.length > 0 && (
        <div>
          <h3 className="mb-1 text-xs font-semibold uppercase tracking-wider text-muted">Other tags</h3>
          <table className="w-full text-sm">
            <tbody>{rows.other.map(row)}</tbody>
          </table>
        </div>
      )}
      {!readOnly && (
        <div className="flex flex-wrap items-center gap-2">
          <Select
            size="sm"
            label="Add a field"
            value=""
            options={[
              { value: '', label: 'Add a field' },
              ...notKnown.map((f) => ({ value: f, label: fieldLabel(f) })),
              { value: OTHER, label: 'Another tag, by its name…', group: 'Other' },
            ]}
            onChange={(v) => {
              if (v === OTHER) setNaming(true)
              else if (v) setAdded((a) => [...a, v])
            }}
          />
          {naming && (
            <form
              className="flex items-center gap-2"
              onSubmit={(e) => {
                e.preventDefault()
                const name = newName.trim()
                if (name) setAdded((a) => [...a, OTHER + name])
                setNewName('')
                setNaming(false)
              }}
            >
              <input
                autoFocus
                aria-label="The tag’s name"
                placeholder="The tag’s name"
                value={newName}
                maxLength={200}
                onChange={(e) => setNewName(e.target.value)}
                className={`${fieldFrame} px-2 py-1 font-mono text-xs`}
              />
              <Button size="sm" type="submit">
                Add
              </Button>
            </form>
          )}
        </div>
      )}

      <div className="flex flex-wrap items-center gap-2">
        <Button variant="primary" disabled={changes.length === 0} onClick={() => setReviewing(true)}>
          Review {changes.length || ''} {changes.length === 1 ? 'change' : 'changes'}
        </Button>
        {!readOnly && (
          <Tooltip content="What Humpback knows that the tags don’t say: genres, dates, labels, who a cover’s original is by, MusicBrainz IDs, your ratings">
            <Button onClick={() => setFilling(true)}>Fill in from the library</Button>
          </Tooltip>
        )}
        {changes.length > 0 && (
          <Button
            variant="ghost"
            onClick={() => {
              setDrafts({})
              setTexts({})
            }}
          >
            Forget the changes
          </Button>
        )}
        <p className="text-xs text-muted">Separate several values with semicolons. Leave empty to remove the tag.</p>
      </div>

      <div>
        <h3 className="mb-1 text-xs font-semibold uppercase tracking-wider text-muted">
          Files{' '}
          <span className="font-normal normal-case tracking-normal">(click to edit some of them; Ctrl or ⌘ and Shift to choose more)</span>
        </h3>
        <ul className="max-h-[40dvh] divide-y divide-border overflow-y-auto rounded-xl border border-border">
          {editable.map((f, i) => {
            const on = picked.has(f.file_id)
            const title = asInput(value(f, 'title')) || songName(f.path)
            return (
              <li key={f.file_id}>
                <button
                  type="button"
                  aria-pressed={on}
                  onClick={(e) => pick(e, i)}
                  className={`grid w-full grid-cols-[3rem_1fr_auto] items-baseline gap-2 px-3 py-1.5 text-left text-sm ${on ? 'bg-accent/15' : 'hover:bg-surface-2'}`}
                >
                  <span className="text-muted tabular-nums">{asInput(value(f, 'tracknumber'))}</span>
                  <span className="min-w-0">
                    <span className="block truncate">{title}</span>
                    <span className="block truncate font-mono text-xs text-muted" title={f.path}>
                      {f.path}
                    </span>
                  </span>
                  <span className="text-xs text-muted tabular-nums">{f.duration_ms ? formatDuration(f.duration_ms) : ''}</span>
                </button>
              </li>
            )
          })}
        </ul>
        {files.length > editable.length && (
          <p className="mt-1 text-xs text-muted">
            {formatCount(files.length - editable.length)} {files.length - editable.length === 1 ? 'file couldn’t' : 'files couldn’t'} be
            read.
          </p>
        )}
      </div>

      {filling && (
        <FillFromLibrary
          libraryId={libraryId}
          chosen={focused}
          current={value}
          onClose={() => setFilling(false)}
          onFill={(filled) => {
            setFilling(false)
            setTexts({})
            setDrafts((d) => {
              const next = { ...d }
              for (const [id, values] of Object.entries(filled)) next[Number(id)] = { ...next[Number(id)], ...values }
              return next
            })
          }}
        />
      )}
      {reviewing && (
        <ReviewDialog
          libraryId={libraryId}
          changes={changes}
          onClose={() => setReviewing(false)}
          onWritten={() => {
            setReviewing(false)
            setDrafts({})
            setTexts({})
            setAdded([])
          }}
        />
      )}
    </div>
  )
}
