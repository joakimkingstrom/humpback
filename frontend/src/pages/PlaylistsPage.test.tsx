import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { PlaylistEditorPage, PlaylistSongsPage, PlaylistsPage } from './PlaylistsPage'

const radiohead = { item_key: 100, title: 'Radiohead', thumb: null }
const portishead = { item_key: 101, title: 'Portishead', thumb: null }
const gloryBox = { item_key: 304, title: 'Glory Box', artist: 'Portishead', thumb: null }
const song = (key: number, title: string) => ({
  item_key: key,
  title,
  artist: 'Radiohead',
  artist_key: 100,
  album: 'OK Computer',
  thumb: null,
  duration_ms: 240_000,
  rating: null,
})

let fetchMock: ReturnType<typeof vi.fn<(input: Request) => Promise<Response>>>
let playlists: unknown[] = []
let taught: string[] = []
let ownDials: { slug: string; low: string; high: string }[] = []
let dialWords: Record<string, { low?: string; high?: string }> = {}
let analysed = false
let instruments: { name: string; tracks: number }[] = []

beforeEach(() => {
  taught = []
  ownDials = []
  dialWords = {}
  analysed = false
  instruments = []
  playlists = []
  fetchMock = vi.fn<(input: Request) => Promise<Response>>(async (input: Request) => {
    const url = new URL(input.url)
    const path = url.pathname
    const json = (body: unknown, status = 200) =>
      new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })
    if (path === '/api/libraries')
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
    if (path === '/api/libraries/1/sync')
      return json({
        active: null,
        last: null,
        last_sync_at: null,
        counts: { artists: 2, albums: 1, tracks: 4, rated_tracks: 0, plays: 0 },
      })
    if (path === '/api/libraries/1/library/tags') return json([])
    if (path === '/api/libraries/1/sonic/instruments') return json(instruments)
    if (path === '/api/libraries/1/playlists/folders')
      return json([
        { id: 1, name: 'Music' },
        { id: 2, name: 'Christmas' },
        { id: 3, name: 'Audiobooks' },
      ])
    if (path === '/api/libraries/1/sonic')
      return json({ available: analysed || taught.length > 0, dials: taught, own_dials: ownDials, dial_words: dialWords })
    if (path === '/api/libraries/1/playlists/search') return json({ artists: [radiohead], tracks: [gloryBox] })
    if (path === '/api/libraries/1/playlists/suggestions') return json({ similar: [portishead], sonic_artists: [], sonic_tracks: [] })
    if (path === '/api/libraries/1/playlists/preview') {
      const body = await input.clone().json()
      if (body.title_words?.length && body.artists.length === 0) {
        const songs = [song(9001, 'Love Track')]
        return json({ matched: 1, count: 1, duration_ms: 240_000, artists: 1, top_artists: ['Radiohead'], songs })
      }
      if (body.new_albums && body.artists.length === 0) {
        const songs = [{ ...song(302, 'Karma Police (Remastered)'), album: 'OK Computer OKNOTOK' }]
        return json({ matched: 1, count: 1, duration_ms: 240_000, artists: 1, top_artists: ['Radiohead'], songs })
      }
      if (body.forgotten && body.artists.length === 0) {
        const songs = [{ ...song(304, 'Glory Box'), artist: 'Portishead', artist_key: 101 }]
        return json({ matched: 1, count: 1, duration_ms: 240_000, artists: 1, top_artists: ['Portishead'], songs })
      }
      const songs = [song(301, 'Karma Police'), song(300, 'Paranoid Android')]
      if (body.artists.includes(101)) songs.push({ ...song(304, 'Glory Box'), artist: 'Portishead', artist_key: 101 })
      return json({
        matched: songs.length,
        count: songs.length,
        duration_ms: songs.length * 240_000,
        artists: 1,
        top_artists: ['Radiohead'],
        songs,
      })
    }
    if (path === '/api/libraries/1/playlists' && input.method === 'POST') {
      const body = await input.clone().json()
      return json({ id: 7, ...body, status: 'queued' }, 201)
    }
    if (path === '/api/libraries/1/playlists/1/songs')
      return json({
        built: true,
        songs: [
          { ...song(301, 'Karma Police'), album_key: 200 },
          { ...song(304, 'Glory Box'), artist: 'Portishead', artist_key: 101, album: 'Dummy', album_key: 202 },
        ],
      })
    if (path === '/api/libraries/1/playlists') return json(playlists)
    return json({ detail: 'Not found' }, 404)
  })
  vi.stubGlobal('fetch', fetchMock)
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

function renderAt(path: string) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/playlists" element={<PlaylistsPage />} />
          <Route path="/playlists/:id" element={<PlaylistEditorPage />} />
          <Route path="/library/playlists/:id/songs" element={<PlaylistSongsPage />} />
          <Route path="/library/playlists" element={<p>the playlists</p>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

async function posted(path: string) {
  const calls = fetchMock.mock.calls.filter(([r]) => new URL(r.url).pathname === path && r.method === 'POST')
  return Promise.all(calls.map(([r]) => r.clone().json()))
}

describe('Playlists', () => {
  it('explains what playlists are when there are none', async () => {
    renderAt('/playlists')
    expect(await screen.findByText('No playlists yet')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'New playlist' })).toHaveAttribute('href', '/library/playlists/new')
  })

  it('shows a gig playlist’s setlist tracks that aren’t in the library', async () => {
    playlists = [
      {
        id: 7,
        name: 'Radiohead pre-gig playlist',
        description: null,
        definition: { tracks: [303, 300, 301], order: 'listed' },
        display: {
          gig: { kind: 'before', date: '2026-12-07' },
          setlist: {
            songs: 5,
            missing: [
              { artist: 'Radiohead', title: 'Creep' },
              { artist: 'Radiohead', title: 'Exit Music' },
            ],
            missing_count: 2,
          },
        },
        schedule: 'manual',
        playlist_key: 9,
        status: 'ok',
        error: null,
        last_result: { count: 3, duration_ms: 720_000 },
        last_built_at: null,
        exportable: false,
      },
    ]
    renderAt('/playlists')
    // On the cover’s details.
    fireEvent.click(await screen.findByRole('button', { name: 'Details of Radiohead pre-gig playlist' }))
    const summary = await screen.findByText("2 of the setlists' 5 tracks aren’t in your library")
    fireEvent.click(summary)
    expect(screen.getByText('Creep')).toBeInTheDocument()
    expect(screen.getByText('Exit Music')).toBeInTheDocument()
  })

  it('links a post-gig playlist to its setlist on setlist.fm', async () => {
    playlists = [
      {
        id: 8,
        name: 'Portishead post-gig playlist',
        description: null,
        definition: { tracks: [304], order: 'listed' },
        display: {
          gig: { kind: 'after', date: '2026-11-20' },
          setlist: {
            songs: 2,
            missing: [],
            missing_count: 0,
            links: [{ artist: 'Portishead', url: 'https://www.setlist.fm/setlist/portishead/2026/x-1.html' }],
          },
        },
        schedule: 'manual',
        playlist_key: 9,
        status: 'ok',
        error: null,
        last_result: { count: 2, duration_ms: 400_000 },
        last_built_at: null,
        exportable: false,
      },
    ]
    renderAt('/playlists')
    fireEvent.click(await screen.findByRole('button', { name: 'Details of Portishead post-gig playlist' }))
    expect(await screen.findByRole('link', { name: 'The setlist on setlist.fm' })).toHaveAttribute(
      'href',
      'https://www.setlist.fm/setlist/portishead/2026/x-1.html',
    )
  })

  it('shows the playlists as covers or with details, and the rest in a popup', async () => {
    localStorage.removeItem('playlists-view')
    const base = {
      description: 'The best of them.',
      definition: { artists: [100] },
      display: {},
      schedule: 'weekly',
      playlist_key: 9,
      status: 'ok',
      error: null,
      last_built_at: '2026-11-28T10:00:00Z',
      exportable: true,
      created_at: '2026-11-28T10:00:00Z',
      last_result: { count: 42, duration_ms: 10_260_000, artists: 12, top_artists: ['Radiohead', 'Portishead'], covers: [] },
    }
    playlists = [
      { ...base, id: 1, name: 'With its own image', art: { kind: 'preset', gigs: false, seed: 0, name_on_upload: true, applied: 'abc' } },
      { ...base, id: 2, name: 'Plex’s own', art: { kind: 'none', gigs: false, seed: 0, name_on_upload: true } },
    ]
    renderAt('/playlists')
    const list = await screen.findByRole('list', { name: 'Playlists' })
    // Covers: the image is the card; its name isn’t laid over an image that shows it.
    expect(within(list).getByRole('heading', { name: 'With its own image' })).toHaveClass('sr-only')
    expect(within(list).getByRole('heading', { name: 'Plex’s own' })).not.toHaveClass('sr-only')
    expect(list.querySelector('img')).toHaveAttribute('src', '/api/libraries/1/playlists/1/image?v=abc')
    expect(within(list).getAllByText('42 tracks · 2 h 51 m')).toHaveLength(2)
    // The rest is in the details popup.
    fireEvent.click(within(list).getByRole('button', { name: 'Details of With its own image' }))
    const dialog = screen.getByRole('dialog')
    expect(within(dialog).getByText('The best of them.')).toBeInTheDocument()
    expect(within(dialog).getByText('Radiohead, Portishead and 10 more')).toBeInTheDocument()
    expect(within(dialog).getByRole('link', { name: 'Whole file paths' })).toHaveAttribute(
      'href',
      '/api/libraries/1/playlists/1/export.m3u8',
    )
    fireEvent.click(within(dialog).getByRole('button', { name: /Close/ }))
    // Details: the image beside them, remembered.
    fireEvent.click(screen.getByRole('button', { name: 'Details' }))
    expect(await screen.findAllByText('12 artists')).toHaveLength(2)
    expect(localStorage.getItem('playlists-view')).toBe('details')
    // Clicking a playlist’s image opens it, with every song.
    fireEvent.click(screen.getAllByRole('link', { name: 'Open With its own image' })[0])
    const songs = await screen.findByRole('list', { name: 'Tracks' })
    expect(screen.getByRole('heading', { name: 'With its own image' })).toBeInTheDocument()
    // (Each cover’s placeholder letter first: there’s no cover.)
    expect(
      within(songs)
        .getAllByRole('listitem')
        .map((li) => li.textContent),
    ).toEqual(['1OKarma PoliceRadiohead · OK Computer4:00', '2DGlory BoxPortishead · Dummy4:00'])
    expect(within(songs).getByRole('link', { name: 'Dummy' })).toHaveAttribute('href', '/library/albums/202')
    expect(within(songs).getByRole('link', { name: 'Portishead' })).toHaveAttribute('href', '/library/artists/101')
  })

  it('sends a playlist that isn’t one of yours back to the playlists', async () => {
    renderAt('/library/playlists/99/songs')
    expect(await screen.findByText('the playlists')).toBeInTheDocument()
  })

  it('builds a playlist from search and suggestions, previews it and saves it', async () => {
    renderAt('/playlists/new')
    fireEvent.change(await screen.findByRole('searchbox', { name: 'Search artists and tracks' }), {
      target: { value: 'rad' },
    })
    fireEvent.click(await screen.findByRole('button', { name: 'Add Radiohead' }))
    expect(await screen.findByRole('button', { name: 'Remove Radiohead' })).toBeInTheDocument()

    // Suggestions for the chosen artist, and a live preview.
    fireEvent.click(await screen.findByRole('button', { name: 'Add Portishead' }))
    expect(await screen.findByRole('button', { name: 'Remove Portishead' })).toBeInTheDocument()
    expect(await screen.findByText('3 tracks')).toBeInTheDocument()
    expect(screen.getAllByText('Glory Box')).toHaveLength(2) // a search result, and in the preview

    const save = screen.getByRole('button', { name: 'Create' })
    expect(save).toBeDisabled() // needs a name
    fireEvent.change(screen.getByPlaceholderText('Like Trip hop essentials'), { target: { value: 'Bristol & Oxford' } })
    fireEvent.click(save)
    await vi.waitFor(async () =>
      expect(await posted('/api/libraries/1/playlists')).toEqual([
        {
          name: 'Bristol & Oxford',
          description: null,
          schedule: 'manual',
          definition: {
            artists: [100, 101],
            tracks: [],
            forgotten: false,
            long_unheard: false,
            new_albums: null,
            title_words: [],
            all_covers: false,
            whole_library: false,
            sound: null,
            dials: { popularity: 0, crowd: 0, rating: 0, energy: 0, heavy: 0 },
            own_dials: {},
            rules: {
              min_rating: null,
              include_unrated: true,
              top_percent: null,
              op: 'AND',
              tags: [],
              covers: 'any',
              lyrics: 'any',
              not_folders: [],
              instrument: null,
            },
            limit: 100,
            order: 'random',
          },
          display: { genres: [], tags: [], not_artists: [] },
          // The server’s default preset, unless another is chosen.
          art: { kind: 'preset', gigs: false, seed: 0, name_on_upload: true },
        },
      ]),
    )
  })

  it('starts a forgotten favourites playlist from History → Rediscover', async () => {
    renderAt('/playlists/new?forgotten=1')
    expect(await screen.findByDisplayValue('Forgotten favourites')).toBeInTheDocument()
    const forgotten = screen.getByRole('button', { name: /Your forgotten favourites/ })
    expect(forgotten.getAttribute('aria-pressed')).toBe('true')
    expect(await screen.findByText('Glory Box')).toBeInTheDocument() // the preview
    // Without it, and nothing else chosen, there’s nothing to save.
    fireEvent.click(forgotten)
    expect(screen.getByRole('button', { name: 'Create' })).toBeDisabled()
    fireEvent.click(forgotten)
    fireEvent.click(screen.getByRole('button', { name: 'Create' }))
    await vi.waitFor(async () => expect(await posted('/api/libraries/1/playlists')).toHaveLength(1))
    const [saved] = await posted('/api/libraries/1/playlists')
    expect(saved).toMatchObject({
      name: 'Forgotten favourites',
      schedule: 'weekly',
      definition: { forgotten: true, artists: [], tracks: [] },
    })
  })

  it('makes Fresh picks: the best of new albums, refreshed weekly', async () => {
    renderAt('/playlists/new')
    const fresh = await screen.findByRole('button', { name: 'The best of new albums' })
    fireEvent.click(fresh)
    // Named for you (and kept if you’d named it), refreshed weekly.
    expect(await screen.findByDisplayValue('Fresh picks')).toBeInTheDocument()
    expect(await screen.findByText('Karma Police (Remastered)')).toBeInTheDocument() // the preview
    fireEvent.click(screen.getByRole('button', { name: /Tracks from each album/ }))
    fireEvent.click(await screen.findByRole('option', { name: '5 tracks' }))
    fireEvent.click(screen.getByRole('button', { name: 'Create' }))
    await vi.waitFor(async () => expect(await posted('/api/libraries/1/playlists')).toHaveLength(1))
    const [saved] = await posted('/api/libraries/1/playlists')
    expect(saved).toMatchObject({
      name: 'Fresh picks',
      schedule: 'weekly',
      definition: { new_albums: { days: 30, per_album: 5 }, artists: [], tracks: [] },
    })
  })

  it('starts “Tracks about” a word from the word cloud', async () => {
    renderAt('/playlists/new?word=Love')
    expect(await screen.findByDisplayValue('Tracks about Love')).toBeInTheDocument()
    expect(screen.getByText('Tracks with “Love” in the title')).toBeInTheDocument()
    expect(await screen.findByText('Love Track')).toBeInTheDocument() // the preview
    expect(screen.getByRole('button', { name: 'Remove “Love”' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Create' }))
    await vi.waitFor(async () => expect(await posted('/api/libraries/1/playlists')).toHaveLength(1))
    const [saved] = await posted('/api/libraries/1/playlists')
    expect(saved).toMatchObject({ name: 'Tracks about Love', schedule: 'weekly', definition: { title_words: ['Love'] } })
  })

  it('keeps only covers, or only tracks with lyrics of a kind', async () => {
    renderAt('/playlists/new')
    fireEvent.click(await screen.findByRole('button', { name: 'The best of new albums' }))
    fireEvent.click(screen.getByRole('button', { name: /^Covers/ }))
    fireEvent.click(await screen.findByRole('option', { name: 'Only covers' }))
    fireEvent.click(screen.getByRole('button', { name: /^Lyrics/ }))
    fireEvent.click(await screen.findByRole('option', { name: 'Only synced lyrics' }))
    // The preview asks with them.
    await vi.waitFor(async () =>
      expect((await posted('/api/libraries/1/playlists/preview')).at(-1)).toMatchObject({ rules: { covers: 'only', lyrics: 'synced' } }),
    )
    fireEvent.click(screen.getByRole('button', { name: 'Create' }))
    await vi.waitFor(async () => expect(await posted('/api/libraries/1/playlists')).toHaveLength(1))
    const [saved] = await posted('/api/libraries/1/playlists')
    expect(saved.definition.rules).toMatchObject({ covers: 'only', lyrics: 'synced' })
  })

  it('leaves out a music folder, picked from the library’s', async () => {
    renderAt('/playlists/new')
    fireEvent.click(await screen.findByRole('button', { name: 'The best of new albums' }))
    fireEvent.click(await screen.findByRole('button', { name: /^Leave out a folder/ }))
    fireEvent.click(await screen.findByRole('option', { name: 'Christmas' }))
    expect(screen.getByRole('button', { name: 'Stop leaving out Christmas' })).toBeInTheDocument()
    // Leaving out every folder would leave nothing: the last can’t be picked.
    fireEvent.click(screen.getByRole('button', { name: /^Leave out a folder/ }))
    fireEvent.click(await screen.findByRole('option', { name: 'Audiobooks' }))
    expect(screen.queryByRole('button', { name: /^Leave out a folder/ })).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Stop leaving out Audiobooks' }))
    await vi.waitFor(async () =>
      expect((await posted('/api/libraries/1/playlists/preview')).at(-1)).toMatchObject({ rules: { not_folders: [2] } }),
    )
    fireEvent.click(screen.getByRole('button', { name: 'Create' }))
    await vi.waitFor(async () => expect(await posted('/api/libraries/1/playlists')).toHaveLength(1))
    const [saved] = await posted('/api/libraries/1/playlists')
    expect(saved.definition.rules.not_folders).toEqual([2])
  })

  it('keeps only tracks with an instrument, once the analysis has listened for them', async () => {
    instruments = [
      { name: 'Hammond organ', tracks: 1234 },
      { name: 'Saxophone', tracks: 80 },
    ]
    renderAt('/playlists/new')
    fireEvent.click(await screen.findByRole('button', { name: 'The best of new albums' }))
    fireEvent.click(await screen.findByRole('button', { name: /^Instrument/ }))
    fireEvent.click(await screen.findByRole('option', { name: 'Hammond organ (1,234)' }))
    fireEvent.click(screen.getByRole('button', { name: 'All through' }))
    fireEvent.click(screen.getByRole('button', { name: 'Create' }))
    await vi.waitFor(async () => expect(await posted('/api/libraries/1/playlists')).toHaveLength(1))
    const [saved] = await posted('/api/libraries/1/playlists')
    expect(saved.definition.rules.instrument).toEqual({ name: 'Hammond organ', much: 4 })
  })

  it('has no instrument rule before then', async () => {
    renderAt('/playlists/new')
    fireEvent.click(await screen.findByRole('button', { name: 'The best of new albums' }))
    expect(await screen.findByRole('button', { name: /^Lyrics/ })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^Instrument/ })).not.toBeInTheDocument()
  })

  it('makes a playlist of every cover, with no artist chosen', async () => {
    renderAt('/playlists/new')
    fireEvent.click(await screen.findByRole('button', { name: /Every cover/ }))
    expect(screen.getByDisplayValue('Covers')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Create' }))
    await vi.waitFor(async () => expect(await posted('/api/libraries/1/playlists')).toHaveLength(1))
    const [saved] = await posted('/api/libraries/1/playlists')
    expect(saved).toMatchObject({ name: 'Covers', definition: { artists: [], all_covers: true } })
  })

  it('also takes what sounds like the chosen artists, once the library is analysed', async () => {
    analysed = true
    renderAt('/playlists/new')
    fireEvent.change(await screen.findByRole('searchbox', { name: 'Search artists and tracks' }), { target: { value: 'rad' } })
    fireEvent.click(await screen.findByRole('button', { name: 'Add Radiohead' }))
    const box = await screen.findByRole('region', { name: 'Sounds like them' })
    fireEvent.click(within(box).getByRole('switch', { name: 'Also what sounds like them' }))
    fireEvent.click(within(box).getByRole('button', { name: 'Further' }))
    // But not like Portishead (Radiohead itself isn’t offered).
    fireEvent.change(within(box).getByRole('searchbox'), { target: { value: 'rad' } })
    expect(await within(box).findByText('Nothing found')).toBeInTheDocument()
    await vi.waitFor(async () =>
      expect((await posted('/api/libraries/1/playlists/preview')).at(-1)).toMatchObject({
        artists: [100],
        sound: { astray: 3, not_artists: [] },
      }),
    )
    // Off again: just the artists.
    fireEvent.click(within(box).getByRole('switch', { name: 'Also what sounds like them' }))
    await vi.waitFor(async () => expect((await posted('/api/libraries/1/playlists/preview')).at(-1)).toMatchObject({ sound: null }))
  })

  it('has a Heaviness dial once the tracks have their places on it', async () => {
    taught = ['heavy', 'energy']
    renderAt('/playlists/new')
    fireEvent.click(await screen.findByRole('button', { name: /Your whole library/ }))
    const dials = screen.getByRole('region', { name: 'DJ dials' })
    fireEvent.change(await within(dials).findByRole('slider', { name: 'Heaviness' }), { target: { value: '2' } })
    expect(within(dials).getByText('Melt my face', { selector: '.text-accent' })).toBeInTheDocument()
    expect(within(dials).getByText(/Energy goes by what each track sounds like/)).toBeInTheDocument()
    await vi.waitFor(async () =>
      expect((await posted('/api/libraries/1/playlists/preview')).at(-1)).toMatchObject({
        dials: { energy: 0, popularity: 0, crowd: 0, rating: 0, heavy: 2 },
      }),
    )
  })

  it('has the words the owner gave a dial’s ends', async () => {
    taught = ['heavy']
    ownDials = [{ slug: 'd1', low: 'Dark', high: 'Bright' }]
    dialWords = { heavy: { high: 'Face melter' }, d1: { low: 'Goth club' } }
    renderAt('/playlists/new')
    fireEvent.click(await screen.findByRole('button', { name: /Your whole library/ }))
    const dials = screen.getByRole('region', { name: 'DJ dials' })
    fireEvent.change(await within(dials).findByRole('slider', { name: 'Heaviness' }), { target: { value: '2' } })
    expect(within(dials).getByText('Face melter', { selector: '.text-accent' })).toBeInTheDocument()
    // (The other end keeps the dial's own.)
    expect(within(dials).getByText('Elevator music')).toBeInTheDocument()
    fireEvent.change(within(dials).getByRole('slider', { name: 'Dark to bright' }), { target: { value: '-2' } })
    expect(within(dials).getByText('Goth club', { selector: '.text-accent' })).toBeInTheDocument()
  })

  it('has the server’s own dials once they’re in use, by their ends’ names', async () => {
    ownDials = [{ slug: 'd1', low: 'Dark', high: 'Bright' }]
    renderAt('/playlists/new')
    fireEvent.click(await screen.findByRole('button', { name: /Your whole library/ }))
    const dials = screen.getByRole('region', { name: 'DJ dials' })
    fireEvent.change(await within(dials).findByRole('slider', { name: 'Dark to bright' }), { target: { value: '-2' } })
    expect(within(dials).getByText('Very dark', { selector: '.text-accent' })).toBeInTheDocument()
    await vi.waitFor(async () =>
      expect((await posted('/api/libraries/1/playlists/preview')).at(-1)).toMatchObject({ own_dials: { d1: -2 } }),
    )
    // Back to the middle: nothing said about it.
    fireEvent.click(within(dials).getByRole('button', { name: 'Back to the middle' }))
    await vi.waitFor(async () => expect((await posted('/api/libraries/1/playlists/preview')).at(-1)).toMatchObject({ own_dials: {} }))
  })

  it('mixes the whole library, leaning the way the DJ dials say', async () => {
    renderAt('/playlists/new')
    fireEvent.click(await screen.findByRole('button', { name: /Your whole library/ }))
    expect(screen.getByDisplayValue('Library mix')).toBeInTheDocument()
    const dials = screen.getByRole('region', { name: 'DJ dials' })
    fireEvent.change(within(dials).getByRole('slider', { name: 'Energy' }), { target: { value: '2' } })
    fireEvent.change(within(dials).getByRole('slider', { name: 'Popularity' }), { target: { value: '-1' } })
    expect(within(dials).getByText('Techno Viking', { selector: '.text-accent' })).toBeInTheDocument()
    // Nothing’s been taught: no Heaviness dial, and Energy goes by Plex’s words.
    expect(within(dials).queryByRole('slider', { name: 'Heaviness' })).toBeNull()
    expect(within(dials).getByText(/Energy comes from the moods, styles, and genres/)).toBeInTheDocument()
    await vi.waitFor(async () =>
      expect((await posted('/api/libraries/1/playlists/preview')).at(-1)).toMatchObject({
        whole_library: true,
        dials: { energy: 2, popularity: -1, crowd: 0, rating: 0, heavy: 0 },
      }),
    )
    // Only a shuffled pick leans.
    const sort = screen.getByRole('group', { name: 'Sort' })
    fireEvent.click(within(sort).getByRole('button', { name: 'Popularity' }))
    expect(within(dials).getByRole('slider', { name: 'Energy' })).toBeDisabled()
    // Default (as the songs were added) first.
    expect(
      within(sort)
        .getAllByRole('button')
        .map((b) => b.textContent),
    ).toEqual(['Default', 'Shuffle', 'Popularity'])
    fireEvent.click(within(sort).getByRole('button', { name: 'Shuffle' }))
    fireEvent.click(within(dials).getByRole('button', { name: 'Back to the middle' }))
    expect(within(dials).getByRole('slider', { name: 'Energy' })).toHaveValue('0')
    fireEvent.click(screen.getByRole('button', { name: 'Create' }))
    await vi.waitFor(async () => expect(await posted('/api/libraries/1/playlists')).toHaveLength(1))
    const [saved] = await posted('/api/libraries/1/playlists')
    expect(saved).toMatchObject({ name: 'Library mix', definition: { whole_library: true, order: 'random', limit: 100 } })
  })
})
