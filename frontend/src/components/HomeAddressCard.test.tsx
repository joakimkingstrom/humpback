import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { HomeAddressCard } from './HomeAddressCard'

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it('shows where this server is, and takes an address set by hand', async () => {
  let state = { address: '81.2.69.160', manual: false, place: 'London, United Kingdom', looked_up_at: new Date().toISOString() }
  const bodies: unknown[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      if (input.method === 'PUT') {
        const body = await input.json()
        bodies.push(body)
        if (body.address === '10.0.0.1') return json({ detail: 'That’s an address on a private network: enter the public one.' }, 422)
        state = body.address
          ? { ...state, address: body.address, manual: true, place: 'Stockholm, Sweden' }
          : { ...state, address: '81.2.69.160', manual: false, place: 'London, United Kingdom' }
      }
      return json(state)
    }),
  )
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <HomeAddressCard />
    </QueryClientProvider>,
  )
  expect(await screen.findByText(/London, United Kingdom/)).toBeInTheDocument()
  expect(screen.getByText(/Looked up/)).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Look it up instead' })).not.toBeInTheDocument()

  const field = screen.getByLabelText('Public IP address')
  fireEvent.change(field, { target: { value: '10.0.0.1' } })
  fireEvent.click(screen.getByRole('button', { name: 'Save' }))
  expect(await screen.findByText(/private network/)).toBeInTheDocument()

  fireEvent.change(field, { target: { value: '2.125.160.216' } })
  fireEvent.click(screen.getByRole('button', { name: 'Save' }))
  expect(await screen.findByText(/Stockholm, Sweden/)).toBeInTheDocument()
  expect(screen.getByText('Set by hand')).toBeInTheDocument()

  fireEvent.click(screen.getByRole('button', { name: 'Look it up instead' }))
  expect(await screen.findByText(/London, United Kingdom/)).toBeInTheDocument()
  expect(bodies.at(-1)).toEqual({ address: null })
})
