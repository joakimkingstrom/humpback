import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { helpOf } from '../test/help'
import { afterEach, expect, it, vi } from 'vitest'
import { OpenTextsCard } from './OpenTextsCard'

const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { 'content-type': 'application/json' } })

function serve(changes: object = {}) {
  const state = {
    give: true,
    take: true,
    listed: 310,
    given: 2400,
    wanted: 900,
    taken: 12,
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
      if (call === 'PUT /api/federation/texts') Object.assign(state, body)
      if (call.endsWith('/api/federation/open'))
        return json({ on: true, can: true, known: 39, servers: [], agreed: 0, established: 0, trial: false, mb_a_day: 1000, used_mb: 4 })
      return json(state)
    }),
  )
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <OpenTextsCard />
    </QueryClientProvider>,
  )
  return calls
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it('says how many texts came from other servers and how many must give the same', async () => {
  serve()
  expect(await screen.findByText(/12 texts here are from other servers/)).toBeTruthy()
  expect(await helpOf('Biographies, reviews and ratings')).toMatch(/servers on 3 unrelated networks/)
  expect(screen.getByText(/texts for 310 of the 900 artists and albums/)).toBeTruthy()
  expect(screen.getByText('2,400 so far')).toBeTruthy()
})

it('turns giving off', async () => {
  const calls = serve({ taken: 0, listed: 0 })
  await screen.findByText(/No text here is from other servers alone/)
  fireEvent.click(screen.getByRole('switch', { name: 'Give the texts and ratings this server looked up' }))
  await waitFor(() => expect(calls.find((c) => c.call === 'PUT /api/federation/texts')?.body).toEqual({ give: false }))
})
