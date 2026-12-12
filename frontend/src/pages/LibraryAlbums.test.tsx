import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { LibraryAlbumsPage, LibraryArtistsPage, LibraryPage } from './LibraryPage'

const album = (key: number, title: string, artist: string, year: number, release_type = 'Album') => ({
  rating_key: key,
  title,
  year,
  thumb: null,
  popularity: null,
  critic_rating: null,
  track_count: 10,
  user_rating: null,
  plays: 0,
  release_type,
  video: null,
  lyrics: null,
  artist_rating_key: key - 100,
  artist_title: artist,
})
const ALL = [
  album(202, 'Dummy', 'Portishead', 1994, 'EP'),
  album(200, 'OK Computer', 'Radiohead', 1997),
  album(201, 'OKNOTOK', 'Radiohead', 2017, 'Compilation'),
]
let asked: URL[] = []

beforeEach(() => {
  asked = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request | string) => {
      const url = new URL(typeof input === 'string' ? input : input.url, 'http://localhost')
      const json = (body: unknown) => new Response(JSON.stringify(body), { headers: { 'content-type': 'application/json' } })
      if (url.pathname === '/api/servers/1/library/albums') {
        asked.push(url)
        const type = url.searchParams.get('release_type')
        const items = ALL.filter((a) => !type || a.release_type === type)
        return json({ items, total: items.length, offset: 0, limit: 60, types: { Album: 1, EP: 1, Compilation: 1 } })
      }
      if (url.pathname === '/api/servers/1/library/artists') {
        asked.push(url)
        const by = (key: number, title: string, country: string | null) => ({
          rating_key: key,
          title,
          thumb: null,
          popularity: null,
          user_rating: null,
          plays: 0,
          album_count: 1,
          country_code: country,
        })
        const items =
          url.searchParams.get('sort') === 'country'
            ? [by(1, 'Thåström', 'SE'), by(2, 'Kent', 'SE'), by(3, 'Radiohead', 'GB'), by(4, 'Secret Band', null)]
            : []
        return json({ items, total: items.length, offset: 0, limit: 60 })
      }
      if (url.pathname === '/api/servers')
        return json([
          {
            id: 1,
            machine_identifier: 'm',
            name: 'Home',
            is_owner: false,
            approved: true,
            connection_kind: 'local',
            kind: 'own',
            music_section_keys: ['3'],
          },
        ])
      if (url.pathname === '/api/servers/1/sync')
        return json({
          active: null,
          last: null,
          last_sync_at: '2026-11-28T10:00:00Z',
          counts: { artists: 2, albums: 3, tracks: 30, rated_tracks: 0, plays: 0 },
        })
      return json([])
    }),
  )
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

function renderLibrary(at: string) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[at]}>
        <Routes>
          <Route path="/library" element={<LibraryPage />} />
          <Route path="/library/albums" element={<LibraryAlbumsPage />} />
          <Route path="/library/artists" element={<p>the artists</p>} />
          <Route path="/artists-here" element={<LibraryArtistsPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

it('lists every album with its artist, and filters them by release type', async () => {
  renderLibrary('/library/albums')
  const grid = await screen.findByRole('list', { name: 'Albums' })
  expect(
    within(grid)
      .getAllByRole('listitem')
      .map((li) => li.textContent?.split('Rate')[0]),
  ).toEqual([
    // (The cover's placeholder letter first: there's no cover.)
    'DDummyPortishead · 1994 · EP',
    'OOK ComputerRadiohead · 1997',
    'OOKNOTOKRadiohead · 2017 · Compilation',
  ])
  expect(within(grid).getAllByRole('link', { name: 'Radiohead' })[0]).toHaveAttribute('href', '/library/artists/100')
  // The release types there are, named for the filter.
  const types = screen.getByRole('group', { name: 'Release type' })
  expect(
    within(types)
      .getAllByRole('button')
      .map((b) => b.textContent),
  ).toEqual(['All 3', 'Albums 1', 'Compilations 1', 'EPs 1'])
  fireEvent.click(within(types).getByRole('button', { name: /Compilations/ }))
  await vi.waitFor(() => expect(asked.at(-1)?.searchParams.get('release_type')).toBe('Compilation'))
  expect(await screen.findByText('1 album')).toBeInTheDocument()
  // Sorted by artist to start with.
  expect(asked[0].searchParams.get('sort')).toBe('artist')
})

it('remembers the sort in this browser', async () => {
  localStorage.setItem('library-albums-sort', 'newest')
  renderLibrary('/library/albums')
  await vi.waitFor(() => expect(asked[0]?.searchParams.get('sort')).toBe('newest'))
  localStorage.clear()
})

it('sends the old addresses to Library → Artists or Albums', async () => {
  renderLibrary('/library?view=albums')
  expect(await screen.findByRole('list', { name: 'Albums' })).toBeInTheDocument()
  cleanup()
  renderLibrary('/library')
  expect(await screen.findByText('the artists')).toBeInTheDocument()
})

it('finds an artist’s albums by the artist’s name too', async () => {
  renderLibrary('/library/albums')
  fireEvent.change(await screen.findByRole('searchbox', { name: 'Search albums or artists' }), { target: { value: 'radiohead' } })
  await vi.waitFor(() => expect(asked.at(-1)?.searchParams.get('q')).toBe('radiohead'))
})

it('shows the albums on a stage or as a crate, remembered in this browser', async () => {
  renderLibrary('/library/albums')
  const views = await screen.findByRole('group', { name: 'Show the albums as' })
  fireEvent.click(within(views).getByRole('button', { name: 'Stage' }))
  expect(await screen.findByRole('region', { name: 'Albums, on a stage' })).toBeInTheDocument()
  // No cover sizes there.
  expect(screen.queryByRole('group', { name: 'Cover size' })).toBeNull()
  expect(localStorage.getItem('library-albums-view')).toBe('stage')
  cleanup()
  renderLibrary('/library/albums')
  expect(await screen.findByRole('region', { name: 'Albums, on a stage' })).toBeInTheDocument()
  localStorage.clear()
})

it('opens the Stage where it was left with one request for that page, not one for every page before it', async () => {
  localStorage.clear()
  localStorage.setItem('library-albums-view', 'stage')
  // A list no other test has been on (the Stage remembers each list's place for the session).
  localStorage.setItem('library-albums-sort', 'popularity')
  sessionStorage.setItem('album-flow:albums:1:|popularity|null|null', JSON.stringify({ key: 1130, index: 130 }))
  const real = globalThis.fetch
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request | string) => {
      const url = new URL(typeof input === 'string' ? input : input.url, 'http://localhost')
      if (url.pathname === '/api/servers/1/library/albums') {
        asked.push(url)
        const offset = Number(url.searchParams.get('offset') ?? 0)
        const items = Array.from({ length: Math.min(60, 200 - offset) }, (_, i) =>
          album(1000 + offset + i, `Album ${offset + i}`, 'Radiohead', 2000),
        )
        return new Response(JSON.stringify({ items, total: 200, offset, limit: 60, types: { Album: 200 } }), {
          headers: { 'content-type': 'application/json' },
        })
      }
      return real(input as Request)
    }),
  )
  renderLibrary('/library/albums')
  // The page it was on, and the first (its own list's); the rest aren't asked for.
  expect(await screen.findByRole('link', { name: 'Album 130' })).toHaveAttribute('href', '/library/albums/1130')
  expect(screen.getByText('131 of 200')).toBeInTheDocument()
  const offsets = asked.map((u) => u.searchParams.get('offset'))
  expect(offsets).toContain('120')
  expect(offsets).not.toContain('60')
  // The slider is as long as the library, not as what's fetched.
  expect(screen.getByRole('slider', { name: 'Move through the albums' })).toHaveAttribute('max', '199')
  localStorage.clear()
  sessionStorage.clear()
})

it('shows the letters to jump to on the Stage, from where each starts in the list', async () => {
  localStorage.clear()
  localStorage.setItem('library-albums-view', 'crate')
  localStorage.setItem('library-albums-sort', 'title')
  const real = globalThis.fetch
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request | string) => {
      const url = new URL(typeof input === 'string' ? input : input.url, 'http://localhost')
      if (url.pathname === '/api/servers/1/library/albums/index') {
        asked.push(url)
        return new Response(
          JSON.stringify([
            { label: 'D', position: 0, count: 1 },
            { label: 'O', position: 1, count: 2 },
          ]),
          { headers: { 'content-type': 'application/json' } },
        )
      }
      return real(input as Request)
    }),
  )
  renderLibrary('/library/albums')
  const jump = await screen.findByRole('navigation', { name: 'Jump to' })
  expect(within(jump).getByRole('button', { name: 'Jump to O' })).toBeEnabled()
  expect(within(jump).getByRole('button', { name: 'Jump to Z' })).toBeDisabled()
  expect(asked.find((u) => u.pathname.endsWith('/albums/index'))?.searchParams.get('sort')).toBe('title')
  localStorage.clear()
})

it('has the letters down the side of the grid in Play, and jumps to where one starts', async () => {
  localStorage.clear()
  localStorage.setItem('humpback-play-mode', '1')
  localStorage.setItem('play-albums-view', 'grid')
  localStorage.setItem('library-albums-sort', 'title')
  const real = globalThis.fetch
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request | string) => {
      const url = new URL(typeof input === 'string' ? input : input.url, 'http://localhost')
      if (url.pathname === '/api/servers/1/library/albums/index')
        return new Response(
          JSON.stringify([
            { label: 'D', position: 0, count: 1 },
            { label: 'O', position: 1, count: 2 },
          ]),
          { headers: { 'content-type': 'application/json' } },
        )
      return real(input as Request)
    }),
  )
  const scrolled = vi.fn()
  Element.prototype.scrollIntoView = scrolled
  renderLibrary('/library/albums')
  const grid = await screen.findByRole('list', { name: 'Albums' })
  const jump = await screen.findByRole('navigation', { name: 'Jump to' })
  expect(within(jump).getByRole('button', { name: 'Jump to Z' })).toBeDisabled()
  fireEvent.click(within(jump).getByRole('button', { name: 'Jump to O' }))
  // The second album's place in the grid is scrolled to.
  expect(scrolled.mock.contexts[0]).toBe(grid.children[1])
  localStorage.clear()
})

it('has no letters beside the grid in Explore', async () => {
  localStorage.clear()
  renderLibrary('/library/albums')
  await screen.findByRole('list', { name: 'Albums' })
  expect(screen.queryByRole('navigation', { name: 'Jump to' })).not.toBeInTheDocument()
  expect(asked.some((u) => u.pathname.endsWith('/index'))).toBe(false)
})

it('sorts artists by country, with each country as a heading', async () => {
  localStorage.setItem('library-artists-sort', 'country')
  renderLibrary('/artists-here')
  await screen.findByText('Thåström')
  expect(asked.at(-1)?.searchParams.get('sort')).toBe('country')
  const headings = screen.getAllByRole('listitem').filter((li) => li.className.includes('col-span-full'))
  // In the order the list comes in; a country's heading once.
  expect(headings.map((h) => h.getAttribute('aria-label'))).toEqual(['Sweden', 'United Kingdom', 'Country not known'])
  localStorage.clear()
})
