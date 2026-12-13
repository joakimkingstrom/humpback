import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { GetStartedBellItem } from './BellWindows'
import { GetStarted } from './GetStarted'
import { closeGetStarted, openGetStarted } from '../getStarted'

const json = (d: unknown, status = 200) => new Response(JSON.stringify(d), { status, headers: { 'content-type': 'application/json' } })
let servers: unknown[]
let me: unknown
let own: Record<string, unknown>
let put: unknown[]
let scans: number
let analyser: Record<string, unknown>

beforeEach(() => {
  sessionStorage.clear()
  servers = []
  me = { is_admin: false, plex: true }
  own = { folder: null, cover_px: 1000, tracks: 0, folders: [] }
  put = []
  scans = 0
  analyser = { level: null, quick_first: null, jobs: null, on: null, levels: {}, first: 0 }
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const url = new URL(input.url)
      if (url.pathname === '/api/auth/me/preferences') {
        const body = await input.json()
        put.push(body)
        me = { ...(me as object), preferences: body }
        return json(me)
      }
      if (url.pathname === '/api/libraries') return json(servers)
      if (url.pathname === '/api/auth/me') return json(me)
      if (url.pathname === '/api/own-library') return json(own)
      if (url.pathname === '/api/sonic/analyser') {
        if (input.method === 'PUT') analyser = { ...analyser, ...(await input.json()) }
        return json(analyser)
      }
      if (url.pathname === '/api/own-library/scan') {
        scans += 1
        return json({ ...own, scan_status: 'queued', tags_only: true })
      }
      return json([])
    }),
  )
})
afterEach(() => {
  cleanup()
  closeGetStarted()
  vi.unstubAllGlobals()
})

const show = (at = '/') =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[at]}>
        <GetStarted />
        <ul aria-label="Bell">
          <GetStartedBellItem onNavigate={() => {}} />
        </ul>
      </MemoryRouter>
    </QueryClientProvider>,
  )

it('asks a new person to connect a server and pick its library, once a visit', async () => {
  show()
  expect(await screen.findByRole('dialog', { name: 'Get started' })).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Later' }))
  expect(screen.queryByRole('dialog')).toBeNull()
  cleanup()
  show()
  await new Promise((r) => setTimeout(r, 50))
  expect(screen.queryByRole('dialog')).toBeNull() // (put off till the next visit)
  // A library page's button opens it again.
  act(() => openGetStarted())
  expect(await screen.findByRole('dialog', { name: 'Get started' })).toBeTruthy()
})

it('is a run of steps, each one skippable: an admin has them all', async () => {
  me = { is_admin: true, plex: false }
  show()
  const steps = () => screen.getAllByRole('button', { name: /^\d\. / }).map((b) => b.textContent)
  expect(await screen.findByRole('dialog', { name: 'Get started' })).toBeTruthy()
  await waitFor(() =>
    expect(steps()).toEqual([
      '1. Your music',
      '2. Import data',
      '3. Import scrobbles',
      '4. The analysis',
      '5. The network',
      '6. Off you go',
    ]),
  )
  expect(screen.getByRole('button', { name: '1. Your music' }).getAttribute('aria-current')).toBe('step')
  expect(screen.queryByRole('button', { name: 'Back' })).toBeNull()

  // No folder read yet: the first step holds, and says why.
  expect(await screen.findByText('Read your music folder first.')).toBeTruthy()
  expect(screen.getByRole('button', { name: 'Next' })).toBeDisabled()
  expect(screen.getByRole('button', { name: '2. Import data' })).toBeDisabled()
  cleanup()

  // Read (quickly: the tags alone), with music in it: on it goes.
  own = { folder: '/music', cover_px: 1000, tracks: 12, folders: [], scan_status: 'succeeded', tags_only: true }
  show()
  await waitFor(() => expect(screen.getByRole('button', { name: 'Next' })).toBeEnabled())
  fireEvent.click(screen.getByRole('button', { name: 'Next' }))
  expect(screen.getByRole('button', { name: '2. Import data' }).getAttribute('aria-current')).toBe('step')
  fireEvent.click(screen.getByRole('button', { name: 'Back' }))
  expect(screen.getByRole('button', { name: '1. Your music' }).getAttribute('aria-current')).toBe('step')

  // Straight to the end, which asks whether to start the analysis (it waits till then);
  // Done closes it.
  fireEvent.click(screen.getByRole('button', { name: '6. Off you go' }))
  expect(await screen.findByText('Where things are')).toBeTruthy()
  fireEvent.click(await screen.findByRole('button', { name: 'Start it' }))
  await waitFor(() => expect(analyser.on).toBe(true))
  expect(await screen.findByText(/It’s switched on/)).toBeTruthy()
  expect(screen.queryByRole('button', { name: 'Next' })).toBeNull()
  expect(scans).toBe(0)
  fireEvent.click(screen.getByRole('button', { name: 'Done' }))
  expect(screen.queryByRole('dialog')).toBeNull()
  // Closed: the rest of the files (covers, lyrics, pictures) is read now.
  await waitFor(() => expect(scans).toBe(1))
})

it('has only their own steps for someone who isn’t an admin', async () => {
  show()
  expect(await screen.findByRole('dialog', { name: 'Get started' })).toBeTruthy()
  expect(screen.getAllByRole('button', { name: /^\d\. / }).map((b) => b.textContent)).toEqual([
    '1. Your music',
    '2. Import data',
    '3. Import scrobbles',
    '4. Off you go',
  ])
})

it('leaves people with a library alone', async () => {
  servers = [
    {
      id: 1,
      machine_identifier: 'x',
      name: 'Home',
      is_owner: true,
      approved: true,
      connection_kind: 'local',
      kind: 'own',
      music_section_keys: ['3'],
      last_connected_at: null,
    },
  ]
  show()
  await new Promise((r) => setTimeout(r, 50))
  expect(screen.queryByRole('dialog')).toBeNull()
})

it('imports from Plex in its own step, with the steps one under another as they’re reached', async () => {
  me = { is_admin: true, plex: false }
  own = { folder: '/music', cover_px: 1000, tracks: 12, folders: [], scan_status: 'succeeded' }
  show()
  act(() => openGetStarted())
  await waitFor(() => expect(screen.getByRole('button', { name: '2. Import data' })).toBeEnabled())
  fireEvent.click(screen.getByRole('button', { name: '2. Import data' }))
  expect(screen.getByText('Import data from Plex')).toBeTruthy()
  // No Plex account yet: connecting one is the first thing, and only that's shown.
  expect(await screen.findByText(/Connect to Plex to import your ratings, play counts, playlists, pictures, and more/)).toBeTruthy()
  expect(screen.queryByRole('region', { name: 'Its music' })).toBeNull()
})

it('picks up where it was left, even with the library there, till Done', async () => {
  me = { is_admin: true, plex: true, preferences: { get_started: { step: 'history', done: false } } }
  own = { folder: '/music', cover_px: 1000, tracks: 12, folders: [], scan_status: 'succeeded' }
  servers = [
    {
      id: 9,
      machine_identifier: 'own',
      name: 'Your music',
      is_owner: true,
      approved: true,
      connection_kind: 'own',
      kind: 'own',
      music_section_keys: ['1'],
      last_connected_at: null,
    },
  ]
  show()
  await waitFor(() => expect(screen.getByRole('button', { name: '3. Import scrobbles' }).getAttribute('aria-current')).toBe('step'))
  // Each step it goes to is kept.
  fireEvent.click(screen.getByRole('button', { name: 'Next' }))
  await waitFor(() => expect(put.at(-1)).toMatchObject({ get_started: { step: 'analysis', done: false } }))
  fireEvent.click(screen.getByRole('button', { name: '6. Off you go' }))
  fireEvent.click(screen.getByRole('button', { name: 'Done' }))
  await waitFor(() => expect(put.at(-1)).toMatchObject({ get_started: { done: true } }))
  expect(screen.queryByRole('dialog')).toBeNull()
})

it('waits in the bell when it’s put away unfinished, and can be stopped from there', async () => {
  me = { is_admin: false, plex: true, preferences: { get_started: { step: 'connect', done: false } } }
  show()
  const bell = () => within(screen.getByRole('list', { name: 'Bell' }))
  expect(await screen.findByRole('dialog', { name: 'Get started' })).toBeTruthy()
  expect(bell().queryByText('Get started')).toBeNull()
  // Closed: in the bell, at its step; opened again from there.
  fireEvent.click(screen.getByRole('button', { name: 'Close' }))
  expect(await bell().findByText(/^Step 1 of \d+: /)).toBeTruthy()
  fireEvent.click(bell().getByRole('button', { name: 'Open' }))
  expect(await screen.findByRole('dialog', { name: 'Get started' })).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Later' }))
  // Stopped from the bell: asked first; then it's finished, and gone from the bell.
  fireEvent.click(await bell().findByRole('button', { name: 'Stop: Get started' }))
  fireEvent.click(await screen.findByRole('button', { name: 'Stop it' }))
  await waitFor(() => expect(put.at(-1)).toMatchObject({ get_started: { step: 'connect', done: true } }))
  await waitFor(() => expect(bell().queryByText('Get started')).toBeNull())
})
