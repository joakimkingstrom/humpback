import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { closeImportWizard } from '../importWizard'
import { LibrariesPage } from './LibrariesPage'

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
let lastImport: Record<string, unknown> | null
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
  lastImport = null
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
      if (url.pathname === '/api/libraries') return json(library.folder || !admin ? [own] : [])
      if (url.pathname === '/api/libraries/available') return json([])
      if (url.pathname === '/api/admin/libraries') return json(plexServers)
      if (url.pathname === '/api/own-library/import') return json(lastImport)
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
        <LibrariesPage />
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
  fireEvent.click(await screen.findByRole('button', { name: /Album artwork max size/ }))
  fireEvent.click(await screen.findByRole('option', { name: 'Original size' }))
  await waitFor(() => expect(asked).toEqual([{ method: 'PUT', path: '/api/own-library/settings', body: { cover_px: 0 } }]))
  // While it reads, the size can still be changed: the scan applies it once the files are read.
  const size = await screen.findByRole('button', { name: /Album artwork max size.*Original size/ })
  await waitFor(() => expect(size).toBeEnabled())
  fireEvent.click(size)
  fireEvent.click(await screen.findByRole('option', { name: '1500 pixels' }))
  await waitFor(() => expect(asked.at(-1)).toEqual({ method: 'PUT', path: '/api/own-library/settings', body: { cover_px: 1500 } }))
})

it('offers the import from Plex as a window of its own, and says when it was last done', async () => {
  library = { ...library, folder: '/music', name: 'Your music', tracks: 5, scan_status: 'succeeded' }
  show()
  expect(await screen.findByText('Coming from Plex?')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Import from Plex' }))
  expect(localStorage.getItem('humpback-import')).toBe('open')
  closeImportWizard()
  cleanup()
  lastImport = { library_id: 7, server_name: 'Home', at: new Date().toISOString(), pictures_done: false }
  show()
  expect(await screen.findByText('Brought over from Home')).toBeTruthy()
  expect(screen.getByText(/the artists’ pictures are still being fetched/)).toBeTruthy()
  expect(screen.getByRole('button', { name: 'Do it again' })).toBeTruthy()
})

it('offers an account without Plex to connect one, where its servers would be', async () => {
  withPlex = false
  vi.stubGlobal('open', () => ({ closed: false, location: { href: '' } }))
  show()
  fireEvent.click(await screen.findByRole('button', { name: 'Connect a Plex account' }))
  expect(await screen.findByText('Waiting for Plex…')).toBeTruthy()
  await waitFor(() => expect(asked).toEqual([{ method: 'POST', path: '/api/auth/plex/pin', body: { in_browser: false } }]))
  fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
  expect(await screen.findByRole('button', { name: 'Connect a Plex account' })).toBeTruthy()
})
