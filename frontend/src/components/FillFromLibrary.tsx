import { useState } from 'react'
import { errorMessage } from '../api/client'
import { useEditorFill, type EditorFile } from '../api/editor'
import { formatCount } from '../format'
import { fieldLabel, type TagValue } from '../tags'
import { Dialog } from './Dialog'
import { Segmented } from './Segmented'
import { Tooltip } from './Tooltip'
import { Button, Notice, Spinner } from './ui'

type Mode = 'leave' | 'fill' | 'overwrite'
export type Filled = Record<number, Record<string, TagValue>>

const files = (n: number) => `${formatCount(n)} ${n === 1 ? 'file' : 'files'}`

/**
 * "Fill in from the library": what Humpback knows about the files that their tags don't say
 * (genres, dates, labels, whose song a cover is, MusicBrainz IDs, your ratings…), field by
 * field. Empty tags are filled; a tag that says something else is only written over when
 * that field is set to. What's chosen goes into the editor as changes, reviewed as any other.
 */
export function FillFromLibrary({
  libraryId,
  chosen,
  current,
  onFill,
  onClose,
}: {
  libraryId: number
  /** The files being edited. */
  chosen: EditorFile[]
  /** What a file's field holds now (in the editor, changes included). */
  current: (file: EditorFile, field: string) => TagValue
  onFill: (values: Filled) => void
  onClose: () => void
}) {
  const fill = useEditorFill(
    libraryId,
    chosen.map((f) => f.file_id),
  )
  const [modes, setModes] = useState<Record<string, Mode>>({})

  const byId = new Map(chosen.map((f) => [f.file_id, f]))
  // Per field: the files it would fill (empty now) and those it would write over.
  const counts = new Map<string, { empty: number; differ: number }>()
  for (const offer of fill.data?.files ?? []) {
    const file = byId.get(offer.file_id)
    if (!file) continue
    for (const field of Object.keys(offer.values)) {
      const c = counts.get(field) ?? { empty: 0, differ: 0 }
      if (current(file, field) === null) c.empty++
      else c.differ++
      counts.set(field, c)
    }
  }
  const fields = (fill.data?.fields ?? []).filter((f) => counts.has(f))
  const identity = new Set(fill.data?.identity ?? [])
  const modeOf = (field: string): Mode => modes[field] ?? (counts.get(field)!.empty > 0 ? 'fill' : 'leave')

  const apply = () => {
    const out: Filled = {}
    for (const offer of fill.data?.files ?? []) {
      const file = byId.get(offer.file_id)
      if (!file) continue
      for (const [field, value] of Object.entries(offer.values)) {
        const mode = modeOf(field)
        if (mode === 'leave' || (mode === 'fill' && current(file, field) !== null)) continue
        out[file.file_id] = { ...out[file.file_id], [field]: value }
      }
    }
    onFill(out)
  }
  const writes = fields.reduce((n, f) => {
    const c = counts.get(f)!
    const mode = modeOf(f)
    return n + (mode === 'leave' ? 0 : mode === 'fill' ? c.empty : c.empty + c.differ)
  }, 0)

  return (
    <Dialog
      title="Fill in from the library"
      subtitle="What Humpback knows that the tags don’t say. Nothing is written until you review the changes."
      onClose={onClose}
    >
      {fill.isPending ? (
        <Spinner />
      ) : fill.isError ? (
        <Notice tone="error">{errorMessage(fill.error)}</Notice>
      ) : fields.length === 0 ? (
        <p className="text-sm text-muted">The tags already say everything the library knows about these files.</p>
      ) : (
        <div className="space-y-4">
          <ul className="divide-y divide-border">
            {fields.map((field) => {
              const c = counts.get(field)!
              const label = fieldLabel(field)
              return (
                <li key={field} className="flex flex-wrap items-center gap-x-4 gap-y-2 py-2">
                  <div className="min-w-0 flex-1">
                    {identity.has(field) ? (
                      <Tooltip content="Says which track, album, or artist a file is: think twice before writing over it">
                        <span className="text-sm font-medium">{label}</span>
                      </Tooltip>
                    ) : (
                      <span className="text-sm font-medium">{label}</span>
                    )}
                    <p className="text-xs text-muted">
                      {[c.empty > 0 && `empty in ${files(c.empty)}`, c.differ > 0 && `different in ${files(c.differ)}`]
                        .filter(Boolean)
                        .join(' · ')}
                    </p>
                  </div>
                  <Segmented<Mode>
                    size="sm"
                    label={label}
                    value={modeOf(field)}
                    onChange={(m) => setModes((all) => ({ ...all, [field]: m }))}
                    options={[
                      ['leave', 'Leave'],
                      ...(c.empty > 0 ? ([['fill', 'Fill empty']] as [Mode, string][]) : []),
                      ...(c.differ > 0 ? ([['overwrite', 'Overwrite']] as [Mode, string][]) : []),
                    ]}
                    tips={{
                      leave: 'Leave the tags as they are',
                      fill: `Write it into the ${files(c.empty)} with no ${label.toLocaleLowerCase()}`,
                      overwrite: `Write it into every file: the ${files(c.differ)} that say something else too`,
                    }}
                  />
                </li>
              )
            })}
          </ul>
          <div className="flex flex-wrap items-center gap-2">
            <Button variant="primary" disabled={writes === 0} onClick={apply}>
              Fill in {writes ? formatCount(writes) : ''} {writes === 1 ? 'tag' : 'tags'}
            </Button>
            <Button variant="ghost" onClick={onClose}>
              Cancel
            </Button>
          </div>
        </div>
      )}
    </Dialog>
  )
}
