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
    original_artists: all,
    countries: ['never', 'fill'],
    band_members: ['never', 'fill'],
    identity: ['never', 'suggest'],
  },
  friends: {
    genres: all,
    dates: all,
    labels: all,
    release_types: all,
    original_artists: all,
    countries: ['never', 'suggest', 'fill'],
    band_members: ['never', 'suggest', 'fill'],
    identity: ['never', 'suggest'],
  },
  network: {
    genres: ['never', 'suggest', 'fill'],
    dates: ['never', 'suggest', 'fill'],
    labels: ['never', 'suggest', 'fill'],
    release_types: ['never', 'suggest', 'fill'],
    original_artists: ['never'],
    countries: ['never'],
    band_members: ['never'],
    identity: ['never'],
  },
}
const fill = {
  genres: 'fill',
  dates: 'fill',
  labels: 'fill',
  release_types: 'fill',
  original_artists: 'fill',
  countries: 'fill',
  band_members: 'fill',
}
const suggest = Object.fromEntries(Object.keys(fill).map((name) => [name, 'suggest']))
const never = Object.fromEntries([...Object.keys(fill), 'identity'].map((name) => [name, 'never']))

const away = {
  peer_id: 7,
  name: 'Away',
  take: false,
  taken: 0,
  taken_at: null,
  checked: 0,
  mismatches: 0,
  stopped_at: null as string | null,
  kept_at: null as string | null,
  problem: null as string | null,
  answers: {
    release: { ok: 0, mismatch: 0, due: 0, unchecked: 0 },
    country: { ok: 0, mismatch: 0, due: 0, unchecked: 0 },
    members: { ok: 0, mismatch: 0, due: 0, unchecked: 0 },
  },
}

const label = {
  id: 1,
  kind: 'album',
  field: 'labels',
  change: 'adds',
  library_id: 1,
  item_key: 20,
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
  change: 'changes',
  value: { title: 'OK Computer OKNOTOK', tracks: [[1, 2, 'Paranoid Android (Remastered)']] },
  was: { title: 'OK Computer', tracks: [[1, 2, 'Paranoid Android']] },
  by: null,
}

const label2 = { ...label, id: 3, title: 'Dummy', artist: 'Portishead', value: { label: 'Go! Beat' } }
const day = {
  ...label,
  id: 4,
  field: 'dates',
  change: 'more',
  title: 'Dummy',
  artist: 'Portishead',
  value: { date: '1994-08-22' },
  was: { date: '1994' },
}

function serve(server = away, suggestions = [label, titles, label2, day]) {
  const state = {
    has_library: true,
    start: 'add',
    own: { ...fill, identity: 'never' } as Record<string, string>,
    friends: { ...suggest, identity: 'never' } as Record<string, string>,
    network: { ...never, genres: 'suggest', dates: 'suggest', labels: 'suggest', release_types: 'suggest' } as Record<string, string>,
    choices,
    applied: { labels: 412, release_types: 1300 },
    applied_at: new Date().toISOString(),
    open: { labels: 1, identity: 1 } as Record<string, number>,
    held: 1300,
    given: 40,
    waiting: 250,
    passed_days: 30,
    servers: [server],
  }
  let waiting = suggestions
  const calls: { call: string; body?: unknown }[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const url = new URL(input.url)
      const call = `${input.method} ${url.pathname}`
      const body = input.method === 'GET' ? undefined : await input.json().catch(() => undefined)
      calls.push({ call, body })
      if (call === 'GET /api/libraries') return json([])
      if (call === 'PUT /api/metadata/rules') {
        if (body.start === 'keep') state.start = 'keep'
        if (body.network) {
          state.network = { ...state.network, ...body.network }
          state.start = 'custom'
        }
        if (body.friends) {
          state.friends = { ...state.friends, ...body.friends }
          state.start = 'custom'
        }
        return json(state)
      }
      if (call === 'PUT /api/metadata/passed') {
        state.passed_days = body.days
        return json(state)
      }
      if (call === 'PUT /api/metadata/servers/7') {
        state.servers = [{ ...server, take: body.take, stopped_at: null, kept_at: null, problem: null }]
        return json(state.servers[0])
      }
      if (call === 'GET /api/metadata/servers/7/mismatches')
        return json({
          total: 3,
          items: [
            {
              key: 'release/22222222-2222-4222-8222-222222222222',
              kind: 'release',
              title: 'OK Computer',
              artist: 'Radiohead',
              said: {
                title: 'OK Computer',
                artist: 'Radiohead',
                type: 'Album',
                first_released: '1997-05-21',
                label: 'A Label of Its Own',
                genres: ['art rock'],
                tracks: [[1, 1, 'Airbag']],
              },
              found: {
                title: 'OK Computer',
                artist: 'Radiohead',
                type: 'Album',
                first_released: '1997-05-21',
                label: 'Parlophone',
                genres: ['art rock'],
                tracks: [[1, 1, 'Airbag']],
              },
              pack: 'f'.repeat(64),
              at: '2026-12-10T10:00:00Z',
            },
            {
              key: 'country/a74b1b7f-71a5-4011-9441-d0b5e4122711',
              kind: 'country',
              title: 'Radiohead',
              artist: null,
              said: { code: 'SE' },
              found: { code: 'GB' },
              pack: 'f'.repeat(64),
              at: '2026-12-10T10:00:00Z',
            },
          ],
        })
      if (call === 'POST /api/metadata/servers/7/check') {
        const due = (kind: { ok: number; mismatch: number; unchecked: number }) => ({ ...kind, due: kind.unchecked, unchecked: 0 })
        const now = state.servers[0].answers
        state.servers = [
          { ...state.servers[0], answers: { release: due(now.release), country: due(now.country), members: due(now.members) } },
        ]
        return json(state.servers[0])
      }
      if (call === 'POST /api/metadata/servers/7/decide') {
        state.servers = [{ ...state.servers[0], kept_at: body.keep ? '2026-12-10T11:00:00Z' : null }]
        return json(state.servers[0])
      }
      const within = (s: (typeof waiting)[number], q: { field?: string | null; change?: string | null; peer?: string | number | null }) =>
        (!q.field || s.field === q.field) &&
        (!q.change || s.change === q.change) &&
        (q.peer === null || q.peer === undefined || (s.by ? 7 : 0) === Number(q.peer))
      if (call === 'GET /api/metadata/suggestions/groups') {
        const keys = [...new Set(waiting.map((s) => `${s.change}|${s.field}|${s.by ? 7 : 0}`))]
        return json(
          keys.map((k) => {
            const [change, field, peer] = k.split('|')
            const items = waiting.filter((s) => within(s, { field, change, peer }))
            return { field, change, peer: Number(peer), by: items[0].by, count: items.length, examples: items.slice(0, 3) }
          }),
        )
      }
      if (call === 'GET /api/metadata/suggestions') {
        const q = url.searchParams
        const items = waiting.filter((s) => within(s, { field: q.get('field'), change: q.get('change'), peer: q.get('peer') }))
        return json({ total: items.length, items })
      }
      if (call === 'POST /api/metadata/suggestions/decide') {
        waiting = waiting.filter((s) => (body.ids ? !body.ids.includes(s.id) : !within(s, body)))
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
  // Whose track a cover is: paired servers pass that on too.
  expect(screen.getByRole('button', { name: 'Original artist: this server’s lookups' })).toHaveTextContent('Fill blanks')
  expect(screen.getByRole('button', { name: 'Original artist: paired servers' })).toBeInTheDocument()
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

  // humpback.network: only what an album's tags hold, and never "replace".
  expect(screen.queryByRole('button', { name: 'Titles: humpback.network' })).not.toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Countries: humpback.network' })).not.toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Labels: humpback.network' }))
  const lists = screen.getAllByRole('listbox').map((list) => within(list).getAllByRole('option'))
  const mine = lists.find((options) => options.length === 3)!
  expect(mine.map((o) => o.textContent?.replace('✓', ''))).toEqual(['Never', 'Suggest', 'Fill blanks'])
  fireEvent.click(mine[2])
  await waitFor(() =>
    expect(calls.filter((c) => c.call === 'PUT /api/metadata/rules').at(-1)?.body).toEqual({ network: { labels: 'fill' } }),
  )
})

it('takes a paired server’s metadata only once it’s turned on', async () => {
  const calls = serve()
  expect(await screen.findByText('Not requesting metadata.')).toBeInTheDocument()
  const toggle = screen.getByRole('switch', { name: 'Away' })
  expect(toggle).toHaveAttribute('aria-checked', 'false')
  fireEvent.click(toggle)
  await waitFor(() => expect(calls.find((c) => c.call === 'PUT /api/metadata/servers/7')?.body).toEqual({ take: true }))
})

const stoppedAway = {
  ...away,
  take: true,
  taken: 4012,
  checked: 12,
  mismatches: 3,
  stopped_at: '2026-12-10T10:00:00Z',
  problem: '3 of the 12 answers checked weren’t what MusicBrainz says. Nothing more is taken from this server.',
  answers: {
    release: { ok: 8, mismatch: 2, due: 0, unchecked: 3000 },
    country: { ok: 1, mismatch: 1, due: 0, unchecked: 900 },
    members: { ok: 0, mismatch: 0, due: 0, unchecked: 100 },
  },
}

it('lets a stopped server’s answers be checked, looked at, and kept or removed', async () => {
  const calls = serve(stoppedAway, [])
  expect(await screen.findByText(/3 of the 12 answers checked/)).toBeInTheDocument()
  expect(screen.getByText('Stopped')).toBeInTheDocument()
  expect(screen.getByRole('switch', { name: /Away/ })).toHaveAttribute('aria-checked', 'false')
  // Nothing was removed: it's all still there, counted by how it checked out.
  expect(screen.getByText(/What was shared is still in use/)).toBeInTheDocument()
  expect(screen.getByText('4,012')).toBeInTheDocument()
  expect(screen.getByText('4,000')).toBeInTheDocument()
  expect(screen.getByText(/about 133 minutes|about 2 hours/)).toBeInTheDocument()

  // What didn't match, in words: what it said beside what MusicBrainz says.
  fireEvent.click(screen.getByRole('button', { name: 'Show what didn’t match (3)' }))
  expect(await screen.findByText('Radiohead · OK Computer')).toBeInTheDocument()
  const row = screen.getByText('A Label of Its Own').closest('tr')!
  expect(within(row).getByText('Label')).toBeInTheDocument()
  expect(within(row).getByText('Parlophone')).toBeInTheDocument()
  expect(screen.getByText('Sweden')).toBeInTheDocument()
  expect(screen.getByText('United Kingdom')).toBeInTheDocument()
  expect(screen.queryByText(/"code"/)).not.toBeInTheDocument()

  // The rest is checked by the server, not by eye.
  fireEvent.click(screen.getByRole('button', { name: 'Check the rest against MusicBrainz' }))
  expect(await screen.findByRole('progressbar', { name: 'Checking Away’s answers' })).toBeInTheDocument()
  expect(screen.getByText(/4,000 waiting to be checked against MusicBrainz/)).toBeInTheDocument()
  expect(calls.some((c) => c.call === 'POST /api/metadata/servers/7/check')).toBe(true)

  fireEvent.click(screen.getByRole('button', { name: 'Keep what’s there' }))
  expect(await screen.findByText('Stopped · kept')).toBeInTheDocument()
  expect(calls.find((c) => c.call === 'POST /api/metadata/servers/7/decide')?.body).toEqual({ keep: true })
  expect(screen.queryByRole('button', { name: 'Keep what’s there' })).not.toBeInTheDocument()

  fireEvent.click(screen.getByRole('button', { name: 'Remove everything shared' }))
  const dialog = await screen.findByRole('dialog')
  expect(within(dialog).getByText(/4,012 answers are removed/)).toBeInTheDocument()
  fireEvent.click(within(dialog).getByRole('button', { name: 'Remove it all' }))
  await waitFor(() => expect(calls.filter((c) => c.call === 'POST /api/metadata/servers/7/decide').at(-1)?.body).toEqual({ keep: false }))
})

it('groups suggestions by how much they ask, and decides a group as one', async () => {
  const calls = serve()
  // Counted first, and what only fills in a blank can all be accepted at once.
  expect(await screen.findByText(/fill in a blank, 1 add detail, 1 would change something of yours/)).toBeInTheDocument()
  const blanks = screen.getByRole('region', { name: 'Fills in a blank' })
  expect(within(blanks).getByText('Labels')).toBeInTheDocument()
  expect(within(blanks).getByText('Away')).toBeInTheDocument()
  expect(within(blanks).getByText('Radiohead · OK Computer')).toBeInTheDocument()
  expect(within(blanks).getByText('Parlophone')).toBeInTheDocument()
  expect(within(blanks).getByText('Portishead · Dummy')).toBeInTheDocument()
  // What adds detail shows what's there beside what's offered.
  const detail = screen.getByRole('region', { name: 'Adds detail' })
  expect(within(detail).getByText('1994')).toBeInTheDocument()
  expect(within(detail).getByText('1994-08-22')).toBeInTheDocument()
  // Titles would change something: one suggestion for the whole album.
  const changes = screen.getByRole('region', { name: 'Changes what’s there' })
  expect(within(changes).getByText('MusicBrainz')).toBeInTheDocument()
  expect(within(changes).getByText('OK Computer OKNOTOK · 1.2 Paranoid Android (Remastered)')).toBeInTheDocument()

  fireEvent.click(screen.getByRole('button', { name: 'Accept all 2 that fill in a blank' }))
  const dialog = await screen.findByRole('dialog')
  expect(within(dialog).getByText(/nothing of yours changes/)).toBeInTheDocument()
  fireEvent.click(within(dialog).getByRole('button', { name: 'Accept them' }))
  await waitFor(() => expect(screen.queryByRole('region', { name: 'Fills in a blank' })).not.toBeInTheDocument())
  expect(calls.find((c) => c.call === 'POST /api/metadata/suggestions/decide')?.body).toEqual({ accept: true, change: 'adds' })

  // A single one is decided without asking twice.
  fireEvent.click(screen.getByRole('button', { name: 'Refuse all: Titles from MusicBrainz' }))
  await waitFor(() => expect(screen.queryByRole('region', { name: 'Changes what’s there' })).not.toBeInTheDocument())
  expect(calls.filter((c) => c.call === 'POST /api/metadata/suggestions/decide').at(-1)?.body).toEqual({
    accept: false,
    field: 'identity',
    change: 'changes',
    peer: 0,
  })
})

it('lets a group be looked through and decided one by one', async () => {
  const calls = serve()
  fireEvent.click(await screen.findByRole('button', { name: 'Review one by one: Labels from Away' }))
  fireEvent.click(await screen.findByRole('button', { name: 'Decline: Portishead · Dummy, Labels' }))
  await waitFor(() =>
    expect(calls.find((c) => c.call === 'POST /api/metadata/suggestions/decide')?.body).toEqual({ accept: false, ids: [3] }),
  )
  const blanks = screen.getByRole('region', { name: 'Fills in a blank' })
  await waitFor(() => expect(within(blanks).queryByText('Portishead · Dummy')).not.toBeInTheDocument())
  expect(within(blanks).getByText('Radiohead · OK Computer')).toBeInTheDocument()
})

it('says so when nothing is waiting', async () => {
  serve(away, [])
  expect(await screen.findByText(/Nothing waiting/)).toBeInTheDocument()
})

it('sets how long a paired server must have had what it passes on', async () => {
  const calls = serve()
  const days = await screen.findByRole('spinbutton', { name: 'Days a paired server must have had data before passing it on' })
  expect(days).toHaveValue(30)
  expect(screen.getByText(/still signed by the server that looked it up/)).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Increase Days a paired server must have had data before passing it on' }))
  await waitFor(() => expect(calls.find((c) => c.call === 'PUT /api/metadata/passed')?.body).toEqual({ days: 31 }))
  await waitFor(() => expect(days).toHaveValue(31))
})
