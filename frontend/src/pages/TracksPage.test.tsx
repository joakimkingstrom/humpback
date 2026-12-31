import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

const json = (d: unknown, status = 200) => new Response(JSON.stringify(d), { status, headers: { 'content-type': 'application/json' } })
const track = (i: number, title: string) => ({
  item_key: 300 + i,
  title,
  artist: 'Massive Attack',
  artist_item_key: 100,
  album_title: 'Mezzanine',
  album_item_key: 200,
  album_thumb: null,
  year: 1998,
  disc: 1,
  number: i + 1,
  duration_ms: 379_000,
  plays: i,
  last_played: null,
  user_rating: null,
  added_at: null,
  popularity: 1200,
  genres: ['Trip Hop'],
  format: 'flac',
  size: 40_000_000,
  lyrics: null,
  versions: 1,
  recent_plays: i * 4,
})
const rows = [track(0, 'Angel'), { ...track(1, 'Risingson'), versions: 3 }, track(2, 'Teardrop')]
const versionsOf = [
  { ...track(1, 'Risingson'), versions: 1 },
  { ...track(5, 'Risingson (Live)'), album_title: 'Live at Glastonbury', year: 2008, versions: 1 },
  { ...track(6, 'Risingson (Underdog Remix)'), album_title: 'Singles', year: 1998, versions: 1 },
]
let prefs: Record<string, unknown>
let asked: URL[]
let valuesAsked: URL[]
let saved: Record<string, unknown>[]
let hold: Promise<void> | null = null
let queued: { kind?: string; shuffle?: boolean; tracks?: { covers?: string } }[]
let total: number
let every: number

beforeEach(() => {
  vi.resetModules()
  localStorage.clear()
  prefs = {}
  asked = []
  valuesAsked = []
  saved = []
  queued = []
  hold = null
  total = 3
  every = 3
  sessionStorage.clear()
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const url = new URL(input.url)
      if (url.pathname === '/api/libraries')
        return json([
          {
            id: 1,
            machine_identifier: 'x',
            name: 'Home',
            is_owner: true,
            approved: true,
            connection_kind: 'local',
            kind: 'own',
            music_section_keys: ['3'],
            last_connected_at: null,
          },
        ])
      if (url.pathname === '/api/libraries/1/sync') return json({ active: null, last: { status: 'succeeded' }, counts: {} })
      if (url.pathname === '/api/auth/me') return json({ id: 1, username: 'me', preferences: prefs })
      if (url.pathname === '/api/auth/me/preferences') {
        const body = await input.json()
        saved.push(body)
        prefs = { ...prefs, ...body }
        return json({ id: 1, username: 'me', preferences: prefs })
      }
      if (url.pathname === '/api/libraries/1/library/tags')
        return json(url.searchParams.get('kind') === 'genre' ? [{ id: 7, kind: 'genre', name: 'Trip Hop', count: 3 }] : [])
      if (url.pathname === '/api/libraries/1/library/tracks/values') {
        valuesAsked.push(url)
        const keys = url.searchParams.get('column') === 'key'
        return json({
          values: [
            { value: '', label: 'Not known' },
            keys ? { value: 'C major', label: 'C major' } : { value: 'Folk, World, & Country---Folk', label: 'Folk' },
            keys ? { value: 'A minor', label: 'A minor' } : { value: 'Electronic---Trip Hop', label: 'Trip Hop' },
          ],
          more: false,
        })
      }
      if (url.pathname === '/api/libraries/1/library/tracks' && hold) await hold
      if (url.pathname === '/api/libraries/1/library/tracks' && url.searchParams.get('versions_of'))
        return json({ items: versionsOf, total: 3, offset: 0, limit: 200, formats: [] })
      if (url.pathname === '/api/libraries/1/library/tracks') {
        asked.push(url)
        const offset = Number(url.searchParams.get('offset'))
        return json({ items: offset ? [] : rows, total, every, offset, limit: 100, formats: offset ? [] : ['flac', 'mp3'] })
      }
      if (url.pathname === '/api/libraries/1/player/queues' && input.method === 'POST') {
        queued.push(await input.json())
        return json({ queue_id: 9, version: 1, selected_item_id: 1, total: 0, shuffled: false, items: [] })
      }
      return json({ detail: 'no' }, 404)
    }),
  )
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

async function show(at = '/play/tracks') {
  const { TracksPage } = await import('./TracksPage')
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[at]}>
        <TracksPage />
      </MemoryRouter>
    </QueryClientProvider>,
  )
  return screen.findByRole('table', { name: 'Tracks' })
}
const last = () => asked.at(-1)!.searchParams
type View = { sort: string; desc: boolean; columns: { id: string; width: number }[] }
const savedView = () => (saved.at(-1)?.tracks_view ?? { sort: '', desc: false, columns: [] }) as View

it('lists every track in the standard columns, sorted by artist', async () => {
  const table = await show()
  expect(await within(table).findByText('Teardrop')).toBeTruthy()
  expect(screen.getByText('3 tracks')).toBeTruthy()
  const heads = within(table)
    .getAllByRole('columnheader')
    .map((h) => h.textContent)
  expect(heads).toEqual(['#', 'Title', 'Artist', 'Album', 'Year', 'Length', 'Scrobbles', 'Rating', ''])
  expect(within(table).getByRole('columnheader', { name: /Artist/ })).toHaveAttribute('aria-sort', 'ascending')
  expect(last().get('sort')).toBe('artist')
  expect(last().get('desc')).toBe('false')
  expect(within(table).getAllByRole('row')).toHaveLength(4) // (the header, and the three)
})

it('sorts by a column (most first for counts), and keeps it on the account', async () => {
  const table = await show()
  await within(table).findByText('Angel')
  fireEvent.click(within(table).getByRole('button', { name: 'Scrobbles' }))
  await waitFor(() => expect(last().get('sort')).toBe('plays'))
  expect(last().get('desc')).toBe('true')
  await waitFor(() => expect(saved.at(-1)?.tracks_view).toMatchObject({ sort: 'plays', desc: true }))
  // Again: the other way.
  fireEvent.click(within(table).getByRole('button', { name: 'Scrobbles' }))
  await waitFor(() => expect(last().get('desc')).toBe('false'))
})

it('adds, moves and removes columns, and drags their widths', async () => {
  const table = await show()
  await within(table).findByText('Angel')
  fireEvent.click(screen.getByRole('button', { name: 'Columns' }))
  const menu = screen.getByRole('group', { name: 'Columns' })
  expect(within(menu).getByRole('checkbox', { name: 'Title' })).toBeDisabled()
  fireEvent.click(within(menu).getByRole('checkbox', { name: 'Genre' }))
  expect(within(table).getByRole('columnheader', { name: /^Genre/ })).toBeTruthy()
  expect(within(table).getAllByText('Trip Hop')).toHaveLength(3)
  fireEvent.click(within(menu).getByRole('checkbox', { name: 'Scrobbles' }))
  expect(within(table).queryByRole('columnheader', { name: /Scrobbles/ })).toBeNull()
  fireEvent.keyDown(within(menu).getByRole('button', { name: /^Move Genre/ }), { key: 'ArrowUp' })
  await waitFor(() =>
    expect(savedView().columns.map((c) => c.id)).toEqual(['title', 'artist', 'album', 'year', 'length', 'genre', 'rating']),
  )

  // A column's edge: the arrow keys (or a drag) widen it; a double-click puts it back.
  const edge = within(table).getByRole('separator', { name: 'Album’s width' })
  fireEvent.keyDown(edge, { key: 'ArrowRight' })
  await waitFor(() => expect(savedView().columns.find((c) => c.id === 'album')?.width).toBe(236))
  fireEvent.doubleClick(edge)
  await waitFor(() => expect(savedView().columns.find((c) => c.id === 'album')?.width).toBe(220))

  fireEvent.click(within(menu).getByRole('button', { name: 'Back to the standard columns' }))
  expect(within(table).getByRole('columnheader', { name: /Scrobbles/ })).toBeTruthy()
})

it('filters, searches, and plays from a track', async () => {
  const table = await show('/play/tracks?played=no')
  await within(table).findByText('Angel')
  expect(last().get('played')).toBe('no')
  expect(screen.getByRole('button', { name: 'Played' })).toHaveTextContent('Never played')

  fireEvent.click(screen.getByRole('button', { name: 'Decade' }))
  fireEvent.click(screen.getByRole('option', { name: '1990s' }))
  await waitFor(() => expect([last().get('year_from'), last().get('year_to')]).toEqual(['1990', '1999']))
  fireEvent.click(screen.getByRole('button', { name: 'Genre, style, or mood' }))
  fireEvent.click(await screen.findByRole('option', { name: 'Trip Hop' }))
  await waitFor(() => expect(last().getAll('tag')).toEqual(['7']))
  expect(screen.getByRole('button', { name: 'Not Trip Hop' })).toBeTruthy()
  fireEvent.change(screen.getByRole('searchbox', { name: 'Search tracks, artists, or albums' }), { target: { value: 'tear' } })
  await waitFor(() => expect(last().get('q')).toBe('tear'))

  fireEvent.click(screen.getByRole('button', { name: 'Lyrics' }))
  fireEvent.click(screen.getByRole('option', { name: 'Synced lyrics' }))
  await waitFor(() => expect(last().get('lyrics')).toBe('synced'))
  fireEvent.click(screen.getByRole('button', { name: 'Covers' }))
  fireEvent.click(screen.getByRole('option', { name: 'Originals of your covers' }))
  await waitFor(() => expect(last().get('covers')).toBe('originals'))
  // Play and Shuffle play every track the filters let through (the server makes the queue).
  fireEvent.click(screen.getByRole('button', { name: 'Play these tracks' }))
  await waitFor(() => expect(queued.at(-1)).toMatchObject({ kind: 'tracks', tracks: { lyrics: 'synced', covers: 'originals' } }))
  expect(queued.at(-1)?.shuffle).toBe(false)

  fireEvent.click(screen.getByRole('button', { name: 'Clear' }))
  await waitFor(() => expect([...last().keys()].sort()).toEqual(['desc', 'limit', 'offset', 'sort']))

  fireEvent.click(within(table).getByRole('button', { name: 'Play Risingson' }))
  // A track plays the whole list from there, not only the rows loaded.
  await waitFor(() => expect(queued.at(-1)).toMatchObject({ kind: 'tracks', tracks: { versions: 'one', then: [] }, start_item_key: 301 }))
  expect(queued.at(-1)?.tracks?.covers).toBeUndefined()
  fireEvent.click(screen.getByRole('button', { name: 'Shuffle all tracks' }))
  await waitFor(() => expect(queued.at(-1)).toMatchObject({ kind: 'tracks', shuffle: true }))
})

it('keeps a filter chosen while the search is still waiting to apply', async () => {
  const table = await show()
  await within(table).findByText('Angel')
  // (The search waits a moment after typing; a filter chosen meanwhile stays.)
  fireEvent.change(screen.getByRole('searchbox', { name: 'Search tracks, artists, or albums' }), { target: { value: 'tear' } })
  fireEvent.click(screen.getByRole('button', { name: 'Lyrics' }))
  fireEvent.click(screen.getByRole('option', { name: 'Synced lyrics' }))
  await waitFor(() => expect(last().get('q')).toBe('tear'))
  expect(last().get('lyrics')).toBe('synced')
})

it('lists each song once, and opens one to show its versions under it', async () => {
  const table = await show()
  await within(table).findByText('Angel')
  expect(within(table).queryByText('Risingson (Live)')).toBeNull()
  fireEvent.click(within(table).getByRole('button', { name: 'Show the 3 versions of Risingson' }))
  expect(await within(table).findByText('Risingson (Live)')).toBeTruthy()
  expect(within(table).getByText('Risingson (Underdog Remix)')).toBeTruthy()
  // Under it, before the next song; the list's numbers carry on.
  const order = within(table)
    .getAllByRole('row')
    .map((r) => r.textContent ?? '')
  const at = (t: string) => order.findIndex((x) => x.includes(t))
  expect(at('Risingson')).toBeLessThan(at('Risingson (Live)'))
  expect(at('Risingson (Underdog Remix)')).toBeLessThan(at('Teardrop'))
  expect(order[at('Teardrop')]).toContain('3')
  // A version plays on its own.
  fireEvent.doubleClick(within(table).getByText('Risingson (Live)'))
  await waitFor(() => expect(queued.at(-1)).toMatchObject({ kind: 'songs', item_keys: [305], start_item_key: 305 }))
  fireEvent.click(within(table).getByRole('button', { name: 'Hide the versions of Risingson' }))
  await waitFor(() => expect(within(table).queryByText('Risingson (Live)')).toBeNull())
})

it('moves a column by dragging its header', async () => {
  const table = await show()
  await within(table).findByText('Angel')
  // Laid out side by side, 100 px each (jsdom lays nothing out).
  const headers = () => [...table.querySelectorAll<HTMLElement>('[data-col]')]
  headers().forEach(
    (el, i) =>
      (el.getBoundingClientRect = () => ({
        left: i * 100,
        right: i * 100 + 100,
        width: 100,
        top: 0,
        bottom: 36,
        height: 36,
        x: i * 100,
        y: 0,
        toJSON: () => ({}),
      })),
  )
  const year = within(table).getByRole('columnheader', { name: /^Year/ })
  expect(headers().map((h) => h.dataset.col)).toEqual(['title', 'artist', 'album', 'year', 'length', 'plays', 'rating'])
  // Year (the fourth) dragged to before Artist (the second).
  fireEvent.pointerDown(year, { button: 0, clientX: 350, clientY: 10 })
  fireEvent.pointerMove(window, { clientX: 300, clientY: 10 })
  fireEvent.pointerMove(window, { clientX: 120, clientY: 10 })
  fireEvent.pointerUp(window, { clientX: 120, clientY: 10 })
  await waitFor(() =>
    expect(savedView().columns.map((c) => c.id)).toEqual(['title', 'year', 'artist', 'album', 'length', 'plays', 'rating']),
  )
})

it('shows it loading: over the list as a new sort comes, and on a song as its versions come', async () => {
  const table = await show()
  await within(table).findByText('Angel')
  let release = () => undefined as void
  hold = new Promise<void>((ok) => (release = ok))
  fireEvent.click(within(table).getByRole('button', { name: 'Scrobbles' }))
  expect(await within(table).findByRole('status', { name: 'Loading' })).toBeTruthy()
  expect(within(table).getByText('Angel')).toBeTruthy() // (the list as it was, meanwhile)
  release()
  await waitFor(() => expect(within(table).queryByRole('status', { name: 'Loading' })).toBeNull())
  hold = new Promise<void>((ok) => (release = ok))
  const open = within(table).getByRole('button', { name: 'Show the 3 versions of Risingson' })
  fireEvent.click(open)
  expect(await within(open).findByRole('status', { name: 'Loading' })).toBeTruthy()
  release()
  await waitFor(() => expect(within(table).queryByRole('status', { name: 'Loading' })).toBeNull())
})

it('opens with the filters last used (kept in the browser)', async () => {
  localStorage.setItem('humpback-tracks-filters', 'played=no&format=flac')
  await show()
  await waitFor(() => expect(last().get('played')).toBe('no'))
  expect(last().get('format')).toBe('flac')
})

it('sorts as the address asks (On repeat: plays in the last 30 days), for this visit only', async () => {
  localStorage.setItem('humpback-tracks-filters', 'played=yes')
  const table = await show('/play/tracks?sort=recent')
  await within(table).findByText('Teardrop')
  // Sorted by it, most first, with its column there (it isn't one of the standard ones), and
  // without the filters last used.
  expect(last().get('sort')).toBe('recent')
  expect(last().get('desc')).toBe('true')
  expect(last().get('played')).toBeNull()
  const head = within(table).getByRole('columnheader', { name: /Last 30 days/ })
  expect(head).toHaveAttribute('aria-sort', 'descending')
  expect(within(table).getByText('8')).toBeTruthy() // (Teardrop's)
  // Nothing was saved by looking, and the filters kept for next time are as they were.
  expect(saved).toEqual([])
  expect(localStorage.getItem('humpback-tracks-filters')).toBe('played=yes')
  // Sorted another way by hand: that's kept, as always.
  fireEvent.click(within(table).getByRole('button', { name: 'Scrobbles' }))
  await waitFor(() => expect(last().get('sort')).toBe('plays'))
  await waitFor(() => expect(saved.at(-1)?.tracks_view).toMatchObject({ sort: 'plays', desc: true }))
})

it('sorts further by a shift-clicked column, each its own way', async () => {
  const table = await show()
  await within(table).findByText('Angel')
  fireEvent.click(within(table).getByRole('button', { name: 'Year' }))
  await waitFor(() => expect(last().get('sort')).toBe('year'))
  expect(last().getAll('then')).toEqual([])
  // Then by plays (most first, as counts go), then by title.
  fireEvent.click(within(table).getByRole('button', { name: 'Scrobbles' }), { shiftKey: true })
  await waitFor(() => expect(last().getAll('then')).toEqual(['plays:desc']))
  expect(last().get('sort')).toBe('year')
  fireEvent.click(within(table).getByRole('button', { name: 'Title' }), { shiftKey: true })
  await waitFor(() => expect(last().getAll('then')).toEqual(['plays:desc', 'title']))
  // Numbered in the header; a further sort shift-clicked again turns round.
  expect(within(table).getByRole('button', { name: 'Scrobbles, sorted second, descending' })).toHaveTextContent('2')
  fireEvent.click(within(table).getByRole('button', { name: /^Scrobbles, sorted second/ }), { shiftKey: true })
  await waitFor(() => expect(last().getAll('then')).toEqual(['plays', 'title']))
  // A fourth: the last one makes way.
  fireEvent.click(within(table).getByRole('button', { name: 'Length' }), { shiftKey: true })
  await waitFor(() => expect(last().getAll('then')).toEqual(['plays', 'length']))
  await waitFor(() =>
    expect(saved.at(-1)?.tracks_view).toMatchObject({
      sort: 'year',
      then: [
        { sort: 'plays', desc: false },
        { sort: 'length', desc: false },
      ],
    }),
  )
  // A plain click: sorted by that alone (as it was at first: from what was fetched then).
  fireEvent.click(within(table).getByRole('button', { name: 'Artist' }))
  await waitFor(() => expect(saved.at(-1)?.tracks_view).toMatchObject({ sort: 'artist', desc: false, then: [] }))
  expect(within(table).queryByRole('button', { name: /sorted second/ })).toBeNull()
})

it('says why the count isn’t the library’s, and widens the numbers for a long list', async () => {
  total = 12_345
  every = 15_000
  const table = await show()
  await within(table).findByText('Angel')
  const count = screen.getByText(/12,345 tracks/)
  fireEvent.focus(count)
  expect(await screen.findByRole('tooltip')).toHaveTextContent('Each track is listed once')
  expect(screen.getByRole('tooltip')).toHaveTextContent('15,000 tracks')
  // Five digits: the play column a digit wider.
  const header = within(table).getAllByRole('row')[0]
  expect(header.style.gridTemplateColumns.startsWith('60px ')).toBe(true)
})

it('comes back to where it was in the list', async () => {
  total = 3_000
  let table = await show()
  await within(table).findByText('Angel')
  table.scrollTop = 4_400
  fireEvent.scroll(table)
  cleanup()
  table = await show()
  // (Angel, at the top, isn't drawn there.)
  await waitFor(() => expect(table.scrollTop).toBe(4_400))
  expect(within(table).queryByText('Angel')).toBeNull()
  // Another sort: back at the top.
  fireEvent.click(within(table).getByRole('button', { name: 'Year' }))
  await waitFor(() => expect(last().get('sort')).toBe('year'))
  await waitFor(() => expect(table.scrollTop).toBe(0))
})

it('shows what tracks sound like, and filters a column by its values, as a spreadsheet does', async () => {
  rows[0] = { ...rows[0], key: 'C major', tempo: 75, sounds_like: ['Folk', 'Pop Rock'] } as (typeof rows)[0]
  prefs = {
    tracks_view: {
      sort: 'artist',
      desc: false,
      then: [],
      columns: [
        { id: 'title', width: 300 },
        { id: 'key', width: 104 },
        { id: 'tempo', width: 96 },
        { id: 'sounds', width: 180 },
      ],
    },
  }
  try {
    const table = await show()
    expect(await within(table).findByText('C major')).toBeTruthy()
    expect(within(table).getByText('75 BPM')).toBeTruthy()
    expect(within(table).getByText('Folk, Pop Rock')).toBeTruthy()

    // Its filter button: the values, each ticked; untick one to leave it out.
    fireEvent.click(within(table).getByRole('button', { name: 'Filter by sounds like' }))
    const menu = await screen.findByRole('dialog', { name: 'Sounds like: sort and filter' })
    expect(await within(menu).findByRole('checkbox', { name: 'Folk' })).toHaveAttribute('aria-checked', 'true')
    expect(valuesAsked.at(-1)!.searchParams.get('column')).toBe('sounds')
    fireEvent.click(within(menu).getByRole('checkbox', { name: 'Folk' }))
    expect(within(menu).getByRole('checkbox', { name: 'Select all' })).toHaveAttribute('aria-checked', 'mixed')
    fireEvent.click(within(menu).getByRole('button', { name: 'Filter' }))
    await waitFor(() => expect(last().getAll('cf')).toEqual(['sounds:not:Folk, World, & Country---Folk']))
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(screen.getByText('Sounds like: not Folk')).toBeTruthy()
    expect(within(table).getByRole('button', { name: 'Sounds like: filtered. Change the filter' })).toBeTruthy()

    // A right-click on a header: none ticked but those wanted.
    fireEvent.contextMenu(within(table).getByRole('columnheader', { name: /^Key/ }))
    const keys = await screen.findByRole('dialog', { name: 'Key: sort and filter' })
    // (Its values among the tracks every other filter lets through.)
    await waitFor(() => expect(valuesAsked.at(-1)!.searchParams.getAll('cf')).toEqual(['sounds:not:Folk, World, & Country---Folk']))
    fireEvent.click(await within(keys).findByRole('checkbox', { name: 'Select all' }))
    expect(within(keys).getByRole('button', { name: 'Filter' })).toBeDisabled()
    fireEvent.click(within(keys).getByRole('checkbox', { name: 'C major' }))
    fireEvent.click(within(keys).getByRole('button', { name: 'Filter' }))
    await waitFor(() => expect(last().getAll('cf')).toEqual(['sounds:not:Folk, World, & Country---Folk', 'key:only:C major']))

    // The tempo by a range; and sorted from the menu.
    fireEvent.click(within(table).getByRole('button', { name: 'Filter by tempo' }))
    const tempo = await screen.findByRole('dialog', { name: 'Tempo: sort and filter' })
    fireEvent.change(within(tempo).getByRole('textbox', { name: 'Tempo from (BPM)' }), { target: { value: '90' } })
    fireEvent.click(within(tempo).getByRole('button', { name: 'Filter' }))
    await waitFor(() => expect(last().getAll('cf')).toContain('tempo:from:90'))
    expect(screen.getByText('Tempo: 90 BPM or more')).toBeTruthy()
    fireEvent.contextMenu(within(table).getByRole('columnheader', { name: /^Tempo/ }))
    fireEvent.click(await screen.findByRole('button', { name: 'Sort descending' }))
    await waitFor(() => expect([last().get('sort'), last().get('desc')]).toEqual(['tempo', 'true']))

    // A chip clears its column's filter.
    fireEvent.click(screen.getByRole('button', { name: 'Clear the filter: Sounds like: not Folk' }))
    await waitFor(() => expect(last().getAll('cf')).toEqual(['key:only:C major', 'tempo:from:90']))
  } finally {
    rows[0] = track(0, 'Angel')
  }
})

it('shows where each track’s artist is from', async () => {
  rows[0] = { ...rows[0], country: 'SE' } as (typeof rows)[0]
  prefs = {
    tracks_view: {
      sort: 'artist',
      desc: false,
      then: [],
      columns: [
        { id: 'title', width: 300 },
        { id: 'country', width: 160 },
      ],
    },
  }
  try {
    const table = await show()
    expect(await within(table).findByText(new Intl.DisplayNames(undefined, { type: 'region' }).of('SE')!)).toBeTruthy()
    expect(within(table).getByRole('columnheader', { name: /Country/ })).toBeTruthy()
  } finally {
    rows[0] = track(0, 'Angel')
  }
})

it('widens the columns still as narrow as they once started, and leaves chosen widths alone', async () => {
  prefs = {
    tracks_view: {
      sort: 'artist',
      desc: false,
      then: [],
      columns: [
        { id: 'title', width: 300 },
        { id: 'year', width: 72 },
        { id: 'length', width: 80 },
        { id: 'plays', width: 88 },
      ],
    },
  }
  const table = await show()
  await within(table).findByText('Angel')
  fireEvent.click(within(table).getByRole('button', { name: 'Scrobbles' }))
  await waitFor(() => expect(savedView().columns.map((c) => c.width)).toEqual([300, 88, 80, 112]))
})

it('shows whose album each track is on beside who it’s by', async () => {
  rows[0] = { ...rows[0], artist: 'Aerial Ruin', album_artist: 'Panopticon' } as (typeof rows)[0]
  try {
    const table = await show()
    await within(table).findByText('Aerial Ruin')
    // (Hidden until it's chosen.)
    expect(within(table).queryByText('Panopticon')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Columns' }))
    fireEvent.click(within(screen.getByRole('group', { name: 'Columns' })).getByRole('checkbox', { name: 'Album artist' }))
    expect(within(table).getByRole('link', { name: 'Panopticon' }).getAttribute('href')).toBe('/library/artists/100')
    fireEvent.click(within(table).getByRole('button', { name: 'Album artist' }))
    await waitFor(() => expect(last().get('sort')).toBe('album_artist'))
  } finally {
    rows[0] = track(0, 'Angel')
  }
})
