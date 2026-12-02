import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

const json = (d: unknown, status = 200) => new Response(JSON.stringify(d), { status, headers: { 'content-type': 'application/json' } })
const day = 864e5
const session = (id: number, label: string, ago: number) => ({
  id, label, source: { kind: 'station', station: '/library/sections/3/stations/1', shuffle: false }, queue_id: 77, item_id: 5, position: 81,
  songs: [
    { rating_key: 300, title: 'Teardrop', artist: 'Massive Attack', thumb: null },
    { rating_key: 301, title: 'Glory Box', artist: 'Portishead', thumb: null },
  ],
  created_at: new Date(Date.now() - ago).toISOString(), expires_at: new Date(Date.now() - ago + 7 * day).toISOString(),
})
let calls: string[] = []

beforeEach(() => {
  vi.resetModules()
  localStorage.clear()
  calls = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const url = new URL(input.url).pathname
      calls.push(`${input.method} ${url}`)
      if (url === '/api/servers') return json([{ id: 1, machine_identifier: 'x', name: 'Home', is_owner: true, approved: true, connection_kind: 'local', music_section_keys: ['3'], last_connected_at: null }])
      if (url === '/api/auth/me')
        return json({ id: 1, username: 'me', preferences: { play_pins: [{ kind: 'album', key: '200', title: 'OK Computer', subtitle: 'Radiohead', thumb: null }] } })
      if (url.endsWith('/player/stations')) return json([{ title: 'Library Radio', station: '/library/sections/3/stations/1', thumb: null }])
      if (url.endsWith('/playlists')) return json([])
      if (url.endsWith('/player/sessions')) return json([session(2, 'Library Radio', 3600e3), session(1, 'Deep Cuts Radio', 2 * day)])
      if (input.method === 'DELETE') return new Response(null, { status: 204 })
      return json({ detail: 'no' }, 404)
    }),
  )
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

async function show() {
  const { PlaySidebar } = await import('./PlaySidebar')
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <PlaySidebar />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

it('shows the saved sessions, what’s pinned and the radios', async () => {
  await show()
  const sessions = await screen.findByRole('region', { name: 'Sessions' })
  expect(within(sessions).getAllByRole('button', { name: /^Resume the session from/ })).toHaveLength(2)
  expect(within(screen.getByRole('region', { name: 'Pinned' })).getByText('OK Computer')).toBeTruthy()
  expect(await within(screen.getByRole('region', { name: 'Your radios' })).findByText('Library Radio')).toBeTruthy()
  expect(within(screen.getByRole('region', { name: 'Playlists' })).getByText('No playlists in Plex yet.')).toBeTruthy()
})

it('folds a section, and narrows (kept in the browser)', async () => {
  await show()
  const pinned = await screen.findByRole('region', { name: 'Pinned' })
  fireEvent.click(within(pinned).getByRole('button', { name: /Pinned/ }))
  expect(within(pinned).queryByText('OK Computer')).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Narrow the sidebar' }))
  expect(screen.getByRole('button', { name: 'Widen the sidebar' })).toBeTruthy()
  expect(JSON.parse(localStorage.getItem('plekstender-play-sidebar')!)).toEqual({ rail: true, shut: { pinned: true } })
})

it('forgets a session', async () => {
  await show()
  const sessions = await screen.findByRole('region', { name: 'Sessions' })
  fireEvent.click(within(sessions).getAllByRole('button', { name: /^Forget the session/ })[0])
  await waitFor(() => expect(calls).toContain('DELETE /api/servers/1/player/sessions/2'))
})

it("shows a radio's and a playlist's picture in its menu", async () => {
  const station = { id: 7, name: 'Sunday morning', picture: 'preset', picture_preset: 'dusk', source: { kind: 'library' }, dj: null, dials: {}, leave_out: {}, rules: { queue: 'shown', skip: true, back: true } }
  const playlist = { id: 4, name: 'Rainy Sunday', plex_playlist_key: 900, art: { applied: 'abc' }, last_result: { covers: [] } }
  const base = vi.mocked(fetch).getMockImplementation()!
  vi.mocked(fetch).mockImplementation(async (input) => {
    const url = new URL((input as Request).url).pathname
    if (url.endsWith('/radio/stations')) return json([station])
    if (url.endsWith('/playlists')) return json([playlist])
    return base(input)
  })
  const { QuickMenu } = await import('./QuickMenu')
  const { PlaySidebar } = await import('./PlaySidebar')
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <PlaySidebar />
        <QuickMenu />
      </MemoryRouter>
    </QueryClientProvider>,
  )
  fireEvent.contextMenu(await within(await screen.findByRole('region', { name: 'Your radios' })).findByText('Sunday morning'))
  let menu = await screen.findByRole('menu', { name: 'Sunday morning' })
  expect(menu.querySelector('img')?.getAttribute('src')).toMatch(/^\/api\/servers\/1\/radio\/stations\/7\/picture\?size=96/)
  expect(within(menu).getByText('Your station')).toBeTruthy()
  fireEvent.keyDown(document, { key: 'Escape' })
  fireEvent.contextMenu(await within(screen.getByRole('region', { name: 'Playlists' })).findByText('Rainy Sunday'))
  menu = await screen.findByRole('menu', { name: 'Rainy Sunday' })
  expect(menu.querySelector('img')?.getAttribute('src')).toBe('/api/servers/1/playlists/4/image?v=abc')
  expect(within(menu).getByText('Playlist')).toBeTruthy()
})
