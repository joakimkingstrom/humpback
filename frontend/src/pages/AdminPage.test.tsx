import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { UsersCard } from './AdminPage'

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it('lists the people at paired servers the library is shared with, as name@server', async () => {
  let grants = [
    {
      id: 7,
      peer_id: 3,
      server: 'Joakim’s server',
      person: 'anna',
      what: 'stream',
      created_at: '2026-12-01T10:00:00Z',
      bytes_today: 0,
      bytes_sent: 1000,
      tracks_sent: 12,
      last_used_at: null,
    },
  ]
  const calls: string[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const call = `${input.method} ${new URL(input.url).pathname}`
      calls.push(call)
      if (call === 'GET /api/federation/grants') return json(grants)
      if (call === 'DELETE /api/federation/pairings/3/grants/7') {
        grants = []
        return new Response(null, { status: 204 })
      }
      return json([])
    }),
  )
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <UsersCard selfId={1} />
    </QueryClientProvider>,
  )
  expect(await screen.findByText('anna@Joakim’s server')).toBeInTheDocument()
  expect(screen.getByText('12 tracks played')).toBeInTheDocument()
  // Stopping is asked about first.
  fireEvent.click(screen.getByRole('button', { name: 'Stop sharing' }))
  await waitFor(() => expect(screen.getAllByRole('button', { name: 'Stop sharing' })).toHaveLength(2))
  fireEvent.click(screen.getAllByRole('button', { name: 'Stop sharing' })[1])
  await waitFor(() => expect(calls).toContain('DELETE /api/federation/pairings/3/grants/7'))
  await waitFor(() => expect(screen.queryByText('anna@Joakim’s server')).not.toBeInTheDocument())
})
