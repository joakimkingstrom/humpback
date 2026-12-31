import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { PluginsPage } from './PluginsPage'

const json = (d: unknown, status = 200) => new Response(JSON.stringify(d), { status, headers: { 'content-type': 'application/json' } })
let sent: [string, string, unknown][]
let plugins: Record<string, unknown>[]
let indexed: Record<string, unknown>[]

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
  indexed = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const url = new URL(input.url)
      if (input.method !== 'GET')
        sent.push([input.method, url.pathname, input.method === 'DELETE' ? null : await input.json().catch(() => null)])
      if (url.pathname === '/api/admin/plugins') return json(plugins)
      if (url.pathname === '/api/admin/plugins/index' && input.method === 'GET')
        return json({ url: 'https://example.com/index.json', plugins: indexed, error: null })
      if (url.pathname === '/api/admin/plugins/index') return json({ ...GIGS, origin: 'index' }, 201)
      if (url.pathname === '/api/admin/plugins/example-gigs/update') return json({ ...GIGS, version: '1.1.0' })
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
  expect(screen.getByText('What it found is removed too.')).toBeInTheDocument()
  fireEvent.click(screen.getAllByRole('button', { name: 'Remove' }).at(-1)!)
  await waitFor(() => expect(sent).toContainEqual(['DELETE', '/api/admin/plugins/example-gigs', null]))
})

const LISTED = {
  id: 'example-gigs',
  name: 'Example Gigs',
  version: '1.1.0',
  author: 'Someone',
  about: 'Gigs from Example.',
  kind: 'gigs',
  pictures: null,
  by: 'artist',
  hosts: ['api.example-gigs.com', 'cdn.example-gigs.com'],
  key: true,
  sha256: 'b'.repeat(64),
  added: false,
  update: false,
}

it('lists what the plugin index has, and adds one from it', async () => {
  plugins = []
  indexed = [
    LISTED,
    { ...LISTED, id: 'example-ratings', name: 'Example Ratings', kind: 'album_rating', by: 'album', key: false, added: true },
  ]
  show()
  expect(await screen.findByText('From the plugin index')).toBeInTheDocument()
  expect(
    screen.getByText(
      'Gigs, asked for each artist people follow. Version 1.1.0 by Someone. Asks api.example-gigs.com, cdn.example-gigs.com. Needs a key of your own.',
    ),
  ).toBeInTheDocument()
  expect(screen.getByText('Added')).toBeInTheDocument()
  fireEvent.click(screen.getAllByRole('button', { name: 'Add' })[0]!)
  await waitFor(() => expect(sent).toContainEqual(['POST', '/api/admin/plugins/index', { id: 'example-gigs' }]))
})

it('offers an update the index has, saying what changes first', async () => {
  plugins = [{ ...GIGS, has_key: true, on: true }]
  indexed = [{ ...LISTED, added: true, update: true }]
  show()
  expect(await screen.findByText('Version 1.1.0 is in the plugin index.')).toBeInTheDocument()
  expect(screen.getByText('Update ready')).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Update' }))
  expect(screen.getByText('Update Example Gigs to version 1.1.0?')).toBeInTheDocument()
  expect(screen.getByText('It will also ask cdn.example-gigs.com. It stays on.')).toBeInTheDocument()
  fireEvent.click(screen.getAllByRole('button', { name: 'Update' }).at(-1)!)
  await waitFor(() => expect(sent).toContainEqual(['POST', '/api/admin/plugins/example-gigs/update', null]))
})
