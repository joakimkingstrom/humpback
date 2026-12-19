import type { EditorFile } from './api/editor'
import type { TagValue } from './tags'

/**
 * Tags saved in the info panel that the worker may not have written yet. Saved is saved: until
 * the files are read again after the write, the panel shows them as they'll be, not as they
 * were. Kept for this page load only.
 */

type Change = { file_id: number; field: string; value: TagValue }
/** `done`: when the write was seen finished (the files read after that say what's in them). */
type Saved = { setId: number; changes: Change[]; done: number | null }

let saved: Saved[] = []

/** A save the server has taken (`setId`: its change set). */
export function rememberSaved(setId: number, changes: Change[]) {
  saved = [...saved.filter((s) => s.setId !== setId), { setId, changes, done: null }]
}

/** The change sets as they are now: any of the saved ones no longer waiting or being written is
 * done. True when one has just finished (the files are to be read again). */
export function noteWritten(sets: { id: number; status: string }[] | undefined, now = Date.now()): boolean {
  let finished = false
  saved = saved.map((s) => {
    const set = sets?.find((x) => x.id === s.setId)
    if (s.done !== null || !set || set.status === 'queued' || set.status === 'running') return s
    finished = true
    return { ...s, done: now }
  })
  return finished
}

/** The files as they'll be once what was saved is written; `readAt`: when they were read. A
 * save that was written before they were read is in them already, and is let go. */
export function withSaved(files: EditorFile[], readAt: number): EditorFile[] {
  saved = saved.filter((s) => s.done === null || s.done >= readAt)
  if (!saved.length) return files
  const byFile = new Map<number, Change[]>()
  for (const s of saved) for (const c of s.changes) byFile.set(c.file_id, [...(byFile.get(c.file_id) ?? []), c])
  return files.map((f) => {
    const changes = byFile.get(f.file_id)
    if (!changes) return f
    const known = { ...f.known }
    for (const c of changes) known[c.field] = c.value === null ? [] : Array.isArray(c.value) ? c.value : [c.value]
    return { ...f, known }
  })
}

/** (Tests.) */
export function forgetSaved() {
  saved = []
}
