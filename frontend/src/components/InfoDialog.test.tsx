import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { forgetSaved } from '../savedTags'
import { InfoDialog } from './InfoDialog'

const track = (key: number, title: string, number: number) => ({
  item_key: key,
  title,
  original_title: null,
  duration_ms: 200_000,
  number,
  disc: 1,
  listens: 3,
  user_rating: null,
})
const album = {
  item_key: 200,
  title: 'OK Computer',
  year: 1997,
  artist_title: 'Radiohead',
  artist_item_key: 100,
  thumb: null,
  tags: [{ id: 1, kind: 'genre', name: 'Alternative' }],
  your_listens: { listens: 6, last_at: null },
  released: null,
  release_type: 'album',
  user_rating: null,
  tracks: [track(300, 'Airbag', 1), track(301, 'Paranoid Android', 2)],
}
const liner = {
  release: {
    label: 'Parlophone',
    catalog_number: 'NODATA 02',
    barcode: '724385522925',
    date: '1997-05-21',
    original_date: null,
    country: 'GB',
    media: 'CD',
    release_id: 'r1',
  },
  tracks: [
    {
      item_key: 300,
      credits: [{ role: 'Written by', names: ['Thom Yorke'] }],
      writers: ['Thom Yorke'],
      isrc: 'GBAYE9700368',
      file: {
        format: 'flac',
        codec: 'flac',
        sample_rate: 44_100,
        bits: 16,
        bitrate: 900,
        channels: 2,
        size: 30_000_000,
        duration_ms: 284_000,
        path: 'Radiohead/OK Computer/01 Airbag.flac',
      },
    },
    { item_key: 301, credits: [], writers: ['Radiohead'], isrc: null, file: null },
  ],
  sound: null,
}
const credits = {
  release_id: 'r1',
  credits: [{ role: 'Produced by', names: ['Nigel Godrich'] }],
  recorded_at: [],
  tracks: [
    {
      item_key: 300,
      credits: [{ role: 'Produced by', names: ['Nigel Godrich'] }],
      played_by: [{ role: 'Lead vocals, guitar', names: ['Thom Yorke'] }],
      recorded_at: ['St Catherine’s Court, Bath'],
      isrcs: ['GBAYE9700368'],
    },
  ],
}
const editorFile = (id: number, key: number, title: string, number: number, extra: Record<string, string[]> = {}) => ({
  file_id: id,
  folder_id: 1,
  path: `Radiohead/OK Computer/${number} ${title}.flac`,
  format: 'flac',
  duration_ms: 200_000,
  item_key: key,
  error: null,
  read_only: false,
  complete: true,
  family: 'vorbis',
  known: {
    title: [title],
    artist: ['Radiohead'],
    album: ['OK Computer'],
    albumartist: ['Radiohead'],
    tracknumber: [numbered(number)],
    discnumber: ['1'],
    date: ['1997'],
    ...extra,
  },
})
const compare = {
  release: {
    id: 'r1',
    score: 100,
    title: 'OK Computer',
    artist: 'Radiohead',
    date: '1997-05-21',
    country: 'GB',
    formats: 'CD',
    track_count: 2,
    label: 'Parlophone',
    catalog_number: 'NODATA 02',
    type: 'Album',
    status: 'Official',
    disambiguation: null,
    barcode: '724385522925',
  },
  source: 'tags',
  note: null,
  files: [
    { file_id: 11, item_key: 300, track_id: 't1', values: { label: 'Parlophone' }, same: ['title', 'artist', 'album'] },
    { file_id: 12, item_key: 301, track_id: 't2', values: { label: 'Parlophone' }, same: ['title', 'artist', 'album'] },
  ],
}

let owner = true
/** How the files write a track's number. */
let numbered = (n: number) => String(n)
let editFails = false
let history: unknown[] = []
const closed = vi.fn()
let edits: unknown[] = []
const fetchMock = vi.fn(async (input: Request) => {
  const url = new URL(input.url)
  const json = (body: unknown, status = 200) =>
    new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })
  const p = url.pathname
  if (p === '/api/libraries')
    return json([{ id: 1, machine_identifier: 'm', name: 'Home', is_owner: owner, approved: true, connection_kind: 'local', kind: 'own' }])
  if (p === '/api/libraries/1/library/albums/200') return json(album)
  if (p === '/api/libraries/1/library/albums/200/liner-notes') return json(liner)
  if (p === '/api/libraries/1/library/albums/200/credits') return json(credits)
  if (p === '/api/libraries/1/files/summary')
    return json({ mapped: true, tag_editing: true, files: 2, matched: 2, errors: 0, active: null, last: null })
  if (p === '/api/libraries/1/files/editor/selection')
    return json({ files: [editorFile(11, 300, 'Airbag', 1), editorFile(12, 301, 'Paranoid Android', 2)], more: false, unread: 0 })
  if (p === '/api/libraries/1/files/albums/200/musicbrainz/compare') return json(compare)
  if (p === '/api/libraries/1/files/changes') return json(history)
  if (p === '/api/libraries/1/files/edits') {
    if (editFails) return json({ detail: 'Writing to the files is off.' }, 409)
    edits.push(await input.json())
    return json({ id: 9, status: 'queued', total: 2 }, 202)
  }
  return json({ detail: 'Not found' }, 404)
})

beforeEach(() => {
  owner = true
  numbered = String
  editFails = false
  history = []
  forgetSaved()
  closed.mockClear()
  localStorage.clear()
  edits = []
  fetchMock.mockClear()
  vi.stubGlobal('fetch', fetchMock)
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const open = (trackKey: number | null = 300, path = '/library/albums/200') =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[path]}>
        <InfoDialog of={{ libraryId: 1, albumKey: 200, trackKey }} onClose={closed} />
      </MemoryRouter>
    </QueryClientProvider>,
  )

describe('The info panel', () => {
  it('shows a track’s credits, from its file and from MusicBrainz', async () => {
    open()
    const dialog = await screen.findByRole('dialog', { name: 'Track info: Airbag' })
    const credits = await within(dialog).findByRole('region', { name: 'Credits' })
    expect(within(credits).getByText('Thom Yorke')).toBeInTheDocument()
    expect(await within(credits).findByText('Nigel Godrich')).toBeInTheDocument()
    expect(within(credits).getByText('St Catherine’s Court, Bath')).toBeInTheDocument()
    expect(within(credits).getByText('1 of 2, disc 1 of 1')).toBeInTheDocument()
    const played = within(dialog).getByRole('region', { name: 'Played by' })
    expect(within(played).getByText('Lead vocals, guitar')).toBeInTheDocument()
    const release = within(dialog).getByRole('region', { name: 'Release details' })
    expect(within(release).getByText('Parlophone · NODATA 02')).toBeInTheDocument()
    expect(within(release).getByText('GBAYE9700368')).toBeInTheDocument()
    const file = within(dialog).getByRole('region', { name: 'The file' })
    expect(within(file).getByText('FLAC, 16-bit, 44.1 kHz, stereo')).toBeInTheDocument()
  })

  it('says out of how many once, whether or not the file does', async () => {
    open()
    fireEvent.click(await screen.findByRole('tab', { name: 'Tags' }))
    expect((await screen.findAllByDisplayValue('1'))[0]).toHaveAccessibleDescription('of 2')
    cleanup()
    numbered = (n) => `${n}/2`
    open()
    fireEvent.click(await screen.findByRole('tab', { name: 'Tags' }))
    expect(await screen.findByDisplayValue('1/2')).not.toHaveAccessibleDescription()
    expect(screen.queryByText('/ 2')).toBeNull()
  })

  it('opens the album from a track, then another track, and goes back', async () => {
    open()
    await screen.findByRole('dialog', { name: 'Track info: Airbag' })
    fireEvent.click(screen.getAllByRole('button', { name: 'Open the album OK Computer' })[0])
    const dialog = screen.getByRole('dialog', { name: 'Album info: OK Computer' })
    const list = within(dialog).getByRole('region', { name: 'Track list' })
    expect(within(list).getAllByRole('button')).toHaveLength(2)
    fireEvent.click(within(list).getByRole('button', { name: /Paranoid Android/ }))
    expect(screen.getByRole('dialog', { name: 'Track info: Paranoid Android' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Back to OK Computer' }))
    expect(screen.getByRole('dialog', { name: 'Album info: OK Computer' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Back to Airbag' }))
    expect(screen.getByRole('dialog', { name: 'Track info: Airbag' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^Back to/ })).toBeNull()
  })

  it('shows listeners the Tags tab, turned off', async () => {
    owner = false
    open()
    await screen.findByRole('dialog', { name: 'Track info: Airbag' })
    await vi.waitFor(() => expect(screen.getByRole('tab', { name: 'Tags' })).toHaveAttribute('aria-disabled', 'true'))
    fireEvent.click(screen.getByRole('tab', { name: 'Tags' }))
    expect(screen.getByRole('tab', { name: 'Info' })).toHaveAttribute('aria-selected', 'true')
  })

  it('has the Tags tab in Play too', async () => {
    open(300, '/play')
    fireEvent.click(await screen.findByRole('tab', { name: 'Tags' }))
    expect(await screen.findByText('The tags in this track’s file.')).toBeInTheDocument()
  })

  it('checks the album with MusicBrainz and saves what it adds', async () => {
    open(null)
    await screen.findByRole('dialog', { name: 'Album info: OK Computer' })
    fireEvent.click(await screen.findByRole('tab', { name: 'Tags' }))
    fireEvent.click(await screen.findByRole('button', { name: /Check MusicBrainz/ }))
    expect((await screen.findAllByRole('img', { name: 'Same as MusicBrainz' })).length).toBeGreaterThan(0)
    // The files have no label: MusicBrainz's goes in, lit up, ready to save.
    const label = screen.getByRole('textbox', { name: 'Label' })
    expect(label).toHaveValue('Parlophone')
    expect(screen.getByText('1 change')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    await vi.waitFor(() => expect(edits).toHaveLength(1))
    expect(edits[0]).toEqual({
      description: 'OK Computer: tags from the info panel',
      changes: [
        { file_id: 11, field: 'label', value: 'Parlophone' },
        { file_id: 12, field: 'label', value: 'Parlophone' },
      ],
    })
    // Saved: the panel closes, without asking.
    await vi.waitFor(() => expect(closed).toHaveBeenCalledOnce())
    expect(screen.queryByRole('dialog', { name: 'Leave without saving?' })).toBeNull()
  })

  it('shows what was saved as saved, while the files are still being written', async () => {
    open(null)
    fireEvent.click(await screen.findByRole('tab', { name: 'Tags' }))
    fireEvent.change(await screen.findByRole('textbox', { name: 'Label' }), { target: { value: 'Parlophone' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    await vi.waitFor(() => expect(closed).toHaveBeenCalledOnce())
    cleanup()
    // Opened again: the worker hasn't written them yet, and the files still say what they did.
    history = [{ id: 9, status: 'queued', total: 2, counts: {}, changes: [], created_at: new Date().toISOString() }]
    open(null)
    fireEvent.click(await screen.findByRole('tab', { name: 'Tags' }))
    expect(await screen.findByRole('textbox', { name: 'Label' })).toHaveValue('Parlophone')
    expect(screen.getByRole('button', { name: 'Save' })).toBeDisabled()
    fireEvent.click(screen.getByRole('button', { name: 'Close' }))
    expect(screen.queryByRole('dialog', { name: 'Leave without saving?' })).toBeNull()
  })

  it('stays open when the save doesn’t go through', async () => {
    editFails = true
    open(null)
    fireEvent.click(await screen.findByRole('tab', { name: 'Tags' }))
    fireEvent.change(await screen.findByRole('textbox', { name: 'Title' }), { target: { value: 'OK Computer OKNOTOK' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    expect(await screen.findByText(/^Not saved/)).toBeInTheDocument()
    expect(closed).not.toHaveBeenCalled()
  })

  it('keeps what the files have when told to', async () => {
    open(null)
    fireEvent.click(await screen.findByRole('tab', { name: 'Tags' }))
    fireEvent.click(await screen.findByRole('button', { name: /Check MusicBrainz/ }))
    await screen.findAllByRole('img', { name: 'Same as MusicBrainz' })
    fireEvent.click(screen.getByRole('button', { name: 'Keep what the files have: Label' }))
    expect(screen.getByRole('textbox', { name: 'Label' })).toHaveValue('')
    expect(screen.getByRole('button', { name: 'Save' })).toBeDisabled()
  })

  it('asks before changes that aren’t saved are lost', async () => {
    open(null)
    fireEvent.click(await screen.findByRole('tab', { name: 'Tags' }))
    const title = await screen.findByRole('textbox', { name: 'Title' })
    fireEvent.change(title, { target: { value: 'OK Computer OKNOTOK' } })
    // The Info tab and back: the change is still there.
    fireEvent.click(screen.getByRole('tab', { name: 'Info' }))
    fireEvent.click(screen.getByRole('tab', { name: 'Tags' }))
    expect(screen.getByRole('textbox', { name: 'Title' })).toHaveValue('OK Computer OKNOTOK')
    // Closing asks first; Keep editing stays.
    fireEvent.click(screen.getByRole('button', { name: 'Close' }))
    const sure = screen.getByRole('dialog', { name: 'Leave without saving?' })
    expect(sure).toHaveTextContent('You have one unsaved change to the tags.')
    fireEvent.click(within(sure).getByRole('button', { name: 'Keep editing' }))
    expect(closed).not.toHaveBeenCalled()
    expect(screen.getByRole('textbox', { name: 'Title' })).toHaveValue('OK Computer OKNOTOK')
    // Opening a track asks too; leaving drops the change.
    fireEvent.click(screen.getByRole('tab', { name: 'Info' }))
    const list = screen.getByRole('region', { name: 'Track list' })
    fireEvent.click(within(list).getByRole('button', { name: /Airbag/ }))
    fireEvent.click(
      within(screen.getByRole('dialog', { name: 'Leave without saving?' })).getByRole('button', { name: 'Leave without saving' }),
    )
    expect(screen.getByRole('dialog', { name: 'Track info: Airbag' })).toBeInTheDocument()
    // Nothing changed now: back to the album, and closing, without asking.
    fireEvent.click(screen.getByRole('button', { name: 'Back to OK Computer' }))
    fireEvent.click(screen.getByRole('button', { name: 'Close' }))
    expect(screen.queryByRole('dialog', { name: 'Leave without saving?' })).toBeNull()
    expect(closed).toHaveBeenCalledOnce()
  })
})
