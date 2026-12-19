import { describe, expect, it } from 'vitest'
import type { EditorFile } from './api/editor'
import type { MbCompare } from './api/info'
import { acceptAll, cancelAll, DIFFERS, noChoices, tagCell, tagWrites, totals } from './infoTags'

const file = (id: number, known: Record<string, string[]>): EditorFile => ({
  file_id: id,
  folder_id: 1,
  path: `${id}.flac`,
  format: 'flac',
  duration_ms: 1000,
  item_key: 300 + id,
  error: null,
  read_only: false,
  family: 'vorbis',
  known,
  other: {},
  complete: true,
})

const ANDROID = file(1, { title: ['Paranoid Android'], albumartist: ['Radiohead'], date: ['1997'], tracknumber: ['2/12'] })
const KARMA = file(2, { title: ['Karma Police (Live)'], albumartist: ['Radiohead'], date: ['1997'], tracknumber: ['6/12'] })

const compare: MbCompare = {
  release: {
    id: 'r',
    score: 100,
    title: 'OK Computer',
    artist: 'Radiohead',
    date: '1997-05-21',
    country: 'GB',
    formats: 'CD',
    track_count: 12,
    label: 'Parlophone',
    catalog_number: null,
    type: 'Album',
    status: 'Official',
    disambiguation: null,
    barcode: null,
  },
  source: 'tags',
  note: null,
  files: [
    {
      file_id: 1,
      item_key: 301,
      track_id: 't2',
      values: { date: '1997-05-21', composer: 'Thom Yorke' },
      same: ['title', 'albumartist', 'tracknumber'],
    },
    {
      file_id: 2,
      item_key: 302,
      track_id: 't6',
      values: { title: 'Karma Police', date: '1997-05-21', composer: 'Thom Yorke; Jonny Greenwood' },
      same: ['albumartist', 'tracknumber'],
    },
  ],
}

it('ticks what MusicBrainz agrees with, and offers what differs below the field', () => {
  const none = noChoices()
  expect(tagCell('title', [ANDROID], compare, none)).toMatchObject({ agrees: true, offer: null, changed: false, value: 'Paranoid Android' })
  // The file has a date: MusicBrainz's is offered, not put in.
  expect(tagCell('date', [ANDROID], compare, none)).toMatchObject({ agrees: false, offer: '1997-05-21', taking: false, value: '1997' })
  // Not asked yet: nothing ticked or offered.
  expect(tagCell('title', [ANDROID], undefined, none)).toMatchObject({ checked: false, agrees: false, offer: null })
})

it('puts MusicBrainz’s value straight into an empty field, till you say no', () => {
  const empty = tagCell('composer', [ANDROID], compare, noChoices())
  expect(empty).toMatchObject({ taking: true, changed: true, value: 'Thom Yorke' })
  const refused = tagCell('composer', [ANDROID], compare, { ...noChoices(), refused: new Set(['composer']) })
  expect(refused).toMatchObject({ taking: false, changed: false, value: '', offer: 'Thom Yorke' })
})

it('shows what differs between an album’s files, and each file gets its own', () => {
  const both = [ANDROID, KARMA]
  const title = tagCell('title', both, compare, noChoices())
  expect(title.file).toBe(DIFFERS)
  expect(title.offer).toBe('Karma Police') // (only Karma Police's differs)
  const composer = tagCell('composer', both, compare, noChoices())
  expect(composer).toMatchObject({ offer: DIFFERS, taking: true, value: '' })
  const writes = tagWrites(both, compare, noChoices())
  expect(writes).toEqual([
    { file_id: 1, field: 'composer', value: 'Thom Yorke' },
    { file_id: 2, field: 'composer', value: 'Thom Yorke; Jonny Greenwood' },
  ])
})

it('writes what’s typed to every file, and only what changes one', () => {
  const choices = {
    ...noChoices(),
    typed: new Map([
      ['albumartist', 'Radiohead'],
      ['genre', 'Rock; Art Rock'],
    ]),
  }
  expect(tagCell('albumartist', [ANDROID, KARMA], compare, choices).changed).toBe(false)
  const writes = tagWrites([ANDROID, KARMA], compare, choices).filter((w) => w.field !== 'composer')
  expect(writes).toEqual([
    { file_id: 1, field: 'genre', value: ['Rock', 'Art Rock'] },
    { file_id: 2, field: 'genre', value: ['Rock', 'Art Rock'] },
  ])
  // An emptied field takes the tag out.
  const out = tagWrites([ANDROID], undefined, { ...noChoices(), typed: new Map([['date', '']]) })
  expect(out).toEqual([{ file_id: 1, field: 'date', value: null }])
})

it('accepts every offer at once, and cancels back to the files', () => {
  const all = acceptAll([KARMA], compare, noChoices())
  expect(tagWrites([KARMA], compare, all).map((w) => w.field)).toEqual(['title', 'date', 'composer'])
  const back = cancelAll([KARMA], compare, all)
  expect(tagWrites([KARMA], compare, back)).toEqual([])
  // The empty field's offer is below it again, to use.
  expect(tagCell('composer', [KARMA], compare, back)).toMatchObject({ taking: false, offer: 'Thom Yorke; Jonny Greenwood' })
})

describe('totals', () => {
  const t = (disc: number | null, number: number | null) => ({ disc, number })
  it('counts the tracks on the track’s disc, and the discs', () => {
    const album = [t(1, 1), t(1, 2), t(1, 3), t(2, 1), t(2, 2)]
    expect(totals(album, album[4])).toEqual({ tracknumber: 2, discnumber: 2 })
    expect(totals(album, album[0])).toEqual({ tracknumber: 3, discnumber: 2 })
  })
  it('goes by the highest number when tracks are missing, and has none for the whole album', () => {
    expect(totals([t(null, 1), t(null, 9)], t(null, 1))).toEqual({ tracknumber: 9, discnumber: 1 })
    expect(totals([t(1, 1), t(3, 1)], t(1, 1))).toEqual({ tracknumber: 1, discnumber: 3 })
    expect(totals([t(1, 1)], null)).toEqual({})
  })
})
