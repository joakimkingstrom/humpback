import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { helpOf } from '../test/help'
import { afterEach, expect, it, vi } from 'vitest'
import { OpenSaidCard } from './OpenSaidCard'

const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { 'content-type': 'application/json' } })

function serve(changes: object = {}) {
  const state = {
    give: true,
    take: true,
    said: 310,
    given: 2400,
    wanted: 900,
    filled: { similar: 120, styles: 45, moods: 0, popularity: 3100 },
    needed: 3,
    ...changes,
  }
  const calls: { call: string; body?: unknown }[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const call = `${input.method} ${new URL(input.url).pathname}`
      const body = input.method === 'GET' ? undefined : await input.json().catch(() => undefined)
      calls.push({ call, body })
      if (call === 'PUT /api/federation/said') Object.assign(state, body)
      if (call.endsWith('/api/federation/open'))
        return json({ on: true, can: true, known: 39, servers: [], agreed: 0, established: 0, trial: false, mb_a_day: 1000, used_mb: 4 })
      return json(state)
    }),
  )
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <OpenSaidCard />
    </QueryClientProvider>,
  )
  return calls
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it('says what was filled in and from how many servers a name is used', async () => {
  serve()
  expect(await screen.findByText(/similar artists for 120, styles for 45, moods for 0, popularity for 3,100 tracks/)).toBeTruthy()
  expect(await helpOf('Similar artists, styles, and moods')).toMatch(/servers on 3 unrelated networks/)
  expect(screen.getByText('2,400 artists and albums have something to share')).toBeTruthy()
})

it('turns taking off', async () => {
  const calls = serve({ filled: { similar: 0, styles: 0, moods: 0, popularity: 0 } })
  await screen.findByText(/Nothing has been filled in/)
  fireEvent.click(screen.getByRole('switch', { name: 'Request what other servers share' }))
  await waitFor(() => expect(calls.find((c) => c.call === 'PUT /api/federation/said')?.body).toEqual({ take: false }))
})
