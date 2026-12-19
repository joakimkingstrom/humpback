import type { EditorFile } from './api/editor'
import type { TagWrite } from './infoTags'
import type { TagValue } from './tags'

/**
 * An artist's Tags tab, without React: only the fields about the artist, across the files of
 * their albums. A field shows what most of the files say. Typing changes the files that say
 * that, or nothing; a file that says something else (a track with a guest, say) is left as it
 * is. Nothing is written until Save.
 */

/** The fields, in the order they're shown. */
export const ARTIST_FIELDS = [
  'artist',
  'albumartist',
  'artistsort',
  'albumartistsort',
  'musicbrainz_artistid',
  'musicbrainz_albumartistid',
] as const

export type ArtistField = (typeof ARTIST_FIELDS)[number]

export type ArtistCell = {
  field: ArtistField
  /** What most of the files say ("" when none says anything). */
  usual: string
  /** Files that say something else: left as they are. */
  others: number
  /** What the field shows. */
  value: string
  /** It would change something. */
  changed: boolean
}

const text = (v: TagValue | string[] | undefined): string => (v === null || v === undefined ? '' : Array.isArray(v) ? v.join('; ') : v)

/** The most said, the first of those said as often. */
function mostSaid(values: string[]): string {
  const counts = new Map<string, number>()
  for (const v of values) if (v !== '') counts.set(v, (counts.get(v) ?? 0) + 1)
  let best = ''
  let most = 0
  for (const [v, n] of counts)
    if (n > most) {
      best = v
      most = n
    }
  return best
}

export function artistCell(field: ArtistField, files: EditorFile[], typed: string | undefined): ArtistCell {
  const values = files.map((f) => text(f.known[field]))
  const usual = mostSaid(values)
  const others = values.filter((v) => v !== '' && v !== usual).length
  const value = typed ?? usual
  return { field, usual, others, value, changed: typed !== undefined && typed.trim() !== usual }
}

/** The changes to write: the typed fields, to the files that say what most do, or nothing
 * ("" takes the tag out of them). */
export function artistWrites(files: EditorFile[], typed: Map<ArtistField, string>): TagWrite[] {
  const out: TagWrite[] = []
  for (const field of ARTIST_FIELDS) {
    const cell = artistCell(field, files, typed.get(field))
    if (!cell.changed) continue
    const next = cell.value.trim()
    for (const f of files) {
      const now = text(f.known[field])
      if (f.read_only || (now !== '' && now !== cell.usual) || now === next) continue
      out.push({ file_id: f.file_id, field, value: next === '' ? null : next })
    }
  }
  return out
}
