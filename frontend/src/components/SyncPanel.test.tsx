import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { SyncPanel } from './library'

const json = (d: unknown) => new Response(JSON.stringify(d), { headers: { 'content-type': 'application/json' } })
let owner: boolean
const status = () => ({
  active: null,
  last: null,
  last_full_sync_at: '2026-12-01T10:00:00Z',
  last_sync_at: '2026-12-04T10:00:00Z',
  owner_full_sync_at: owner ? null : '2026-12-03T10:00:00Z',
  is_owner: owner,
  counts: { artists: 3, albums: 4, tracks: 6, rated_tracks: 2, plays: 9 },
  incremental_minutes: 15,
  full_days: 7,
})

beforeEach(() => {
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => json(status())),
  )
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const show = () =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <SyncPanel serverId={1} />
      </MemoryRouter>
    </QueryClientProvider>,
  )

it("on someone else's server: your own ratings and plays, one button", async () => {
  owner = false
  show()
  expect(await screen.findByText(/syncing reads your own ratings and plays/)).toBeTruthy()
  expect(screen.getByRole('button', { name: 'Sync your ratings and plays' })).toBeTruthy()
  expect(screen.queryByRole('button', { name: 'Full resync' })).toBeNull()
  expect(screen.getByText('Rated by you')).toBeTruthy()
  expect(screen.queryByText('Artists')).toBeNull()
})

it("on your own server: the library's numbers and both syncs", async () => {
  owner = true
  show()
  expect(await screen.findByRole('button', { name: 'Full resync' })).toBeTruthy()
  expect(screen.getByRole('button', { name: 'Sync changes' })).toBeTruthy()
  expect(screen.getByText('Artists')).toBeTruthy()
  expect(screen.queryByText(/your own ratings and plays/)).toBeNull()
})
