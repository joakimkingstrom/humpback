import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { GetStarted } from './GetStarted'
import { closeGetStarted, openGetStarted } from '../getStarted'
import { closeImportWizard } from '../importWizard'

const json = (d: unknown, status = 200) => new Response(JSON.stringify(d), { status, headers: { 'content-type': 'application/json' } })
let servers: unknown[]
let me: unknown
let own: Record<string, unknown>
let put: unknown[]

beforeEach(() => {
  sessionStorage.clear()
  servers = []
  me = { is_admin: false, plex: true }
  own = { folder: null, cover_px: 1000, tracks: 0, folders: [] }
  put = []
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
      '2. Bring it with you',
      '3. Your history',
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
  expect(screen.getByRole('button', { name: '2. Bring it with you' })).toBeDisabled()
  cleanup()

  // Read, with music in it: on it goes.
  own = { folder: '/music', cover_px: 1000, tracks: 12, folders: [], scan_status: 'succeeded' }
  show()
  await waitFor(() => expect(screen.getByRole('button', { name: 'Next' })).toBeEnabled())
  fireEvent.click(screen.getByRole('button', { name: 'Next' }))
  expect(screen.getByRole('button', { name: '2. Bring it with you' }).getAttribute('aria-current')).toBe('step')
  fireEvent.click(screen.getByRole('button', { name: 'Back' }))
  expect(screen.getByRole('button', { name: '1. Your music' }).getAttribute('aria-current')).toBe('step')

  // Straight to the end, where Done closes it.
  fireEvent.click(screen.getByRole('button', { name: '6. Off you go' }))
  expect(screen.getByText('Where things are')).toBeTruthy()
  expect(screen.queryByRole('button', { name: 'Next' })).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Done' }))
  expect(screen.queryByRole('dialog')).toBeNull()
})

it('has only their own steps for someone who isn’t an admin', async () => {
  show()
  expect(await screen.findByRole('dialog', { name: 'Get started' })).toBeTruthy()
  expect(screen.getAllByRole('button', { name: /^\d\. / }).map((b) => b.textContent)).toEqual([
    '1. Your music',
    '2. Your history',
    '3. Off you go',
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

it('steps aside for the import’s window, opened from its step, and comes back after it', async () => {
  me = { is_admin: true, plex: true }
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
  act(() => openGetStarted())
  fireEvent.click(await screen.findByRole('button', { name: '2. Bring it with you' }))
  fireEvent.click(screen.getByRole('button', { name: 'Open the import' }))
  expect(screen.queryByRole('dialog', { name: 'Get started' })).toBeNull()
  act(() => closeImportWizard())
  expect(screen.getByRole('button', { name: '2. Bring it with you' }).getAttribute('aria-current')).toBe('step')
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
  await waitFor(() => expect(screen.getByRole('button', { name: '3. Your history' }).getAttribute('aria-current')).toBe('step'))
  // Each step it goes to is kept.
  fireEvent.click(screen.getByRole('button', { name: 'Next' }))
  await waitFor(() => expect(put.at(-1)).toMatchObject({ get_started: { step: 'analysis', done: false } }))
  fireEvent.click(screen.getByRole('button', { name: '6. Off you go' }))
  fireEvent.click(screen.getByRole('button', { name: 'Done' }))
  await waitFor(() => expect(put.at(-1)).toMatchObject({ get_started: { done: true } }))
  expect(screen.queryByRole('dialog')).toBeNull()
})
