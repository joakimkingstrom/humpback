import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { AlbumFiles } from './MusicFiles'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const plex = (title: string, track: number) => ({
  title,
  artist: 'Radiohead',
  album: 'OK Computer',
  albumartist: 'Radiohead',
  track,
  disc: 1,
  year: 1997,
  genre: ['Rock'],
})
const tags = (title: string, track: number, extra = {}) => ({
  title,
  artist: 'Radiohead',
  album: 'OK Computer',
  albumartist: 'Radiohead',
  tracknumber: String(track),
  track,
  date: '1997',
  genre: ['Rock'],
  ...extra,
})
const row = (key: number, fileId: number, title: string, track: number, extra = {}) => ({
  item_key: key,
  file_id: fileId,
  disc: 1,
  number: track,
  plex: plex(title, track),
  file: `Radiohead/OK Computer/${track}.flac`,
  format: 'flac',
  duration_ms: 200_000,
  has_cover: true,
  tags: tags(title, track, extra),
  error: null,
  differences: [],
})
const history = [
  {
    id: 7,
    kind: 'edit',
    description: 'Fixed the album artist',
    status: 'applied',
    error: null,
    user: 'joakim',
    created_at: new Date().toISOString(),
    applied_at: new Date().toISOString(),
    total: 2,
    counts: { applied: 1, conflict: 1 },
    undoable: 1,
    changes: [
      {
        id: 70,
        file_id: 11,
        path: 'Radiohead/OK Computer/1.flac',
        item_key: 300,
        field: 'albumartist',
        old_value: 'radiohead',
        new_value: 'Radiohead',
        status: 'applied',
        error: null,
        undoes_id: null,
        undone: false,
      },
      {
        id: 71,
        file_id: 12,
        path: 'Radiohead/OK Computer/2.flac',
        item_key: 301,
        field: 'albumartist',
        old_value: 'radiohead',
        new_value: 'Radiohead',
        status: 'conflict',
        error: 'changed elsewhere',
        undoes_id: null,
        undone: false,
      },
    ],
  },
]

describe('Editing tags', () => {
  // The album page's file cards start closed; these tests are about what's inside them.
  beforeEach(() => {
    for (const card of ['album-tags', 'album-artwork', 'album-tag-history']) localStorage.setItem(`card-open:${card}`, '1')
  })
  afterEach(() => localStorage.clear())

  it('opens the tag editor for the album; then undoes from the history', async () => {
    const fetch = vi.fn(async (input: Request) => {
      const url = new URL(input.url)
      const json = (body: unknown, status = 200) =>
        new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })
      if (url.pathname === '/api/libraries/1/files/albums/200')
        return json({ scanned: true, tracks: [row(300, 11, 'Airbag', 1), row(301, 12, 'Paranoid Android', 2, { artist: 'radiohead' })] })
      if (url.pathname === '/api/libraries/1/files/summary')
        return json({ mapped: true, tag_editing: true, files: 2, matched: 2, errors: 0, active: null, last: null })
      if (url.pathname === '/api/libraries/1/files/changes') return json(history)
      if (url.pathname === '/api/libraries/1/files/editor/selection')
        return json({
          files: [
            {
              file_id: 11,
              folder_id: 1,
              path: 'Radiohead/OK Computer/01 Airbag.flac',
              format: 'flac',
              duration_ms: 284_000,
              item_key: 300,
              error: null,
              read_only: false,
              family: 'vorbis',
              known: { title: ['Airbag'], album: ['OK Computer'] },
              other: {},
              complete: true,
            },
          ],
          more: false,
          unread: 0,
        })
      if (url.pathname === '/api/libraries/1/files/edits' || url.pathname === '/api/libraries/1/files/undo')
        return json({ ...history[0], id: 8, status: 'queued', changes: [] }, 201)
      return json({ detail: 'Not found' }, 404)
    })
    vi.stubGlobal('fetch', fetch)
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter>
          <AlbumFiles libraryId={1} albumKey={200} />
        </MemoryRouter>
      </QueryClientProvider>,
    )
    // Every tag of the album's files, in the editor's dialog.
    fireEvent.click(await screen.findByRole('button', { name: 'Edit tags' }))
    const editor = await screen.findByRole('dialog', { name: 'Edit tags: OK Computer' })
    expect(await within(editor).findByLabelText('Title')).toHaveValue('Airbag')
    const chosen = fetch.mock.calls.find(([r]) => new URL(r.url).pathname.endsWith('/editor/selection'))!
    expect(await chosen[0].clone().json()).toEqual({ album_keys: [200] })
    fireEvent.click(within(editor).getByRole('button', { name: /close/i }))
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()

    // The history: undo the written change (the skipped one can't be picked).
    const item = await screen.findByText('Fixed the album artist')
    fireEvent.click(item)
    // Changes grouped by file; only written ones can be picked.
    expect(screen.getAllByRole('checkbox', { name: /^Choose Album artist/ }).map((b) => b.getAttribute('aria-label'))).toEqual([
      'Choose Album artist of 1',
    ])
    expect(screen.getByRole('heading', { name: '2' })).toBeInTheDocument()
    expect(screen.getByText('left as it was')).toBeInTheDocument()
    expect(screen.getByText(/1 change was left as it was: the file held something other/)).toBeInTheDocument()
    expect(screen.getByText('1 written · 1 left as they were')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Undo this edit' }))
    await vi.waitFor(async () => {
      const post = fetch.mock.calls.find(([r]) => new URL(r.url).pathname.endsWith('/files/undo'))
      expect(await post![0].clone().json()).toEqual({ set_id: 7 })
    })
  })
})
