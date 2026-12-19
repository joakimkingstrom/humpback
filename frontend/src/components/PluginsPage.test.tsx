import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { PluginsPage } from './PluginsPage'

const json = (d: unknown, status = 200) => new Response(JSON.stringify(d), { status, headers: { 'content-type': 'application/json' } })
let sent: [string, string, unknown][]
let plugins: Record<string, unknown>[]

const GIGS = {
  id: 'example-gigs',
  name: 'Example Gigs',
  version: '1.0.0',
  author: 'Someone',
  about: 'Gigs from Example.',
  homepage: 'https://example-gigs.com',
  kind: 'gigs',
  by: 'artist',
  hosts: ['api.example-gigs.com'],
  attribution: 'Gigs from Example',
  key: { label: 'API key', where: 'https://example-gigs.com/developers' },
  has_key: false,
  on: false,
  origin: 'file',
  origin_url: null,
  sha256: 'a'.repeat(64),
  may_pass_on: false,
  terms: null,
  added_at: '2026-12-17T10:00:00Z',
  asked_at: null,
  error: null,
  used_today: 3,
  most_per_day: 100,
}

beforeEach(() => {
  sent = []
  plugins = [GIGS]
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const url = new URL(input.url)
      if (input.method !== 'GET')
        sent.push([input.method, url.pathname, input.method === 'DELETE' ? null : await input.json().catch(() => null)])
      if (url.pathname === '/api/admin/plugins') return json(plugins)
      if (url.pathname === '/api/admin/plugins/address') return json({ detail: 'It isn’t JSON: nope' }, 422)
      if (url.pathname === '/api/admin/plugins/example-gigs/check')
        return json({
          ok: true,
          asked_for: 'Radiohead',
          found: 2,
          sample: [{ title: 'Radiohead live', starts: '2027-03-01 20:00' }],
          error: null,
        })
      if (url.pathname === '/api/admin/plugins/example-gigs') return json({ ...GIGS, has_key: true })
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
      <PluginsPage />
    </QueryClientProvider>,
  )
}

it('shows what a plugin does, and that it isn’t from the index', async () => {
  show()
  expect(await screen.findByText('Gigs, asked for each artist people follow.')).toBeInTheDocument()
  expect(screen.getByText('Asks api.example-gigs.com.')).toBeInTheDocument()
  expect(screen.getByText('3 of 100 requests today')).toBeInTheDocument()
  expect(screen.getByText(/Added from a file, not from the plugin index/)).toBeInTheDocument()
  // Its key first: it can't be switched on without one.
  expect(screen.getByRole('switch', { name: 'Example Gigs on' })).toBeDisabled()
  expect(screen.getByRole('button', { name: 'Check' })).toBeDisabled()
})

it('saves its key, and checks it', async () => {
  plugins = [{ ...GIGS, has_key: true }]
  show()
  fireEvent.change(await screen.findByPlaceholderText('Saved'), { target: { value: 'secret' } })
  fireEvent.click(screen.getByRole('button', { name: 'Save' }))
  await waitFor(() => expect(sent).toContainEqual(['PUT', '/api/admin/plugins/example-gigs', { key: 'secret' }]))
  fireEvent.click(screen.getByRole('button', { name: 'Check' }))
  expect(await screen.findByText('Asked about Radiohead: found two.')).toBeInTheDocument()
  expect(screen.getByText('title: Radiohead live · starts: 2027-03-01 20:00')).toBeInTheDocument()
})

it('says why a plugin can’t be added', async () => {
  plugins = []
  show()
  fireEvent.change(await screen.findByPlaceholderText('https://…/plugin.json'), { target: { value: 'https://example.com/p.json' } })
  fireEvent.click(screen.getByRole('button', { name: 'Add' }))
  expect(await screen.findByText('It isn’t JSON: nope')).toBeInTheDocument()
})

it('asks before removing one, and what it found', async () => {
  show()
  fireEvent.click(await screen.findByRole('button', { name: 'Remove' }))
  expect(screen.getByText('The gigs it found go too.')).toBeInTheDocument()
  fireEvent.click(screen.getAllByRole('button', { name: 'Remove' }).at(-1)!)
  await waitFor(() => expect(sent).toContainEqual(['DELETE', '/api/admin/plugins/example-gigs', null]))
})
