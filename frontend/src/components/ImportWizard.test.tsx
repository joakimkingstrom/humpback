import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { closeImportWizard, minimiseImportWizard, openImportWizard } from '../importWizard'
import { ImportBellItem } from './BellWindows'
import { ImportWizard } from './ImportWizard'

const json = (d: unknown, status = 200) => new Response(JSON.stringify(d), { status, headers: { 'content-type': 'application/json' } })
const server = (id: number, kind: string, name: string, keys: string[]) => ({
  id,
  machine_identifier: kind === 'own' ? 'own' : `machine-${id}`,
  name,
  is_owner: true,
  approved: true,
  connection_kind: kind === 'own' ? 'own' : 'local',
  kind,
  music_section_keys: keys,
  last_connected_at: null,
})
const came = { tracks: 6, matched: 3, ratings: 2, played: 1, playlists: 4, stations: 2, similar: 3, about: 7, pictures: 5 }
let servers: unknown[]
let syncedAt: string | null
let last: Record<string, unknown> | null
let admin: boolean
let asked: string[]
let sent: unknown[]
let folder: Record<string, unknown>

beforeEach(() => {
  servers = [server(7, 'plex', 'Home', ['1']), server(9, 'own', 'Your music', ['1'])]
  syncedAt = new Date().toISOString()
  last = null
  admin = true
  asked = []
  sent = []
  folder = { scan_status: 'succeeded', scanned_at: new Date().toISOString(), scan_progress: {} }
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const url = new URL(input.url)
      if (input.method !== 'GET') asked.push(`${input.method} ${url.pathname}`)
      if (url.pathname === '/api/auth/me') return json({ id: 1, username: 'me', is_admin: admin, plex: true, preferences: {} })
      if (url.pathname === '/api/libraries') return json(servers)
      if (url.pathname === '/api/libraries/7/sections') return json([{ key: '1', title: 'Music' }])
      if (url.pathname === '/api/libraries/7/sync')
        return json({
          active: null,
          last: null,
          last_sync_at: syncedAt,
          owner_full_sync_at: null,
          counts: { artists: 1, albums: 2, tracks: 6, rated_tracks: 0, plays: 0 },
          is_owner: true,
        })
      if (url.pathname === '/api/own-library/import/7') {
        const { parts } = (await input.json()) as { parts: string[] }
        sent.push(parts)
        last = {
          ...came,
          parts,
          library_id: 7,
          server_name: 'Home',
          at: new Date().toISOString(),
          pictures_fetched: 0,
          pictures_done: false,
        }
        return json({ ...came, parts })
      }
      if (url.pathname === '/api/own-library/scan') {
        folder = { scan_status: 'running', scan_progress: { step: 'Music files', done: 2, total: 6 } }
        return json({ folder: '/music', name: 'Your music', artists: 1, albums: 2, tracks: 6, cover_px: 1000, ...folder })
      }
      if (url.pathname === '/api/own-library/import/7/unpaired')
        return json({
          total: 3,
          items: [
            { artist: 'Portishead', album: 'Dummy', title: 'Roads', path: '/data/music/Portishead/Dummy/08 Roads.flac' },
            { artist: 'Portishead', album: 'Dummy', title: 'Numb', path: null },
            { artist: null, album: null, title: 'Untitled', path: null },
          ],
        })
      if (url.pathname === '/api/own-library/import') return json(last)
      if (url.pathname === '/api/own-library')
        return json({ folder: '/music', name: 'Your music', artists: 1, albums: 2, tracks: 6, cover_px: 1000, ...folder })
      return json([])
    }),
  )
})
afterEach(() => {
  cleanup()
  closeImportWizard()
  vi.unstubAllGlobals()
})

const show = () =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <ImportWizard />
        {/* (The bell’s item, where it’s put away.) */}
        <ul aria-label="Bell">
          <ImportBellItem onNavigate={() => {}} />
        </ul>
      </MemoryRouter>
    </QueryClientProvider>,
  )
const current = () => screen.getByRole('button', { current: 'step' }).textContent

it('is closed until asked for, and only an admin’s', async () => {
  show()
  await new Promise((r) => setTimeout(r, 30))
  expect(screen.queryByRole('dialog')).toBeNull()
  cleanup()
  admin = false
  openImportWizard()
  show()
  await new Promise((r) => setTimeout(r, 30))
  expect(screen.queryByRole('dialog')).toBeNull()
})

it('starts with connecting a Plex server when there’s none', async () => {
  servers = [server(9, 'own', 'Your music', ['1'])]
  openImportWizard()
  show()
  expect(await screen.findByRole('dialog', { name: 'Import from Plex' })).toBeTruthy()
  expect(await screen.findByText(/Connect the Plex server your music has been on/)).toBeTruthy()
  expect(current()).toBe('1. Your Plex server')
  expect(screen.getByRole('button', { name: 'Next' })).toBeDisabled()
})

it('waits at the server’s music until it has been synced', async () => {
  syncedAt = null
  openImportWizard()
  show()
  await waitFor(() => expect(current()).toBe('2. Its music'))
  expect(await screen.findByText('Not synced yet.')).toBeTruthy()
  expect(screen.getByRole('button', { name: 'Next' })).toBeDisabled()
})

it('imports, can be put away while the pictures come, and picks up where it was', async () => {
  openImportWizard()
  show()
  await waitFor(() => expect(current()).toBe('3. Import'))
  fireEvent.click(await screen.findByRole('button', { name: 'Import from Home' }))
  expect(
    await screen.findByText(
      /3 of Home’s 6 tracks are here too. 2 ratings, 1 play count, 4 playlists, similar artists for 3 artists, and styles, moods, a release type, a biography, or a review for 7 albums and artists came over/,
    ),
  ).toBeTruthy()
  expect(current()).toBe('4. Done')
  expect(screen.getByText(/The pictures of 5 artists are being imported from Plex now/)).toBeTruthy()
  expect(asked).toEqual(['POST /api/own-library/import/7'])
  expect(sent).toEqual([['ratings', 'plays', 'playlists', 'similar', 'about', 'pictures']])
  // The tracks nothing came over for, when asked for.
  fireEvent.click(screen.getByRole('button', { name: 'Show the tracks that aren’t here' }))
  expect(await screen.findByText(/3 tracks of Home’s have no matching track here/)).toBeTruthy()
  const left = within(screen.getByRole('list', { name: 'Tracks that aren’t here' }))
  expect(left.getByText('Portishead · Dummy · Roads')).toHaveAttribute('title', '/data/music/Portishead/Dummy/08 Roads.flac')
  expect(left.getByText('Untitled')).toBeTruthy()

  // Closed: put away in the bell, which says what’s going on, and opens it again where it was.
  const bell = () => within(screen.getByRole('list', { name: 'Bell' }))
  expect(bell().queryByText('Import from Plex')).toBeNull()
  fireEvent.click(within(screen.getByRole('dialog', { name: 'Import from Plex' })).getAllByRole('button', { name: 'Close' })[0])
  expect(screen.queryByRole('dialog')).toBeNull()
  expect(await bell().findByText('Importing artists’ pictures')).toBeTruthy()
  fireEvent.click(bell().getByRole('button', { name: 'Open' }))
  expect(await screen.findByRole('dialog', { name: 'Import from Plex' })).toBeTruthy()
  expect(current()).toBe('4. Done')

  // The page loaded again later, with the pictures in: still in the bell, now done.
  cleanup()
  last = { ...last, pictures_fetched: 5, pictures_done: true }
  act(() => minimiseImportWizard())
  show()
  expect(await bell().findByText('Done')).toBeTruthy()
  fireEvent.click(bell().getByRole('button', { name: 'Open' }))
  expect(await screen.findByText('The pictures of 5 artists were imported too.')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Done' }))
  expect(screen.queryByRole('dialog')).toBeNull()
  expect(localStorage.getItem('humpback-import')).toBeNull()

  // Stopped from the bell: asked first, then gone.
  act(() => minimiseImportWizard())
  fireEvent.click(await bell().findByRole('button', { name: 'Stop: Import from Plex' }))
  const sure = await screen.findByRole('dialog', { name: 'Stop the import from Plex?' })
  fireEvent.click(within(sure).getByRole('button', { name: 'Cancel' }))
  expect(localStorage.getItem('humpback-import')).toBe('minimised')
  fireEvent.click(bell().getByRole('button', { name: 'Stop: Import from Plex' }))
  fireEvent.click(await screen.findByRole('button', { name: 'Stop it' }))
  expect(localStorage.getItem('humpback-import')).toBeNull()
  expect(bell().queryByText('Import from Plex')).toBeNull()
})

it('imports only what’s chosen, and says only that', async () => {
  openImportWizard()
  show()
  const bring = await screen.findByRole('button', { name: 'Import from Home' })
  for (const name of [/^Ratings/, /^Play counts/, /^Similar artists/, /^What Plex knew about the music/, /^Artists’ pictures/])
    fireEvent.click(screen.getByRole('checkbox', { name }))
  // (Not offered: radio stations, and writing Plex’s tags into the files.)
  expect(screen.queryByRole('checkbox', { name: /Radio stations/ })).toBeNull()
  expect(screen.queryByText(/Plex’s tags/)).toBeNull()
  fireEvent.click(bring)
  expect(await screen.findByText(/3 of Home’s 6 tracks are here too. 4 playlists came over/)).toBeTruthy()
  expect(sent).toEqual([['playlists']])
  expect(screen.queryByText(/The pictures of|no pictures/)).toBeNull()
})

it('needs something chosen', async () => {
  openImportWizard()
  show()
  const bring = await screen.findByRole('button', { name: 'Import from Home' })
  for (const box of screen.getAllByRole('checkbox')) fireEvent.click(box)
  expect(bring).toBeDisabled()
  expect(screen.getByText('Nothing is chosen to import.')).toBeTruthy()
})

it('says when the folder was read, and shows how far a new read has got', async () => {
  openImportWizard()
  show()
  expect(await screen.findByText(/6 tracks, read just now\. No need to re-scan/)).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Re-scan' }))
  const bar = await screen.findByRole('progressbar', { name: 'Reading the music folder' })
  expect(bar).toHaveAttribute('aria-valuenow', '2')
  expect(screen.getByText('Music files: 2 of 6')).toBeTruthy()
  expect(screen.getByRole('button', { name: 'Import from Home' })).toBeDisabled()
})
