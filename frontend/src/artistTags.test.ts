import { expect, it } from 'vitest'
import type { EditorFile } from './api/editor'
import { artistCell, artistWrites, type ArtistField } from './artistTags'

const file = (id: number, known: Record<string, string[]>, read_only = false): EditorFile => ({
  file_id: id,
  folder_id: 1,
  path: `${id}.flac`,
  format: 'flac',
  duration_ms: 1000,
  item_key: id,
  error: null,
  read_only,
  family: 'vorbis',
  known,
  other: {},
  complete: true,
})

const files = [
  file(1, { artist: ['Saxon'], albumartist: ['Saxon'] }),
  file(2, { artist: ['Saxon'], albumartist: ['Saxon'], artistsort: ['Saxon'] }),
  file(3, { artist: ['Saxon feat. Biff'], albumartist: ['Saxon'] }),
  file(4, { artist: ['Saxon'], albumartist: ['Saxon'] }, true),
]
const typed = (entries: [ArtistField, string][]) => new Map(entries)

it('shows what most of the files say, and how many say something else', () => {
  expect(artistCell('artist', files, undefined)).toEqual({
    field: 'artist',
    usual: 'Saxon',
    others: 1,
    value: 'Saxon',
    changed: false,
  })
  expect(artistCell('musicbrainz_artistid', files, undefined).usual).toBe('')
  expect(artistCell('artist', files, 'Saxon ').changed).toBe(false)
  expect(artistCell('artist', files, 'SAXON').changed).toBe(true)
})

it('changes the files that say what most do, or nothing, and leaves the rest', () => {
  // (The guest's track and the read-only file stay as they are.)
  expect(artistWrites(files, typed([['artist', 'SAXON']]))).toEqual([
    { file_id: 1, field: 'artist', value: 'SAXON' },
    { file_id: 2, field: 'artist', value: 'SAXON' },
  ])
  // A sort name only one file has: put in the files without one.
  expect(artistWrites(files, typed([['artistsort', 'Saxon, The']]))).toEqual([
    { file_id: 1, field: 'artistsort', value: 'Saxon, The' },
    { file_id: 2, field: 'artistsort', value: 'Saxon, The' },
    { file_id: 3, field: 'artistsort', value: 'Saxon, The' },
  ])
  // Emptied: taken out of the files that had it.
  expect(artistWrites(files, typed([['artistsort', '']]))).toEqual([{ file_id: 2, field: 'artistsort', value: null }])
  expect(artistWrites(files, typed([['albumartist', 'Saxon']]))).toEqual([])
})
