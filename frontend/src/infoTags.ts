import type { EditorFile } from './api/editor'
import type { MbCompare } from './api/info'
import type { TagValue } from './tags'

/**
 * The info panel's Tags tab, without React: what each field shows for the files in view (a
 * track's, or all of an album's), what MusicBrainz says about it, and the changes to write.
 *
 * A field that MusicBrainz agrees with gets a tick. Where it differs, its value is offered
 * below the field ("Use"); where the files have nothing, it's put in the field straight away
 * (lit up, with × to say no). Typing in a field changes it for every file in view. Nothing is
 * written until Save.
 */

/** The fields, in groups; a pair shares a row (track and disc numbers). */
export const TAG_GROUPS: { name: string; rows: (string | [string, string])[] }[] = [
  { name: 'Basic', rows: ['title', 'artist', 'album', 'albumartist', ['tracknumber', 'discnumber'], 'date', 'genre'] },
  { name: 'Credits', rows: ['composer', 'lyricist'] },
  { name: 'Release details', rows: ['label', 'catalognumber', 'barcode', 'releasecountry', 'originaldate'] },
  {
    name: 'Identifiers',
    rows: [
      'musicbrainz_trackid',
      'musicbrainz_releasetrackid',
      'musicbrainz_albumid',
      'musicbrainz_releasegroupid',
      'musicbrainz_artistid',
      'musicbrainz_albumartistid',
      'isrc',
    ],
  },
]
export const TAG_FIELDS = TAG_GROUPS.flatMap((g) => g.rows.flat())

/** Fields that hold several values: typed with "; " between. */
const LISTS = new Set(['genre'])

/** What the owner has done to the fields in view: typed (`typed`), took MusicBrainz's
 * (`taken`), or said no to MusicBrainz's that was put in an empty field (`refused`). */
export type TagChoices = { typed: Map<string, string>; taken: Set<string>; refused: Set<string> }
export const noChoices = (): TagChoices => ({ typed: new Map(), taken: new Set(), refused: new Set() })

/** Several files' values that aren't the same. */
export const DIFFERS = Symbol('differs')

export type TagCell = {
  field: string
  /** What the files say ("" none; DIFFERS: not the same in all of them). */
  file: string | typeof DIFFERS
  /** MusicBrainz has been asked. */
  checked: boolean
  /** Every file says what MusicBrainz does. */
  agrees: boolean
  /** What MusicBrainz says where it differs (DIFFERS: something else for each file;
   * null: nothing to offer). */
  offer: string | typeof DIFFERS | null
  /** MusicBrainz's is in the field (taken, or put in an empty field). */
  taking: boolean
  /** Typed in the field. */
  typed: string | undefined
  /** It would change something. */
  changed: boolean
  /** What the field shows. */
  value: string
}

const text = (v: TagValue | string[] | undefined): string => (v === null || v === undefined ? '' : Array.isArray(v) ? v.join('; ') : v)

const one = (values: string[]): string | typeof DIFFERS => (values.every((v) => v === values[0]) ? (values[0] ?? '') : DIFFERS)

export function tagCell(field: string, files: EditorFile[], compare: MbCompare | undefined, choices: TagChoices): TagCell {
  const mine = files.map((f) => text(f.known[field]))
  const file = one(mine)
  const byFile = new Map(compare?.files.map((c) => [c.file_id, c]) ?? [])
  const said = files.map((f) => byFile.get(f.file_id))
  const checked = compare !== undefined && compare.release !== null
  const agrees = checked && said.every((c) => c?.same.includes(field))
  const offers = said.flatMap((c) => (c && field in c.values ? [text(c.values[field])] : []))
  const offer = checked && offers.length ? one(offers) : null
  const typed = choices.typed.get(field)
  const empty = mine.every((v) => v === '')
  const taking = offer !== null && typed === undefined && (choices.taken.has(field) || (empty && !choices.refused.has(field)))
  const changed = typed === undefined ? taking : file === DIFFERS ? typed !== '' : typed !== file
  const value = typed ?? (taking ? (offer === DIFFERS ? '' : (offer ?? '')) : file === DIFFERS ? '' : file)
  return { field, file, checked, agrees, offer, taking, typed, changed, value }
}

/** A typed value as it's written: "" takes the tag out; genres are a list. */
function parse(field: string, typed: string): TagValue {
  const clean = typed.trim()
  if (clean === '') return null
  return LISTS.has(field)
    ? clean
        .split(';')
        .map((s) => s.trim())
        .filter(Boolean)
    : clean
}

const same = (a: TagValue | string[] | undefined, b: TagValue) => text(a) === text(b)

export type TagWrite = { file_id: number; field: string; value: TagValue }

/** The changes Save writes: what's typed, to every file in view; MusicBrainz's, to the files
 * it differs in (each its own). Only what changes a file. */
export function tagWrites(files: EditorFile[], compare: MbCompare | undefined, choices: TagChoices): TagWrite[] {
  const byFile = new Map(compare?.files.map((c) => [c.file_id, c]) ?? [])
  const out: TagWrite[] = []
  for (const field of TAG_FIELDS) {
    const cell = tagCell(field, files, compare, choices)
    if (!cell.changed) continue
    for (const f of files) {
      if (f.read_only) continue
      let value: TagValue
      if (cell.typed !== undefined) value = parse(field, cell.typed)
      else {
        const mb = byFile.get(f.file_id)
        if (!mb || !(field in mb.values)) continue
        value = mb.values[field] ?? null
      }
      if (!same(f.known[field], value)) out.push({ file_id: f.file_id, field, value })
    }
  }
  return out
}

/** Accept all: every offer taken (what's typed stays). */
export function acceptAll(files: EditorFile[], compare: MbCompare | undefined, choices: TagChoices): TagChoices {
  const taken = new Set(choices.taken)
  const refused = new Set(choices.refused)
  for (const field of TAG_FIELDS) {
    const cell = tagCell(field, files, compare, choices)
    if (cell.offer !== null && cell.typed === undefined) {
      taken.add(field)
      refused.delete(field)
    }
  }
  return { typed: choices.typed, taken, refused }
}

/** Cancel: back to what the files say (MusicBrainz's offers below the fields again). */
export function cancelAll(files: EditorFile[], compare: MbCompare | undefined, choices: TagChoices): TagChoices {
  const refused = new Set(choices.refused)
  for (const field of TAG_FIELDS) if (tagCell(field, files, compare, choices).taking) refused.add(field)
  return { typed: new Map(), taken: new Set(), refused }
}

type Numbered = { disc: number | null; number: number | null }

/** A track's "of how many", from its album as the library has it: the tracks on its disc,
 * and the discs. (None for an album's tags all at once.) */
export function totals(tracks: Numbered[], track: Numbered | null): Record<string, number> {
  if (!track) return {}
  const disc = (t: Numbered) => t.disc ?? 1
  const mine = tracks.filter((t) => disc(t) === disc(track))
  return {
    tracknumber: Math.max(mine.length, ...mine.map((t) => t.number ?? 0)),
    discnumber: Math.max(new Set(tracks.map(disc)).size, ...tracks.map(disc)),
  }
}
