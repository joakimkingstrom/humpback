import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { NetworkMapCard } from './NetworkMapCard'

const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { 'content-type': 'application/json' } })

const gap = (cell: number, name: string, near: boolean, world: number, mine: number) => ({
  cell,
  name,
  region: 'Soundtrack · Score',
  x: 0.4,
  y: 0.6,
  world,
  mine,
  near,
})

function serve(changes: object = {}, on = true, paired = false) {
  const map = {
    shared: true,
    world: 'f7db56be413ce4af',
    cells: 1024,
    tracks: 101020,
    albums: 7400,
    enough_here: true,
    servers: 5,
    waiting: 2,
    needed: 3,
    gaps: [gap(20, 'Bossa Nova · Samba', true, 1.4, 0.02), gap(31, 'Gangsta · Conscious', false, 0.9, 0)],
    ...changes,
  }
  const calls: { call: string; body?: unknown }[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const call = `${input.method} ${new URL(input.url).pathname}`
      const body = input.method === 'GET' ? undefined : await input.json().catch(() => undefined)
      calls.push({ call, body })
      if (call === 'PUT /api/federation/map') map.shared = body.on
      if (call.endsWith('/api/federation/open'))
        return json({ on, can: true, known: 39, servers: [], agreed: 0, established: 0, trial: false, mb_a_day: 100, used_mb: 4 })
      return json(map)
    }),
  )
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <NetworkMapCard paired={paired} />
    </QueryClientProvider>,
  )
  return calls
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it('lists the gaps, those next to music you have apart from the rest', async () => {
  serve()
  expect(await screen.findByText('Bossa Nova · Samba')).toBeTruthy()
  expect(screen.getByText('Next to music you have').parentElement?.textContent).toContain('1.4% of the network')
  expect(screen.getByText('Next to music you have').parentElement?.textContent).toContain('0.02% here')
  expect(screen.getByText('Further afield').parentElement?.textContent).toContain('Gangsta · Conscious')
  expect(screen.getByText('Further afield').parentElement?.textContent).toContain('none here')
  expect(screen.getByText(/Compared with 5 servers/)).toBeTruthy()
})

it('says what it’s waiting for', async () => {
  serve({ servers: 1, gaps: [] })
  expect(
    await screen.findByText(/Gaps show once 3 servers with standing here.*1 so far, and 2 more that haven’t earned standing yet/),
  ).toBeTruthy()
  cleanup()
  serve({ enough_here: false, tracks: 0, albums: 0, gaps: [] })
  expect(await screen.findByText(/hasn’t been through sonic analysis yet/)).toBeTruthy()
})

it('stops giving the library’s shape when asked', async () => {
  const calls = serve()
  const given = await screen.findByRole('switch', { name: 'Give this library’s shape' })
  expect(given.getAttribute('aria-checked')).toBe('true')
  fireEvent.click(given)
  await waitFor(() => expect(calls.some((c) => c.call === 'PUT /api/federation/map')).toBe(true))
  expect(calls.find((c) => c.call === 'PUT /api/federation/map')?.body).toEqual({ on: false })
})

it('compares with paired servers while this one isn’t on the network', async () => {
  serve({ servers: 2, paired: 2, waiting: 0, gaps: [] }, false, true)
  expect(await screen.findByText(/Gaps show once 3 paired servers have given their library’s shape: 2 so far\./)).toBeTruthy()
  cleanup()
  serve({ servers: 3, paired: 3, waiting: 0 }, false, true)
  expect(await screen.findByText('Bossa Nova · Samba')).toBeTruthy()
  expect(screen.getByText('Next to music you have').parentElement?.textContent).toContain('1.4% at paired servers')
  expect(screen.getByText('Compared with 3 paired servers.')).toBeTruthy()
})

it('isn’t there while this server neither takes part nor exchanges figures with a paired one', async () => {
  const calls = serve({}, false, false)
  await waitFor(() => expect(calls.some((c) => c.call === 'GET /api/federation/open')).toBe(true))
  expect(screen.queryByText('Gaps in this library')).toBeNull()
  expect(calls.some((c) => c.call === 'GET /api/federation/map')).toBe(false)
})
