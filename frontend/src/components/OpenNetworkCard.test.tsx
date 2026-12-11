import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { OpenNetworkCard } from './OpenNetworkCard'

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })

const other = {
  key_id: 'a'.repeat(32),
  name: 'Other',
  address: 'https://other.example',
  neighbour: true,
  last_reached_at: null,
  silent: 2,
}

function serve(start: { on: boolean; can: boolean }) {
  const state = { ...start, known: 0, servers: [] as (typeof other)[] }
  const calls: { call: string; body?: unknown }[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const call = `${input.method} ${new URL(input.url).pathname}`
      const body = input.method === 'GET' ? undefined : await input.json().catch(() => undefined)
      calls.push({ call, body })
      if (call === 'PUT /api/federation/open') state.on = body.on
      if (call === 'DELETE /api/federation/open/servers') {
        state.servers = []
        state.known = 0
      }
      if (call === 'POST /api/federation/open/servers') {
        if (!body.address.startsWith('https://')) return json({ detail: 'A server of the open network has an https:// address.' }, 400)
        state.servers = [other]
        state.known = 3
      }
      return json(state)
    }),
  )
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <OpenNetworkCard />
    </QueryClientProvider>,
  )
  return calls
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it('is off until it’s turned on, and says what taking part makes known', async () => {
  const calls = serve({ on: false, can: true })
  const part = await screen.findByRole('switch', { name: 'Take part in the open network' })
  expect(part).toHaveAttribute('aria-checked', 'false')
  expect(screen.getByText(/makes this server’s address and name known/)).toBeInTheDocument()
  expect(screen.queryByText('A server that takes part')).not.toBeInTheDocument()
  fireEvent.click(part)
  await waitFor(() => expect(part).toHaveAttribute('aria-checked', 'true'))
  expect(calls.find((c) => c.call === 'PUT /api/federation/open')?.body).toEqual({ on: true })
  expect(screen.getByText(/No servers known yet/)).toBeInTheDocument()

  // A way in: a server's address. What's wrong with one is said.
  fireEvent.change(screen.getByLabelText('A server that takes part'), { target: { value: 'http://other.example' } })
  fireEvent.click(screen.getByRole('button', { name: 'Add' }))
  expect(await screen.findByText(/has an https:\/\/ address/)).toBeInTheDocument()
  fireEvent.change(screen.getByLabelText('A server that takes part'), { target: { value: 'https://other.example' } })
  fireEvent.click(screen.getByRole('button', { name: 'Add' }))
  expect(await screen.findByText('Other')).toBeInTheDocument()
  expect(screen.getByText(/3 servers known, 1 of them asked in turn/)).toBeInTheDocument()
  expect(screen.getByText(/not reached yet · hasn’t answered 2 times/)).toBeInTheDocument()

  // Turning it off keeps them, for turning it on again; forgetting is asked for, and asked about.
  fireEvent.click(part)
  expect(await screen.findByText(/3 servers remembered from when this was on/)).toBeInTheDocument()
  expect(calls.some((c) => c.call === 'DELETE /api/federation/open/servers')).toBe(false)
  fireEvent.click(screen.getByRole('button', { name: 'Forget them' }))
  expect(screen.getByText('Forget the 3 servers?')).toBeInTheDocument()
  fireEvent.click(screen.getAllByRole('button', { name: 'Forget them' }).at(-1)!)
  await waitFor(() => expect(screen.queryByText(/remembered from when this was on/)).not.toBeInTheDocument())
  expect(calls.some((c) => c.call === 'DELETE /api/federation/open/servers')).toBe(true)
})

it('can’t be turned on without an https address of the server’s own', async () => {
  serve({ on: false, can: false })
  expect(await screen.findByRole('switch', { name: 'Take part in the open network' })).toBeDisabled()
  expect(screen.getByText(/needs an https address for this server/)).toBeInTheDocument()
})
