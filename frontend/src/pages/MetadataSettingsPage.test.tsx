import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, expect, it, vi } from 'vitest'
import { MetadataSettingsPage } from './MetadataSettingsPage'

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })

const all = ['never', 'fill', 'suggest', 'replace']
const choices = {
  own: {
    genres: all,
    dates: all,
    labels: all,
    release_types: all,
    countries: ['never', 'fill'],
    band_members: ['never', 'fill'],
    identity: ['never', 'suggest'],
  },
  friends: {
    genres: all,
    dates: all,
    labels: all,
    release_types: all,
    countries: ['never', 'suggest', 'fill'],
    band_members: ['never', 'suggest', 'fill'],
    identity: ['never', 'suggest'],
  },
}
const fill = { genres: 'fill', dates: 'fill', labels: 'fill', release_types: 'fill', countries: 'fill', band_members: 'fill' }
const suggest = Object.fromEntries(Object.keys(fill).map((name) => [name, 'suggest']))

const away = {
  peer_id: 7,
  name: 'Away',
  take: false,
  taken: 0,
  taken_at: null,
  checked: 0,
  mismatches: 0,
  stopped_at: null as string | null,
  problem: null as string | null,
  evidence: [] as unknown[],
}

const label = {
  id: 1,
  kind: 'album',
  field: 'labels',
  server_id: 1,
  rating_key: 20,
  title: 'OK Computer',
  artist: 'Radiohead',
  thumb: null,
  value: { label: 'Parlophone' },
  was: { label: null },
  by: 'Away',
}
const titles = {
  ...label,
  id: 2,
  field: 'identity',
  value: { title: 'OK Computer OKNOTOK', tracks: [[1, 2, 'Paranoid Android (Remastered)']] },
  was: { title: 'OK Computer', tracks: [[1, 2, 'Paranoid Android']] },
  by: null,
}

function serve(server = away) {
  const state = {
    has_library: true,
    start: 'add',
    own: { ...fill, identity: 'never' } as Record<string, string>,
    friends: { ...suggest, identity: 'never' } as Record<string, string>,
    choices,
    applied: { labels: 412, release_types: 1300 },
    applied_at: new Date().toISOString(),
    open: { labels: 1, identity: 1 } as Record<string, number>,
    held: 1300,
    given: 40,
    waiting: 250,
    servers: [server],
  }
  let waiting = [label, titles]
  const calls: { call: string; body?: unknown }[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const url = new URL(input.url)
      const call = `${input.method} ${url.pathname}`
      const body = input.method === 'GET' ? undefined : await input.json().catch(() => undefined)
      calls.push({ call, body })
      if (call === 'PUT /api/metadata/rules') {
        if (body.start === 'keep') state.start = 'keep'
        if (body.friends) {
          state.friends = { ...state.friends, ...body.friends }
          state.start = 'custom'
        }
        return json(state)
      }
      if (call === 'PUT /api/metadata/servers/7') {
        state.servers = [{ ...server, take: body.take, stopped_at: null, problem: null }]
        return json(state.servers[0])
      }
      if (call === 'GET /api/metadata/suggestions') {
        const items = waiting.filter((s) => s.field === url.searchParams.get('field'))
        return json({ total: items.length, items })
      }
      if (call === 'POST /api/metadata/suggestions/decide') {
        waiting = waiting.filter((s) => !(body.ids ?? []).includes(s.id) && s.field !== body.field)
        state.open = Object.fromEntries(waiting.map((s) => [s.field, 1]))
        return json(state)
      }
      return json(state)
    }),
  )
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <MetadataSettingsPage />
      </MemoryRouter>
    </QueryClientProvider>,
  )
  return calls
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it('shows each field’s rule by source, and changes one', async () => {
  const calls = serve()
  expect(await screen.findByText('Starting point')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: /^Starting point/ })).toHaveTextContent('Add to my tags, don’t change them')
  expect(screen.getByRole('button', { name: 'Genres: this server’s lookups' })).toHaveTextContent('Fill blanks')
  expect(screen.getByRole('button', { name: 'Genres: paired servers' })).toHaveTextContent('Suggest')
  expect(screen.getByRole('button', { name: 'Titles: this server’s lookups' })).toHaveTextContent('Never')
  expect(screen.getByText(/1,300 releases asked about on MusicBrainz, 250 to go/)).toBeInTheDocument()
  expect(screen.getByText('412')).toBeInTheDocument()
  expect(screen.getByText(/Your music files aren’t changed/)).toBeInTheDocument()

  // Titles can only ever be suggested.
  fireEvent.click(screen.getByRole('button', { name: 'Titles: paired servers' }))
  expect(screen.getAllByRole('option').map((o) => o.textContent?.replace('✓', ''))).toEqual(['Never', 'Suggest'])
  fireEvent.keyDown(screen.getByRole('button', { name: 'Titles: paired servers' }), { key: 'Escape' })

  fireEvent.click(screen.getByRole('button', { name: 'Labels: paired servers' }))
  fireEvent.click(screen.getByRole('option', { name: 'Fill blanks' }))
  await waitFor(() => expect(screen.getByRole('button', { name: /^Starting point/ })).toHaveTextContent('My own choices'))
  expect(calls.find((c) => c.call === 'PUT /api/metadata/rules')?.body).toEqual({ friends: { labels: 'fill' } })
})

it('takes a paired server’s metadata only once it’s turned on', async () => {
  const calls = serve()
  expect(await screen.findByText('Its metadata isn’t taken.')).toBeInTheDocument()
  const toggle = screen.getByRole('switch', { name: 'Away' })
  expect(toggle).toHaveAttribute('aria-checked', 'false')
  fireEvent.click(toggle)
  await waitFor(() => expect(calls.find((c) => c.call === 'PUT /api/metadata/servers/7')?.body).toEqual({ take: true }))
})

it('says why a server was stopped, with what it said', async () => {
  serve({
    ...away,
    take: true,
    checked: 3,
    mismatches: 3,
    stopped_at: '2026-12-10T10:00:00Z',
    problem: '3 of the 3 answers checked weren’t what MusicBrainz says. Everything this server gave has been taken out.',
    evidence: [{ key: 'country/a74b1b7f-71a5-4011-9441-d0b5e4122711', said: { code: 'SE' }, found: { code: 'GB' }, pack: 'f'.repeat(64) }],
  })
  expect(await screen.findByText(/3 of the 3 answers checked/)).toBeInTheDocument()
  expect(screen.getByText('Stopped')).toBeInTheDocument()
  expect(screen.getByRole('switch', { name: /Away/ })).toHaveAttribute('aria-checked', 'false')
  expect(screen.getByText('It said: {"code":"SE"}')).toBeInTheDocument()
  expect(screen.getByText('MusicBrainz says: {"code":"GB"}')).toBeInTheDocument()
})

it('lists suggestions a field at a time, to accept or refuse', async () => {
  const calls = serve()
  // Labels first: what it is now, what's offered, and who by.
  expect(await screen.findByText('Radiohead · OK Computer')).toBeInTheDocument()
  expect(screen.getByText('Suggested by Away')).toBeInTheDocument()
  expect(screen.getByText('Parlophone')).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Accept: Radiohead · OK Computer, Labels' }))
  await waitFor(() =>
    expect(calls.find((c) => c.call === 'POST /api/metadata/suggestions/decide')?.body).toEqual({ accept: true, ids: [1] }),
  )

  // Then the titles: one suggestion for the whole album.
  expect(await screen.findByText('Suggested by MusicBrainz')).toBeInTheDocument()
  expect(screen.getByText('OK Computer OKNOTOK')).toBeInTheDocument()
  expect(screen.getByText('1.2 Paranoid Android (Remastered)')).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Refuse all' }))
  const dialog = await screen.findByRole('dialog')
  expect(within(dialog).getByText(/Refuse all 1 suggestions for titles/)).toBeInTheDocument()
  fireEvent.click(within(dialog).getByRole('button', { name: 'Refuse all' }))
  expect(await screen.findByText(/Nothing is waiting/)).toBeInTheDocument()
  expect(calls.some((c) => c.call === 'POST /api/metadata/suggestions/decide' && (c.body as { field?: string }).field === 'identity')).toBe(
    true,
  )
})
