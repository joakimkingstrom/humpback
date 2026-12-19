import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { forgetSaved } from '../savedTags'
import { ArtistInfoDialog } from './ArtistInfoDialog'

const artist = {
  item_key: 100,
  title: 'Saxon',
  thumb: null,
  art: null,
  popularity: null,
  user_rating: null,
  plays: 0,
  album_count: 2,
  summary: null,
  about: { text: 'Saxon are an English heavy metal band.', source: 'Wikipedia', url: 'https://example.com', licence: null },
  about_looking: false,
  country: 'GB',
  years_active: {
    periods: [
      { start: 1975, end: 1995 },
      { start: 2001, end: null },
    ],
    source: 'Wikipedia',
    url: null,
  },
  years_looking: false,
  tags: [{ id: 1, kind: 'genre', name: 'Heavy Metal' }],
  fanart: null,
  similar: [
    { name: 'Iron Maiden', item_key: 101 },
    { name: 'Diamond Head', item_key: null },
  ],
  albums: [
    { item_key: 201, title: 'Denim and Leather', year: 1981, thumb: null },
    { item_key: 200, title: 'Wheels of Steel', year: 1980, thumb: null },
  ],
  top_tracks: [],
  your_listens: { listens: 4, last_at: null },
}
const file = (id: number, extra: Record<string, string[]> = {}) => ({
  file_id: id,
  folder_id: 1,
  path: `Saxon/${id}.flac`,
  format: 'flac',
  duration_ms: 200_000,
  item_key: id,
  error: null,
  read_only: false,
  complete: true,
  family: 'vorbis',
  known: { artist: ['Saxon'], albumartist: ['Saxon'], ...extra },
  other: {},
})

let owner = true
let edits: unknown[] = []
const closed = vi.fn()
const fetchMock = vi.fn(async (input: Request) => {
  const p = new URL(input.url).pathname
  const json = (body: unknown, status = 200) =>
    new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })
  if (p === '/api/libraries')
    return json([{ id: 1, machine_identifier: 'm', name: 'Home', is_owner: owner, approved: true, connection_kind: 'local', kind: 'own' }])
  if (p === '/api/libraries/1/library/artists/100') return json(artist)
  if (p === '/api/libraries/1/files/summary')
    return json({ mapped: true, tag_editing: true, files: 3, matched: 3, errors: 0, active: null, last: null })
  if (p === '/api/libraries/1/files/editor/selection')
    return json({ files: [file(11), file(12), file(13, { artist: ['Saxon feat. Biff'] })], more: false, unread: 0 })
  if (p === '/api/libraries/1/files/changes') return json([])
  if (p === '/api/libraries/1/files/edits') {
    edits.push(await input.json())
    return json({ id: 9, status: 'queued', total: 2 }, 202)
  }
  return json({ detail: 'Not found' }, 404)
})

beforeEach(() => {
  owner = true
  edits = []
  forgetSaved()
  closed.mockClear()
  localStorage.clear()
  vi.stubGlobal('fetch', fetchMock)
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const open = () =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <ArtistInfoDialog libraryId={1} artistKey={100} onClose={closed} />
      </MemoryRouter>
    </QueryClientProvider>,
  )

describe('An artist’s info panel', () => {
  it('says who they are and their albums', async () => {
    open()
    const dialog = await screen.findByRole('dialog', { name: 'Artist info: Saxon' })
    // (What's written about them is on their page, not here.)
    expect(within(dialog).queryByText('Saxon are an English heavy metal band.')).not.toBeInTheDocument()
    const details = within(dialog).getByRole('region', { name: 'Details' })
    expect(details).toHaveTextContent('United Kingdom')
    expect(details).toHaveTextContent('Active1975–95, 2001–')
    const albums = within(dialog).getByRole('region', { name: 'Albums' })
    expect(
      within(albums)
        .getAllByRole('button')
        .map((b) => b.textContent),
    ).toEqual(['Wheels of Steel', 'Denim and Leather'])
    expect(within(dialog).queryByRole('region', { name: 'Sounds like' })).not.toBeInTheDocument()
  })

  it('edits only the tags about the artist, and leaves a guest’s track as it is', async () => {
    open()
    fireEvent.click(await screen.findByRole('tab', { name: 'Tags' }))
    const name = await screen.findByRole('textbox', { name: 'Artist' })
    expect(name).toHaveValue('Saxon')
    expect(screen.getByText('One file says something else, and is left as it is.')).toBeInTheDocument()
    expect(screen.queryByRole('textbox', { name: 'Title' })).not.toBeInTheDocument()
    expect(screen.queryByRole('textbox', { name: 'Album' })).not.toBeInTheDocument()
    expect(screen.getByRole('textbox', { name: 'Artist sort name' })).toHaveValue('')
    fireEvent.change(name, { target: { value: 'SAXON' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    await vi.waitFor(() => expect(edits).toHaveLength(1))
    expect(edits[0]).toEqual({
      description: 'Saxon: artist tags from the info panel',
      changes: [
        { file_id: 11, field: 'artist', value: 'SAXON' },
        { file_id: 12, field: 'artist', value: 'SAXON' },
      ],
    })
    await vi.waitFor(() => expect(closed).toHaveBeenCalled())
  })

  it('keeps the Tags tab to the server’s owner', async () => {
    owner = false
    open()
    await screen.findByRole('dialog', { name: 'Artist info: Saxon' })
    await vi.waitFor(() => expect(screen.getByRole('tab', { name: 'Tags' })).toHaveAttribute('aria-disabled', 'true'))
  })
})
