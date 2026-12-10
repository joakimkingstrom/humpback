import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, expect, it, vi } from 'vitest'
import { StatusCard } from './StatusCard'

const service = (name: string, state: string) => ({
  name,
  group: 'instance',
  state,
  subtitle: null,
  detail: state === 'off' ? 'Not set up' : null,
  usage: null,
  link: null,
})

function renderCard({ admin, connections }: { admin: boolean; connections: unknown[] }) {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const path = new URL(input.url).pathname
      const body =
        path === '/api/health'
          ? { database: true, worker: { healthy: true }, version: '1.0.0', commit: null }
          : path === '/api/status/connections'
            ? connections
            : { id: 1, username: 'owner', is_admin: admin }
      return new Response(JSON.stringify(body), { headers: { 'content-type': 'application/json' } })
    }),
  )
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <StatusCard />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it('says more services can be set up, instead of naming each one', async () => {
  renderCard({ admin: true, connections: [service('JamBase', 'ok'), service('Tailscale', 'off'), service('Tidal', 'off')] })
  expect(await screen.findByText('JamBase')).toBeInTheDocument()
  expect(await screen.findByRole('link', { name: 'Settings' })).toHaveAttribute('href', '/settings/common/services')
  expect(screen.queryByText('Tailscale')).not.toBeInTheDocument()
  expect(screen.queryByText(/Not set up/)).not.toBeInTheDocument()
})

it('tells others an admin can set them up, and says nothing once all are', async () => {
  renderCard({ admin: false, connections: [service('Tidal', 'off')] })
  expect(await screen.findByText('An admin can set up more services in Settings.')).toBeInTheDocument()
  cleanup()
  renderCard({ admin: true, connections: [service('Tailscale', 'ok')] })
  expect(await screen.findByText('Tailscale')).toBeInTheDocument()
  expect(screen.queryByText(/more services/)).not.toBeInTheDocument()
})
