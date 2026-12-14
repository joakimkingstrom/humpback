import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { OpenAnalysisCard } from './OpenAnalysisCard'

const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { 'content-type': 'application/json' } })
const MODELS = { effnet_track: 'effnet-a', clap: 'clap-a' }

function serve(changes: object = {}) {
  const state = {
    give: true,
    take: true,
    version: 1,
    models: MODELS,
    taken: 1200,
    wanted: 3400,
    offers: [
      { version: 1, models: MODELS, servers: 4, tracks: 210000, ours: true },
      { version: 2, models: { ...MODELS, effnet_track: 'effnet-b' }, servers: 1, tracks: 9000, ours: false },
    ],
    ...changes,
  }
  const calls: { call: string; body?: unknown }[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const call = `${input.method} ${new URL(input.url).pathname}`
      const body = input.method === 'GET' ? undefined : await input.json().catch(() => undefined)
      calls.push({ call, body })
      if (call === 'PUT /api/federation/analysis') Object.assign(state, body)
      if (call.endsWith('/api/federation/open'))
        return json({ on: true, can: true, known: 39, servers: [], agreed: 0, established: 0, trial: false, mb_a_day: 1000, used_mb: 4 })
      return json(state)
    }),
  )
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <OpenAnalysisCard />
    </QueryClientProvider>,
  )
  return calls
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it('says what was taken and what is on offer, the way used here marked', async () => {
  serve()
  expect(await screen.findByText(/1,200 tracks here go by an analysis another server gave/)).toBeTruthy()
  expect(screen.getByText(/3,400 recordings here haven’t been analysed yet/)).toBeTruthy()
  expect(screen.getByText('4 servers · 210,000 recordings')).toBeTruthy()
  expect(screen.getByText('The one used here')).toBeTruthy()
  expect(screen.getByText('Analysed another way')).toBeTruthy()
})

it('turns taking and giving off, each by itself', async () => {
  const calls = serve({ offers: [] })
  await screen.findByText(/No server with standing here says it has an analysis/)
  fireEvent.click(screen.getByRole('switch', { name: 'Take other servers’ analysis' }))
  await waitFor(() => expect(calls.find((c) => c.call === 'PUT /api/federation/analysis')?.body).toEqual({ take: false }))
  fireEvent.click(await screen.findByRole('switch', { name: 'Give this server’s analysis' }))
  await waitFor(() => expect(calls.filter((c) => c.call === 'PUT /api/federation/analysis').at(-1)?.body).toEqual({ give: false }))
})

it('says what listeners taught the dials, given and agreed on', async () => {
  serve({ dials_given: ['heavy'], dials_said: { heavy: 3, energy: 1 }, dials_agreed: { heavy: 3 } })
  expect(await screen.findByText(/servers agree on what their listeners taught soft to heavy\./)).toBeTruthy()
  expect(screen.getByText(/This server gives what its listeners taught soft to heavy\./)).toBeTruthy()
})

it('says nothing of the dials when no server has said anything', async () => {
  serve()
  await screen.findByText(/1,200 tracks here/)
  expect(screen.queryByText('The dials')).toBeNull()
})

it('has nothing of taking on a machine quick enough to analyse its own', async () => {
  serve({ offered: false, seconds_a_track: 0.2, taken: 0, wanted: 0 })
  expect(await screen.findByRole('switch', { name: 'Give this server’s analysis' })).toBeTruthy()
  expect(screen.queryByRole('switch', { name: 'Take other servers’ analysis' })).toBeNull()
  expect(screen.queryByText('On offer')).toBeNull()
  expect(screen.queryByText(/go by an analysis another server gave/)).toBeNull()
})
