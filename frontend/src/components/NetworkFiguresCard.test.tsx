import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { helpOf } from '../test/help'
import { afterEach, expect, it, vi } from 'vitest'
import { NetworkFiguresCard } from './NetworkFiguresCard'

const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { 'content-type': 'application/json' } })

function serve(on: boolean, paired = false, changes: object = {}) {
  const census = {
    counted: true,
    servers: 12,
    waiting: 5,
    known: 40,
    versions: { '1.4.0': 9, '1.3.2': 3 },
    different: { tracks: 310000, albums: 28000, artists: 9000 },
    added_up: { tracks: 900000, albums: 70000, artists: 30000 },
    answers: 125000,
    mine: {
      tracks: 101199,
      albums: 7000,
      artists: 2500,
      answers: 6400,
      taken: 300,
      checked: 45,
      mismatches: 3,
      with_standing: 2,
      stopped: 1,
      agreed: 0,
      established: 0,
      given_mb: 4,
    },
    ...changes,
  }
  const calls: { call: string; body?: unknown }[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const call = `${input.method} ${new URL(input.url).pathname}`
      const body = input.method === 'GET' ? undefined : await input.json().catch(() => undefined)
      calls.push({ call, body })
      if (call === 'PUT /api/federation/census') census.counted = body.on
      if (call.endsWith('/api/federation/open'))
        return json({ on, can: true, known: 39, servers: [], agreed: 0, established: 0, trial: false, mb_a_day: 100, used_mb: 4 })
      return json(census)
    }),
  )
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <NetworkFiguresCard paired={paired} />
    </QueryClientProvider>,
  )
  return calls
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it('adds up what the servers met say of themselves, and says it’s this server’s view', async () => {
  const calls = serve(true)
  expect(await screen.findByText('The network, as seen from here')).toBeInTheDocument()
  expect(screen.getByText('servers counted')).toBeInTheDocument()
  expect(screen.getByText('of 40 known')).toBeInTheDocument()
  expect(screen.getByText('310,000')).toBeInTheDocument()
  expect(screen.getByText('900,000 added up')).toBeInTheDocument()
  expect(await helpOf('The network, as seen from here')).toMatch(/another server may show slightly different figures/)
  expect(
    screen.getByText(/5 more servers have reported their figures, and aren’t counted until they have earned trust here/),
  ).toBeInTheDocument()
  expect(screen.getByText(/Versions: 1\.4\.0 \(9\), 1\.3\.2 \(3\)/)).toBeInTheDocument()
  expect(screen.getByText(/45 checked, 3 of them wrong\. 2 servers are trusted here, 1 stopped/)).toBeInTheDocument()

  const counted = screen.getByRole('switch', { name: 'Add this server’s stats to humpback.network' })
  expect(counted).toHaveAttribute('aria-checked', 'true')
  fireEvent.click(counted)
  await waitFor(() => expect(calls.find((c) => c.call === 'PUT /api/federation/census')?.body).toEqual({ on: false }))
})

it('isn’t there while this server doesn’t take part', async () => {
  const calls = serve(false)
  await waitFor(() => expect(calls.some((c) => c.call === 'GET /api/federation/open')).toBe(true))
  expect(screen.queryByText('The network, as seen from here')).not.toBeInTheDocument()
  expect(calls.some((c) => c.call === 'GET /api/federation/census')).toBe(false)
})

it('adds up its own figures and its paired servers’ while it isn’t on the network', async () => {
  const calls = serve(false, true, { servers: 3, paired: 2, known: 3, waiting: 0 })
  expect(await screen.findByText('This server and its paired servers')).toBeInTheDocument()
  expect(screen.getByText('of 3 known, 2 paired')).toBeInTheDocument()
  expect(await helpOf('This server and its paired servers')).toMatch(/paired servers/)
  expect(screen.queryByText('This server’s part')).not.toBeInTheDocument()
  expect(await helpOf('Add this server’s stats to humpback.network')).toMatch(
    /^The paired servers this one gives figures to are sent its counts/,
  )
  expect(calls.some((c) => c.call === 'GET /api/federation/census')).toBe(true)
})
