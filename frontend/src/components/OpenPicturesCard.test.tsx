import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { OpenPicturesCard } from './OpenPicturesCard'

const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { 'content-type': 'application/json' } })

function serve(changes: object = {}) {
  const state = { give: true, take: true, given: 40, artists: 120, servers: 7, ...changes }
  const calls: { call: string; body?: unknown }[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const call = `${input.method} ${new URL(input.url).pathname}`
      const body = input.method === 'GET' ? undefined : await input.json().catch(() => undefined)
      calls.push({ call, body })
      if (call === 'PUT /api/federation/pictures') Object.assign(state, body)
      if (call.endsWith('/api/federation/open'))
        return json({ on: true, can: true, known: 39, servers: [], agreed: 0, established: 0, trial: false, mb_a_day: 1000, used_mb: 4 })
      return json(state)
    }),
  )
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <OpenPicturesCard />
    </QueryClientProvider>,
  )
  return calls
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it('says how many servers said which pictures they chose', async () => {
  serve()
  expect(await screen.findByText(/7 servers have shared picture choices for 120 artists here/)).toBeTruthy()
  expect(screen.getByText('40 artists so far')).toBeTruthy()
})

it('turns counting off', async () => {
  const calls = serve({ artists: 0, servers: 0 })
  await screen.findByText(/No other server has shared picture choices/)
  fireEvent.click(screen.getByRole('switch', { name: 'Count the pictures chosen on other servers' }))
  await waitFor(() => expect(calls.find((c) => c.call === 'PUT /api/federation/pictures')?.body).toEqual({ take: false }))
})
