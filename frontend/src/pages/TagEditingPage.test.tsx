import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { EditTagsDialog } from '../components/EditTagsDialog'
import { TagEditingPage } from './TagEditingPage'

const album = (key: number, title: string, extra = {}) => ({
  item_key: key,
  title,
  year: 1997,
  thumb: null,
  artist_item_key: 100,
  artist_title: 'Radiohead',
  files: 12,
  differs: 0,
  differing_fields: [],
  no_mbid: 12,
  missing: 0,
  errors: 0,
  ...extra,
})
const release = (id: string, title: string, score: number, tracks: number) => ({
  id,
  score,
  title,
  artist: 'Radiohead',
  date: '1997-05-21',
  country: 'GB',
  formats: 'CD',
  track_count: tracks,
  label: 'Parlophone',
  catalog_number: null,
  type: 'Album',
  status: 'Official',
  disambiguation: null,
  barcode: null,
})
const best: Record<number, unknown> = {
  200: {
    release: release('11111111-1111-1111-1111-111111111111', 'OK Computer', 100, 12),
    source: 'search',
    files: 12,
    matched: 12,
    changes: 40,
    clear: true,
    note: null,
  },
  201: {
    release: release('22222222-2222-2222-2222-222222222222', 'Kid A', 85, 11),
    source: 'search',
    files: 12,
    matched: 11,
    changes: 30,
    clear: false,
    note: '1 of 12 files didn’t match a track.',
  },
}
const editorFile = (id: number, title: string, path: string) => ({
  file_id: id,
  folder_id: 1,
  path: `Radiohead/OK Computer/${path}`,
  format: path.endsWith('.mp3') ? 'mp3' : 'flac',
  duration_ms: 284_000,
  item_key: 300 + id,
  error: null,
  read_only: false,
  family: path.endsWith('.mp3') ? 'id3' : 'vorbis',
  known: { title: [title], artist: ['Radiohead'], album: ['OK Computer'], genre: ['Rock'], mood: id === 1 ? ['Calm'] : ['Tense'] },
  other: id === 1 ? { REPLAYGAIN_TRACK_GAIN: ['-6.1 dB'] } : { 'TXXX:REPLAYGAIN_TRACK_GAIN': ['-5.0 dB'] },
  complete: true,
})
let fetchMock: ReturnType<typeof vi.fn>
let kidASkipped = false

beforeEach(() => {
  kidASkipped = false
  localStorage.removeItem('tag-editing-hide-skipped')
  fetchMock = vi.fn(async (input: Request) => {
    const url = new URL(input.url)
    const json = (body: unknown, status = 200) =>
      new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })
    switch (url.pathname) {
      case '/api/auth/me':
        return json({ id: 1, username: 'me', email: null, thumb_url: null, is_admin: true })
      case '/api/libraries':
        return json([
          {
            id: 1,
            machine_identifier: 'm',
            name: 'Home',
            is_owner: true,
            approved: true,
            connection_kind: 'local',
            kind: 'own',
            music_section_keys: ['3'],
          },
        ])
      case '/api/libraries/1/sync':
        return json({
          active: null,
          last: null,
          last_sync_at: null,
          counts: { artists: 1, albums: 2, tracks: 24, rated_tracks: 0, plays: 0 },
        })
      case '/api/libraries/1/files/summary':
        return json({ mapped: true, tag_editing: true, files: 24, matched: 24, errors: 0, active: null, last: null })
      case '/api/libraries/1/files/albums': {
        // More than the page shows: The Bends is beyond it (asked for by "Next 50 albums").
        const hiding = url.searchParams.get('skipped_within') !== '0'
        const items = [album(200, 'OK Computer', { differs: 2, differing_fields: ['title', 'year'], missing: 1 })]
        if (!(hiding && kidASkipped))
          items.push(
            album(201, 'Kid A', { skipped_at: kidASkipped && !hiding ? new Date(Date.now() - 3 * 86_400_000).toISOString() : null }),
          )
        if (url.searchParams.get('limit') === '200') items.push(album(202, 'The Bends'))
        return json({
          items,
          total: items.length,
          offset: 0,
          limit: 50,
          albums: 5,
          counts: { any: 2, differs: 1, no_mbid: 2, missing: 0, errors: 0 },
          not_in_plex: 3,
          skipped_hidden: hiding && kidASkipped ? 1 : 0,
        })
      }
      case '/api/libraries/1/files/albums/skipped':
        kidASkipped = true
        return new Response(null, { status: 204 })
      case '/api/libraries/1/files/albums/skipped/201':
        kidASkipped = false
        return new Response(null, { status: 204 })
      case '/api/libraries/1/files/albums/202/musicbrainz/best':
        return json(best[201])
      case '/api/libraries/1/files/albums/200/musicbrainz/best':
        return json(best[200])
      case '/api/libraries/1/files/albums/201/musicbrainz/best':
        return json(best[201])
      case '/api/libraries/1/files/albums/200/musicbrainz':
        return json(
          {
            id: 9,
            kind: 'edit',
            description: 'x',
            status: 'queued',
            error: null,
            user: 'me',
            created_at: new Date().toISOString(),
            applied_at: null,
            total: 40,
            counts: {},
            undoable: 0,
            changes: [],
          },
          201,
        )
      case '/api/libraries/1/files/changes':
        return json([
          {
            id: 7,
            kind: 'edit',
            description: 'Written automatically: genres (2 files)',
            status: 'applied',
            error: null,
            user: 'me',
            created_at: new Date().toISOString(),
            applied_at: new Date().toISOString(),
            total: 2,
            counts: { applied: 2 },
            undoable: 2,
            changes: [],
          },
        ])
      case '/api/libraries/1/files/cover-tags/preview':
        return json({ changes: 0, files: [] })
      case '/api/libraries/1/files/editor/folders':
        return url.searchParams.get('folder_id')
          ? json({ folders: [{ folder_id: 1, path: 'Radiohead', name: 'Radiohead', files: 2, read_only: false }], files: 0 })
          : json({ folders: [{ folder_id: 1, path: '', name: '/music', files: 2, read_only: false }], files: 0 })
      case '/api/libraries/1/files/editor/selection':
        return json({
          files: [editorFile(1, 'Airbag', '01 Airbag.flac'), editorFile(2, 'Paranoid Android', '02 Paranoid Android.mp3')],
          more: false,
          unread: 0,
        })
      case '/api/libraries/1/files/editor/fill':
        return json({
          files: [1, 2].map((id) => ({ file_id: id, values: { label: 'Parlophone', genre: ['Alternative', 'Rock'] } })),
          fields: ['title', 'genre', 'label'],
          identity: ['title'],
        })
      case '/api/libraries/1/files/edits':
        return json(
          {
            id: 10,
            kind: 'edit',
            description: 'x',
            status: 'queued',
            error: null,
            user: 'me',
            created_at: new Date().toISOString(),
            applied_at: null,
            total: 3,
            counts: {},
            undoable: 0,
            changes: [],
          },
          201,
        )
      default:
        return json({ detail: 'Not found' }, 404)
    }
  })
  vi.stubGlobal('fetch', fetchMock)
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('Tag editing', () => {
  it('lists albums that need a look and accepts clear MusicBrainz matches', async () => {
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter initialEntries={['/library/edit/tags']}>
          <Routes>
            <Route path="/library/edit/tags" element={<TagEditingPage />} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    )
    expect(await screen.findByRole('link', { name: 'OK Computer' })).toHaveAttribute('href', '/library/albums/200')
    expect(screen.getByText('2 files differ from the library: title, year')).toBeInTheDocument()
    expect(screen.getByText('1 file missing tags')).toBeInTheDocument()
    expect(screen.getAllByText('No MusicBrainz ID')).toHaveLength(2)
    expect(screen.getByText(/3 files aren’t in the library/)).toBeInTheDocument()

    fireEvent.click(screen.getByLabelText('Choose all on this page'))
    expect(screen.getByText('2 albums selected')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Look up on MusicBrainz' }))
    const dialog = await screen.findByRole('dialog', { name: 'MusicBrainz releases' })
    expect(await within(dialog).findByText('Clear match')).toBeInTheDocument()
    expect(await within(dialog).findByText('1 of 12 files didn’t match a track.')).toBeInTheDocument()

    // Only the clear match is accepted together; Kid A waits for a look.
    fireEvent.click(within(dialog).getByRole('button', { name: 'Accept 1 clear match' }))
    expect(await within(dialog).findByText('Queued for writing')).toBeInTheDocument()
    const applied = fetchMock.mock.calls.map(([r]) => new URL((r as Request).url).pathname).filter((p) => p.endsWith('/musicbrainz'))
    expect(applied).toEqual(['/api/libraries/1/files/albums/200/musicbrainz'])
    const post = fetchMock.mock.calls.find(([r]) => new URL((r as Request).url).pathname.endsWith('/200/musicbrainz'))!
    expect(await (post[0] as Request).clone().json()).toEqual({ release_id: '11111111-1111-1111-1111-111111111111' })

    // The next albums are offered: those not in this dialog (or fixed), so The Bends.
    expect(within(dialog).getByText('1 album queued for writing.')).toBeInTheDocument()
    fireEvent.click(within(dialog).getByRole('button', { name: 'Next 50 albums' }))
    expect(await screen.findByRole('link', { name: /The Bends/ })).toBeInTheDocument()
    const next = screen.getByRole('dialog', { name: 'MusicBrainz releases' })
    expect(within(next).queryByRole('link', { name: /^Kid A · / })).not.toBeInTheDocument() // the album (not a release)

    // Closed: the album just fixed is hidden while its files are written.
    fireEvent.click(within(next).getByRole('button', { name: /Close/ }))
    expect(await screen.findByText(/1 just fixed, hidden/)).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'OK Computer' })).not.toBeInTheDocument()
  })

  it('skips the rest of a batch, hides skipped albums for a while, and takes a skip back', async () => {
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter initialEntries={['/library/edit/tags']}>
          <Routes>
            <Route path="/library/edit/tags" element={<TagEditingPage />} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    )
    // Hiding skipped albums is on unless turned off.
    expect(await screen.findByRole('checkbox', { name: /Hide albums skipped in the last 90 days/ })).toBeChecked()
    const asked = () =>
      fetchMock.mock.calls.map(([r]) => new URL((r as Request).url)).filter((u) => u.pathname === '/api/libraries/1/files/albums')
    expect(asked()[0].searchParams.get('skipped_within')).toBe('90')

    fireEvent.click(screen.getByLabelText('Choose all on this page'))
    fireEvent.click(screen.getByRole('button', { name: 'Look up on MusicBrainz' }))
    const dialog = await screen.findByRole('dialog', { name: 'MusicBrainz releases' })
    fireEvent.click(await within(dialog).findByRole('button', { name: 'Accept 1 clear match' }))
    // Accepted OK Computer; Kid A is the rest.
    fireEvent.click(await within(dialog).findByRole('button', { name: 'Skip the rest (1)' }))
    expect(await within(dialog).findByText('1 album queued for writing. 1 skipped.')).toBeInTheDocument()
    const skip = fetchMock.mock.calls.find(([r]) => new URL((r as Request).url).pathname === '/api/libraries/1/files/albums/skipped')!
    expect(await (skip[0] as Request).clone().json()).toEqual({ album_keys: [201] })
    fireEvent.click(within(dialog).getByRole('button', { name: /Close/ }))
    expect(await screen.findByText(/\(1 hidden\)/)).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Kid A' })).not.toBeInTheDocument()

    // Shown again: when it was skipped, and a way to take that back.
    fireEvent.click(screen.getByRole('checkbox', { name: /Hide albums skipped/ }))
    expect(await screen.findByText(/Skipped 3 days ago/)).toBeInTheDocument()
    expect(localStorage.getItem('tag-editing-hide-skipped')).toBe('off')
    fireEvent.click(screen.getByRole('button', { name: 'Stop skipping Kid A' }))
    await vi.waitFor(() => expect(screen.queryByText(/Skipped 3 days ago/)).not.toBeInTheDocument())
  })

  it('edits every tag of a folder’s files, Picard-like', async () => {
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter initialEntries={['/library/edit/tags']}>
          <Routes>
            <Route path="/library/edit/tags" element={<TagEditingPage />} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    )
    expect(await screen.findByText(/Choose albums or folders/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Folders' }))
    fireEvent.click(await screen.findByRole('button', { name: /^Radiohead/ }))
    const tags = await screen.findByRole('region', { name: 'Tags' })
    // Shared values shown; different ones said to differ. Other tags across formats are one row.
    expect(await within(tags).findByLabelText('Album')).toHaveValue('OK Computer')
    expect(within(tags).getByLabelText('Mood')).toHaveValue('')
    expect(within(tags).getByLabelText('Mood')).toHaveAttribute('placeholder', '(different values)')
    expect(within(tags).getByLabelText('REPLAYGAIN_TRACK_GAIN')).toHaveAttribute('placeholder', '(different values)')
    expect(within(tags).getByText('Editing all 2 files')).toBeInTheDocument()

    // One value for both; genres as a list; then one file on its own gets its own title.
    fireEvent.change(within(tags).getByLabelText('Mood'), { target: { value: 'Restless ' } })
    expect(within(tags).getByLabelText('Mood')).toHaveValue('Restless ') // (as typed)
    fireEvent.change(within(tags).getByLabelText('Genre'), { target: { value: 'Rock; Alternative' } })
    fireEvent.click(within(tags).getByRole('button', { name: /Paranoid Android/ }))
    expect(within(tags).getByText('Editing 1 of 2 files')).toBeInTheDocument()
    fireEvent.change(within(tags).getByLabelText('Title'), { target: { value: 'Paranoid Android (Live)' } })
    fireEvent.click(within(tags).getByRole('button', { name: 'Review 5 changes' }))
    const review = await screen.findByRole('dialog', { name: 'Write these changes to the files?' })
    fireEvent.click(within(review).getByRole('button', { name: 'Write 5 changes' }))
    await screen.findByText('Editing 1 of 2 files')
    const post = fetchMock.mock.calls.find(([r]) => new URL((r as Request).url).pathname.endsWith('/files/edits'))!
    const body = await (post[0] as Request).clone().json()
    expect(body.changes).toEqual(
      expect.arrayContaining([
        { file_id: 1, field: 'mood', value: 'Restless' },
        { file_id: 2, field: 'mood', value: 'Restless' },
        { file_id: 1, field: 'genre', value: ['Rock', 'Alternative'] },
        { file_id: 2, field: 'genre', value: ['Rock', 'Alternative'] },
        { file_id: 2, field: 'title', value: 'Paranoid Android (Live)' },
      ]),
    )
    expect(body.changes).toHaveLength(5)
    const chosen = fetchMock.mock.calls.find(([r]) => new URL((r as Request).url).pathname.endsWith('/editor/selection'))!
    expect(await (chosen[0] as Request).clone().json()).toEqual({ folders: [{ folder_id: 1, path: 'Radiohead', deep: true }] })
  })

  it('has the tools for the whole library in a menu, and the history beside the editor', async () => {
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter initialEntries={['/library/edit/tags']}>
          <Routes>
            <Route path="/library/edit/tags" element={<TagEditingPage />} />
            <Route path="/library/edit/tags/history" element={<TagEditingPage />} />
            <Route path="/library/edit/tags/unknown" element={<TagEditingPage />} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    )
    fireEvent.click(await screen.findByRole('button', { name: 'Tools' }))
    const menu = screen.getByRole('menu')
    await vi.waitFor(() =>
      expect(
        within(menu)
          .getAllByRole('menuitem')
          .map((m) => m.textContent),
      ).toEqual([
        'Lyrics for the whole library',
        'Duplicate files',
        'Sound quality (beta)',
        'Original artists of covers',
        'Pictures to disk', // (admins)
      ]),
    )
    fireEvent.click(within(menu).getByRole('menuitem', { name: 'Original artists of covers' }))
    expect(screen.queryByRole('menu')).not.toBeInTheDocument()
    const covers = screen.getByRole('dialog', { name: 'Original artists of covers' })
    fireEvent.click(within(covers).getByRole('button', { name: 'Check what would change' }))
    expect(await within(covers).findByText(/already name their original artists/)).toBeInTheDocument()
    fireEvent.click(within(covers).getByRole('button', { name: /close/i }))

    // The history: every edit written to the files, at its own address.
    fireEvent.click(screen.getByRole('button', { name: 'History' }))
    expect(await screen.findByText('Written automatically: genres (2 files)')).toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Tags' })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Tools' })).toBeInTheDocument()
    const asked = fetchMock.mock.calls.map(([r]) => new URL((r as Request).url)).find((u) => u.pathname.endsWith('/files/changes'))!
    expect(asked.search).toBe('') // (the whole library’s)

    // The unknown files, beside them.
    fireEvent.click(screen.getByRole('button', { name: 'Unknown files' }))
    await vi.waitFor(() => expect(screen.getByRole('button', { name: 'Unknown files' })).toHaveAttribute('aria-pressed', 'true'))
    expect(screen.queryByText('Written automatically: genres (2 files)')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Tools' })).toBeInTheDocument()
  })

  it('edits an artist’s tags from Explore, in a dialog', async () => {
    const onClose = vi.fn()
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <EditTagsDialog libraryId={1} title="Radiohead" selection={{ artist_keys: [100] }} onClose={onClose} />
      </QueryClientProvider>,
    )
    const dialog = screen.getByRole('dialog', { name: 'Edit tags: Radiohead' })
    expect(await within(dialog).findByLabelText('Album')).toHaveValue('OK Computer')
    expect(within(dialog).getByText('Editing all 2 files')).toBeInTheDocument()
    const chosen = fetchMock.mock.calls.find(([r]) => new URL((r as Request).url).pathname.endsWith('/editor/selection'))!
    expect(await (chosen[0] as Request).clone().json()).toEqual({ artist_keys: [100] })

    // What the library knows: an empty label filled in, the genres only when asked to.
    fireEvent.click(within(dialog).getByRole('button', { name: 'Fill in from the library' }))
    const fill = await screen.findByRole('dialog', { name: 'Fill in from the library' })
    expect(await within(fill).findByText('empty in 2 files')).toBeInTheDocument()
    expect(within(fill).getByText('different in 2 files')).toBeInTheDocument()
    expect(within(fill).getByRole('button', { name: 'Fill in 2 tags' })).toBeEnabled()
    fireEvent.click(within(fill).getByRole('button', { name: 'Overwrite' }))
    fireEvent.click(within(fill).getByRole('button', { name: 'Fill in 4 tags' }))
    expect(screen.queryByRole('dialog', { name: 'Fill in from the library' })).not.toBeInTheDocument()
    expect(within(dialog).getByLabelText('Label')).toHaveValue('Parlophone')
    expect(within(dialog).getByLabelText('Genre')).toHaveValue('Alternative; Rock')
    expect(within(dialog).getByRole('button', { name: 'Review 4 changes' })).toBeEnabled()

    fireEvent.click(within(dialog).getByRole('button', { name: /close/i }))
    expect(onClose).toHaveBeenCalled()
  })
})
