import { useEffect, useState } from 'react'
import { errorMessage } from '../api/client'
import { useEditorSelection } from '../api/editor'
import { useEditTags, useFilesSummary } from '../api/files'
import { ARTIST_FIELDS, artistCell, artistWrites, type ArtistField } from '../artistTags'
import { formatCount, formatCountInText } from '../format'
import { rememberSaved, withSaved } from '../savedTags'
import { fieldLabel } from '../tags'
import { fieldFrame } from './looks'
import { Tooltip } from './Tooltip'
import { Button, Notice, Spinner } from './ui'

const SELECTION_MOST = 2000
const upper = (s: string) => s.charAt(0).toUpperCase() + s.slice(1)

/**
 * An artist's Tags tab (the server's owner): only the fields about the artist, in the files of
 * their albums. A field shows what most of the files say; typing changes those files and the
 * ones without it, and leaves a file that says something else (a guest on a track) as it is.
 * Written on Save, as an edit that can be undone in Edit → Tags → Changes.
 */
export function ArtistTags({
  libraryId,
  artistKey,
  name,
  onUnsaved,
  onSaved,
}: {
  libraryId: number
  artistKey: number
  name: string
  /** How many fields are changed and not saved (0 once saved, and when it goes away). */
  onUnsaved?: (fields: number) => void
  onSaved?: () => void
}) {
  const selection = useEditorSelection(libraryId, { artist_keys: [artistKey] })
  const summary = useFilesSummary(libraryId)
  const edit = useEditTags(libraryId)
  const [typed, setTyped] = useState<Map<ArtistField, string>>(new Map())
  const files = selection.data ? withSaved(selection.data.files, selection.dataUpdatedAt) : []
  const more = selection.data?.more === true
  const canWrite = (summary.data?.tag_editing ?? false) && files.some((f) => !f.read_only) && !more
  const cells = ARTIST_FIELDS.map((f) => artistCell(f, files, typed.get(f)))
  const changes = cells.filter((c) => c.changed).length
  const writes = artistWrites(files, typed)

  useEffect(() => onUnsaved?.(changes), [onUnsaved, changes])
  useEffect(() => () => onUnsaved?.(0), [onUnsaved])

  const save = () =>
    edit.mutate(
      { description: `${name}: artist tags from the info panel`, changes: writes },
      {
        onSuccess: (set) => {
          rememberSaved(set.id, writes)
          setTyped(new Map())
          onSaved?.()
        },
      },
    )
  const said = edit.isError
    ? `Not saved: ${errorMessage(edit.error)}`
    : changes
      ? `${formatCount(changes)} ${changes === 1 ? 'change' : 'changes'}`
      : edit.isPending
        ? 'Saving…'
        : ''

  return (
    <>
      <div className="min-h-0 flex-1 overflow-y-auto px-6 pb-6 pt-5 text-sm">
        {selection.isPending ? (
          <Spinner />
        ) : selection.isError ? (
          <Notice tone="error">{errorMessage(selection.error)}</Notice>
        ) : files.length === 0 ? (
          <p className="text-muted">None of their files are in your music folders: a friend’s music can’t be edited here.</p>
        ) : (
          <>
            <p className="mb-3.5 text-muted">
              {`The artist’s tags in the ${formatCountInText(files.length)} ${files.length === 1 ? 'file' : 'files'} of their albums. A change goes to the files that say what’s shown, or nothing.`}
            </p>
            {selection.data && selection.data.unread > 0 && (
              <p className="mb-3 flex items-center gap-2 text-muted" role="status">
                <Spinner small /> Reading every tag of {formatCountInText(selection.data.unread)}{' '}
                {selection.data.unread === 1 ? 'file' : 'files'}…
              </p>
            )}
            {more ? (
              <Notice tone="warn">
                They have more than {formatCount(SELECTION_MOST)} files, too many to change here. Change them in Edit → Tags.
              </Notice>
            ) : (
              !canWrite && <Notice tone="warn">Writing to the files is off: you can look, not change.</Notice>
            )}
            <div className="mt-1">
              {cells.map((c) => (
                <label key={c.field} className="grid gap-x-2 py-1 sm:grid-cols-[13rem_1fr]">
                  <span className="pt-2 text-muted">{fieldLabel(c.field)}</span>
                  <span className="min-w-0">
                    <span className="relative block">
                      <input
                        value={c.value}
                        readOnly={!canWrite}
                        aria-label={fieldLabel(c.field)}
                        onChange={(e) => setTyped((t) => new Map(t).set(c.field, e.target.value))}
                        className={`${fieldFrame} w-full px-2.5 py-2 pr-8 text-sm ${c.changed ? 'border-accent bg-accent/10' : ''}`}
                      />
                      {c.changed && canWrite && (
                        <Tooltip content="Keep what the files have" className="absolute right-1.5 top-1/2 -translate-y-1/2">
                          <button
                            type="button"
                            aria-label={`Keep what the files have: ${fieldLabel(c.field)}`}
                            onClick={() =>
                              setTyped((t) => {
                                const next = new Map(t)
                                next.delete(c.field)
                                return next
                              })
                            }
                            className="flex size-6 items-center justify-center rounded-full text-muted hover:bg-surface hover:text-text"
                          >
                            ×
                          </button>
                        </Tooltip>
                      )}
                    </span>
                    {c.others > 0 && (
                      <span className="block pb-0.5 pt-1 text-xs text-muted">
                        {`${upper(formatCountInText(c.others))} ${c.others === 1 ? 'file says' : 'files say'} something else, and ${c.others === 1 ? 'is' : 'are'} left as ${c.others === 1 ? 'it is' : 'they are'}.`}
                      </span>
                    )}
                  </span>
                </label>
              ))}
            </div>
          </>
        )}
      </div>
      {files.length > 0 && (
        <div className="flex items-center gap-2.5 border-t border-border px-4 py-3">
          <span className="min-w-0 flex-1 truncate pl-2 text-xs text-muted" role="status">
            {said}
          </span>
          <Button variant="ghost" disabled={!changes || edit.isPending} onClick={() => setTyped(new Map())}>
            Cancel
          </Button>
          <Tooltip content="Saving writes the tags to the files. Every change can be undone in Edit → Tags → Changes.">
            <Button variant="primary" busy={edit.isPending} disabled={!changes || !canWrite || writes.length === 0} onClick={save}>
              Save
            </Button>
          </Tooltip>
        </div>
      )}
    </>
  )
}
