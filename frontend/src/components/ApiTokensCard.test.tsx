import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { ApiTokensCard } from './ApiTokensCard'

const json = (d: unknown, status = 200) => new Response(JSON.stringify(d), { status, headers: { 'content-type': 'application/json' } })
let admin: boolean
let sent: unknown[]
let tokens: unknown[]

beforeEach(() => {
  admin = false
  sent = []
  tokens = [
    {
      id: 1,
      name: 'Backups',
      shown: 'hb_abc123',
      areas: { library: 'read', playlists: 'write' },
      created_at: '2026-12-01T10:00:00Z',
      expires_at: null,
      last_used_at: null,
      token: null,
    },
  ]
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const url = new URL(input.url)
      if (url.pathname === '/api/auth/me') return json({ id: 1, username: 'me', is_admin: admin })
      if (url.pathname === '/api/api-tokens' && input.method === 'POST') {
        sent.push(await input.json())
        return json({ ...(tokens[0] as object), id: 2, token: 'hb_the-whole-token' }, 201)
      }
      if (url.pathname === '/api/api-tokens') return json(tokens)
      return json({ detail: 'Not found' }, 404)
    }),
  )
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

function show() {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <ApiTokensCard />
    </QueryClientProvider>,
  )
}

it('lists each token by what it may do, never the token itself', async () => {
  show()
  expect(await screen.findByText('Library: read · Playlists: change')).toBeInTheDocument()
  expect(screen.getByText('hb_abc123…')).toBeInTheDocument()
  expect(screen.getByText(/never ends · not used yet/)).toBeInTheDocument()
})

it('creates a token with the areas chosen, and shows it once', async () => {
  show()
  const create = await screen.findByRole('button', { name: 'Create token' })
  expect(create).toBeDisabled()
  fireEvent.change(screen.getByPlaceholderText('My backup script'), { target: { value: 'Stats' } })
  expect(create).toBeDisabled() // (no area yet)
  fireEvent.click(within(screen.getByRole('group', { name: 'Ratings and scrobbles' })).getByRole('button', { name: 'Read' }))
  fireEvent.click(within(screen.getByRole('group', { name: 'Library' })).getByRole('button', { name: 'Change' }))
  fireEvent.click(create)
  await waitFor(() => expect(sent).toEqual([{ name: 'Stats', areas: { history: 'read', library: 'write' }, expires_in_days: 90 }]))
  expect(await screen.findByText('hb_the-whole-token')).toBeInTheDocument()
})

it('offers the server’s settings to admins only', async () => {
  show()
  await screen.findByRole('group', { name: 'Library' })
  expect(screen.queryByRole('group', { name: 'Server settings' })).not.toBeInTheDocument()
  cleanup()
  admin = true
  show()
  expect(await screen.findByRole('group', { name: 'Server settings' })).toBeInTheDocument()
})
