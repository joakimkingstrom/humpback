import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { ConnectedServer, FromPlexCard } from './LibrariesPage'

let admin = false
let sent: string[] = []
const server = {
  id: 7,
  machine_identifier: 'm',
  name: 'Home',
  kind: 'plex',
  is_owner: false,
  approved: true,
  connection_kind: 'remote',
  music_section_keys: ['3'],
}

beforeEach(() => {
  admin = false
  sent = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const url = new URL(input.url, 'http://localhost')
      const json = (body: unknown) => new Response(JSON.stringify(body), { headers: { 'content-type': 'application/json' } })
      if (input.method !== 'GET') sent.push(`${input.method} ${url.pathname}`)
      if (url.pathname === '/api/auth/me') return json({ id: 2, username: 'friend', plex: true, is_admin: admin, preferences: {} })
      if (url.pathname === '/api/libraries') return json([server])
      if (url.pathname === '/api/own-library/import/7/mine') return json({ tracks: 40, matched: 30, ratings: 12, played: 1 })
      if (url.pathname === '/api/libraries/7/sections') return json([])
      if (url.pathname === '/api/libraries/7/sync')
        return json({
          active: null,
          last: null,
          last_sync_at: null,
          counts: { artists: 0, albums: 0, tracks: 0, rated_tracks: 0, plays: 0 },
        })
      return json([])
    }),
  )
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const shown = (ui: React.ReactNode) =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>{ui}</MemoryRouter>
    </QueryClientProvider>,
  )

it('lets someone who isn’t an admin bring over their own ratings and plays', async () => {
  shown(<ConnectedServer server={server as never} />)
  fireEvent.click(await screen.findByRole('button', { name: 'Import' }))
  expect(await screen.findByText(/30 of 40 tracks are here too\. 12 ratings and 1 play count came over\./)).toBeInTheDocument()
  expect(sent).toEqual(['POST /api/own-library/import/7/mine'])
})

it('leaves that to the whole import for an admin', async () => {
  admin = true
  shown(
    <>
      <ConnectedServer server={server as never} />
      <FromPlexCard />
    </>,
  )
  await screen.findByText('Library sync')
  await vi.waitFor(() => expect(screen.queryByRole('button', { name: 'Import' })).not.toBeInTheDocument())
  expect(screen.queryByText('From Plex')).not.toBeInTheDocument()
})

it('shows someone with a Plex server connected its card, to import from', async () => {
  shown(<FromPlexCard />)
  fireEvent.click(await screen.findByRole('button', { name: 'Import' }))
  expect(await screen.findByText(/30 of 40 tracks are here too/)).toBeInTheDocument()
  expect(screen.queryByText('From Plex')).not.toBeInTheDocument()
})
