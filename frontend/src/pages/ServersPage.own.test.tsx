import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { ServersPage } from './ServersPage'

const json = (d: unknown, status = 200) => new Response(JSON.stringify(d), { status, headers: { 'content-type': 'application/json' } })
const own = {
  id: 9,
  machine_identifier: 'own',
  name: 'Your music',
  is_owner: true,
  approved: true,
  connection_kind: 'own',
  kind: 'own',
  music_section_keys: ['1'],
  last_connected_at: null,
}
let admin: boolean
let withPlex: boolean
let library: Record<string, unknown>
let asked: { method: string; path: string; body: unknown }[]

let plexServers: { id: number; machine_identifier: string; name: string; approved: boolean; user_count: number }[] = []
beforeEach(() => {
  admin = true
  withPlex = true
  library = {
    folder: null,
    name: null,
    artists: 0,
    albums: 0,
    tracks: 0,
    cover_px: 1000,
    scan_status: null,
    scan_error: null,
    scanned_at: null,
  }
  asked = []
  plexServers = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const url = new URL(input.url)
      if (url.pathname === '/api/auth/me') return json({ id: 1, username: 'me', is_admin: admin, plex: withPlex, preferences: {} })
      if (url.pathname === '/api/auth/plex/pin') {
        asked.push({ method: input.method, path: url.pathname, body: await input.json() })
        return json({ auth_url: 'https://app.plex.tv/auth#x' })
      }
      if (url.pathname === '/api/auth/plex/check') return json({ status: 'pending' })
      if (url.pathname === '/api/servers') return json(library.folder || !admin ? [own] : [])
      if (url.pathname === '/api/servers/available') return json([])
      if (url.pathname === '/api/admin/servers') return json(plexServers)
      if (url.pathname === '/api/own-library/import/7') {
        asked.push({ method: input.method, path: url.pathname, body: null })
        return json({ tracks: 6, matched: 3, ratings: 2, played: 1, playlists: 4, stations: 2, pictures: 5 })
      }
      if (url.pathname.startsWith('/api/own-library')) {
        if (input.method !== 'GET') {
          const body = input.method === 'PUT' ? await input.json() : null
          asked.push({ method: input.method, path: url.pathname, body })
          library = { ...library, ...(body ?? {}), name: 'Your music', scan_status: 'queued' }
        }
        return json(library)
      }
      return json([])
    }),
  )
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

function show() {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <ServersPage />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

it('lets an admin point the own library at the music folder and read it', async () => {
  show()
  const folder = await screen.findByLabelText('The music folder, as the worker sees it')
  expect((folder as HTMLInputElement).value).toBe('/music')
  fireEvent.change(folder, { target: { value: '/media/music' } })
  fireEvent.click(screen.getByRole('button', { name: 'Read the folder' }))
  await waitFor(() => expect(asked).toEqual([{ method: 'PUT', path: '/api/own-library', body: { folder: '/media/music' } }]))
  expect(await screen.findByText(/^Reading the folder/)).toBeTruthy()
})

it('shows how much it holds, and reads the same folder again', async () => {
  library = { ...library, folder: '/music', name: 'Your music', artists: 12, albums: 34, tracks: 567, scan_status: 'succeeded' }
  show()
  expect(await screen.findByText('567')).toBeTruthy()
  // (It's not one of the Plex servers: nothing to reconnect or disconnect.)
  expect(screen.queryByRole('button', { name: 'Disconnect' })).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Read it again' }))
  await waitFor(() => expect(asked).toEqual([{ method: 'POST', path: '/api/own-library/scan', body: null }]))
})

it('tells everyone else it’s there, with nothing to set up', async () => {
  admin = false
  show()
  expect(await screen.findByText(/Everyone here sees it/)).toBeTruthy()
  expect(screen.queryByLabelText('The music folder, as the worker sees it')).toBeNull()
  expect(asked).toEqual([])
})

it('keeps the covers at the size an admin picks, made again as the folder is read', async () => {
  library = { ...library, folder: '/music', name: 'Your music', tracks: 5, scan_status: 'succeeded' }
  show()
  fireEvent.click(await screen.findByRole('button', { name: /Covers kept at/ }))
  fireEvent.click(await screen.findByRole('option', { name: 'As large as they are' }))
  await waitFor(() => expect(asked).toEqual([{ method: 'PUT', path: '/api/own-library', body: { folder: '/music', cover_px: 0 } }]))
  // (While it reads, the size is shown, dimmed, and not changed.)
  await waitFor(() => expect(screen.getByRole('button', { name: /Covers kept at.*As large as they are/ })).toBeDisabled())
})

it('brings ratings and play counts over from a Plex server', async () => {
  library = { ...library, folder: '/music', name: 'Your music', tracks: 5, scan_status: 'succeeded' }
  plexServers = [
    { id: 7, machine_identifier: 'home-machine', name: 'Home', approved: true, user_count: 1 },
    { id: 8, machine_identifier: 'own', name: 'Your music', approved: true, user_count: 1 },
  ]
  show()
  fireEvent.click(await screen.findByRole('button', { name: 'From Home' }))
  expect(screen.queryByRole('button', { name: 'From Your music' })).toBeNull()
  expect(await screen.findByText(/3 of its 6 tracks are here too. 2 ratings and 1 play count came over/)).toBeTruthy()
  expect(screen.getByText(/The pictures of 5 artists are being fetched from Plex now/)).toBeTruthy()
  expect(asked).toEqual([{ method: 'POST', path: '/api/own-library/import/7', body: null }])
})

it('offers an account without Plex to connect one, where its servers would be', async () => {
  withPlex = false
  vi.stubGlobal('open', () => ({ closed: false, location: { href: '' } }))
  show()
  fireEvent.click(await screen.findByRole('button', { name: 'Connect a Plex account' }))
  expect(await screen.findByText('Waiting for Plex…')).toBeTruthy()
  await waitFor(() => expect(asked).toEqual([{ method: 'POST', path: '/api/auth/plex/pin', body: { in_browser: false, link: true } }]))
  fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
  expect(await screen.findByRole('button', { name: 'Connect a Plex account' })).toBeTruthy()
})

it('keeps bringing over from Plex in sight while the folder is read, to do once it has been', async () => {
  library = { ...library, folder: '/music', name: 'Your music', tracks: 5, scan_status: 'running' }
  plexServers = [{ id: 7, machine_identifier: 'home-machine', name: 'Home', approved: true, user_count: 1 }]
  show()
  expect(await screen.findByRole('button', { name: 'From Home' })).toBeDisabled()
  expect(screen.getByText(/Once the folder has been read/)).toBeTruthy()
})
