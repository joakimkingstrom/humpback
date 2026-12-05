import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { GetStarted } from './GetStarted'
import { closeGetStarted, openGetStarted } from '../getStarted'

const json = (d: unknown, status = 200) => new Response(JSON.stringify(d), { status, headers: { 'content-type': 'application/json' } })
let servers: unknown[]

beforeEach(() => {
  sessionStorage.clear()
  servers = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const url = new URL(input.url)
      if (url.pathname === '/api/servers') return json(servers)
      return json([])
    }),
  )
})
afterEach(() => {
  cleanup()
  closeGetStarted()
  vi.unstubAllGlobals()
})

const show = (at = '/') =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[at]}>
        <GetStarted />
      </MemoryRouter>
    </QueryClientProvider>,
  )

it('asks a new person to connect a server and pick its library, once a visit', async () => {
  show()
  expect(await screen.findByRole('dialog', { name: 'Get started' })).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Later' }))
  expect(screen.queryByRole('dialog')).toBeNull()
  cleanup()
  show()
  await new Promise((r) => setTimeout(r, 50))
  expect(screen.queryByRole('dialog')).toBeNull() // (put off till the next visit)
  // A library page's button opens it again.
  act(() => openGetStarted())
  expect(await screen.findByRole('dialog', { name: 'Get started' })).toBeTruthy()
})

it('leaves people with a library alone', async () => {
  servers = [
    {
      id: 1,
      machine_identifier: 'x',
      name: 'Home',
      is_owner: true,
      approved: true,
      connection_kind: 'local',
      music_section_keys: ['3'],
      last_connected_at: null,
    },
  ]
  show()
  await new Promise((r) => setTimeout(r, 50))
  expect(screen.queryByRole('dialog')).toBeNull()
})
