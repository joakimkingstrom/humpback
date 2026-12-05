import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { PlayHomePage } from './PlayHome'

const json = (d: unknown, status = 200) => new Response(JSON.stringify(d), { status, headers: { 'content-type': 'application/json' } })
let prefs: Record<string, unknown>
let saved: Record<string, unknown>[]
const albums = Array.from({ length: 8 }, (_, i) => ({ rating_key: 200 + i, title: `Album ${i}`, subtitle: 'Massive Attack', thumb: null }))

beforeEach(() => {
  prefs = { play_home: ['added', 'yearago'], play_home_sizes: { added: 's' } }
  saved = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const url = new URL(input.url)
      if (url.pathname === '/api/servers')
        return json([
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
        ])
      if (url.pathname === '/api/auth/me') return json({ id: 1, username: 'me', preferences: prefs })
      if (url.pathname === '/api/auth/me/preferences') {
        const body = await input.json()
        saved.push(body)
        prefs = body
        return json({ id: 1, username: 'me', preferences: prefs })
      }
      if (url.pathname.endsWith('/library/recent')) return json(albums.slice(0, Number(url.searchParams.get('limit'))))
      if (url.pathname === '/api/stats/overview') return json({ top_albums: [], top_artists: [], top_tracks: [] })
      if (url.pathname.endsWith('/library/artist-links'))
        return json([
          { rating_key: 100, title: 'Radiohead', thumb: null, links: 12, plays: 40 },
          { rating_key: 101, title: 'Portishead', thumb: null, links: 1, plays: 9 },
        ])
      return json({ detail: 'no' }, 404)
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
      <MemoryRouter>
        <PlayHomePage />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

it('shows each widget in its own card, at its size', async () => {
  show()
  const added = await screen.findByRole('region', { name: 'Recently added' })
  expect(added.className).toContain('rounded-2xl')
  // Small: a third of the width (where there's room); A year ago, as it comes, half.
  expect(added.dataset.size).toBe('s')
  expect(added.className).toContain('@5xl:col-span-2')
  const yearAgo = screen.getByRole('region', { name: 'A year ago' })
  expect(yearAgo.dataset.size).toBe('m')
  expect(yearAgo.className).toContain('@2xl:col-span-3')
  expect(yearAgo.className).not.toContain('@5xl:col-span-2')
  // (As many covers as fit: here, with nothing measured, all of them.)
  await waitFor(() => expect(within(added).getAllByRole('listitem')).toHaveLength(8))
  expect(await within(yearAgo).findByText('Nothing played this week last year.')).toBeTruthy()
  // Two titles lead to more of the same: On repeat to the tracks by their plays these 30 days,
  // Rediscover to Play's own page. The others are plain titles.
  const title = (name: string) => within(screen.getByRole('region', { name })).queryByRole('link', { name })
  if (screen.queryByRole('region', { name: 'On repeat' })) expect(title('On repeat')).toHaveAttribute('href', '/play/tracks?sort=recent')
  if (screen.queryByRole('region', { name: 'Rediscover' })) expect(title('Rediscover')).toHaveAttribute('href', '/play/rediscover')
  expect(title('Recently added')).toBeNull()
})

it('edits in place: add at the top, size, and reset (asked first)', async () => {
  show()
  fireEvent.click(await screen.findByRole('button', { name: "Change what's here" }))
  // "Add a widget" comes before the widgets.
  const add = screen.getByRole('button', { name: /Add a widget/ })
  const first = screen.getByRole('region', { name: 'Recently added' })
  expect(add.compareDocumentPosition(first) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  fireEvent.click(add)
  fireEvent.click(screen.getByRole('menuitem', { name: /On repeat/ }))
  await waitFor(() => expect(saved.at(-1)?.play_home).toEqual(['repeat', 'added', 'yearago']))

  // Sized by its corner (or the arrow keys on it): wider steps from a third to a half to the
  // whole width; down adds a row. (Saved small before: a third, one row.)
  const corner = screen.getByRole('button', { name: 'Size Recently added: a third, 1 row' })
  fireEvent.keyDown(corner, { key: 'ArrowRight' })
  await waitFor(() => expect(saved.at(-1)?.play_home_boxes).toEqual({ added: { w: 3, h: 1 } }))
  fireEvent.keyDown(screen.getByRole('button', { name: /^Size Recently added/ }), { key: 'ArrowRight' })
  // (Two thirds, then the whole.)
  expect(screen.getByRole('button', { name: 'Size Recently added: two thirds, 1 row' })).toBeTruthy()
  fireEvent.keyDown(screen.getByRole('button', { name: /^Size Recently added/ }), { key: 'ArrowRight' })
  fireEvent.keyDown(screen.getByRole('button', { name: /^Size Recently added/ }), { key: 'ArrowDown' })
  await waitFor(() => expect(saved.at(-1)?.play_home_boxes).toEqual({ added: { w: 6, h: 2 } }))
  expect(screen.getByRole('button', { name: 'Size Recently added: the whole width, 2 rows' })).toBeTruthy()
  expect(screen.getByRole('region', { name: 'Recently added' }).className).toMatch(/(^| )col-span-6( |$)/)
  expect(screen.getByRole('region', { name: 'Recently added' }).className).not.toContain('@2xl:col-span-3')
  expect(screen.getByRole('region', { name: 'Recently added' }).dataset.rows).toBe('2')
  // Hidden by its red ✕ (and put back).
  fireEvent.click(screen.getByRole('button', { name: 'Hide A year ago' }))
  await waitFor(() => expect(saved.at(-1)?.play_home).toEqual(['repeat', 'added']))
  fireEvent.click(screen.getByRole('button', { name: /Add a widget/ }))
  fireEvent.click(screen.getByRole('menuitem', { name: /A year ago/ }))
  await waitFor(() => expect(saved.at(-1)?.play_home).toEqual(['yearago', 'repeat', 'added']))

  // Moved with the arrow keys too: right (or down) is later, left (or up) earlier.
  fireEvent.keyDown(screen.getByRole('button', { name: 'Move Recently added' }), { key: 'ArrowLeft' })
  await waitFor(() => expect(saved.at(-1)?.play_home).toEqual(['yearago', 'added', 'repeat']))
  fireEvent.keyDown(screen.getByRole('button', { name: 'Move Recently added' }), { key: 'ArrowRight' })
  await waitFor(() => expect(saved.at(-1)?.play_home).toEqual(['yearago', 'repeat', 'added']))

  fireEvent.click(screen.getByRole('button', { name: 'Reset' }))
  const dialog = screen.getByRole('dialog', { name: 'Reset your home?' })
  fireEvent.click(within(dialog).getByRole('button', { name: 'Reset' }))
  await waitFor(() => expect(saved.at(-1)).toMatchObject({ play_home: null, play_home_sizes: {}, play_home_boxes: {} }))
})

it("shows Plex's own mixes: a click plays one, and one is kept as a playlist in Plex", async () => {
  prefs = { play_home: ['mixes'], play_home_sizes: {} }
  const posted: { url: string; body: unknown }[] = []
  const real = (fetch as unknown as { getMockImplementation: () => (r: Request) => Promise<Response> }).getMockImplementation()
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const url = new URL(input.url)
      if (url.pathname === '/api/servers/1/player/mixes')
        return json([{ title: 'Radiohead Mix', key: '/library/metadata/300,301', subtitle: 'Radiohead and more', thumb: null, covers: [] }])
      if (url.pathname === '/api/servers/1/player/mixes/tracks') return json([300, 301])
      if (input.method === 'POST') {
        posted.push({ url: url.pathname, body: await input.clone().json() })
        if (url.pathname.endsWith('/playlists/import')) return json({ plex_playlist_key: 9, songs: 2 }, 201)
        return json({ queue_id: 7, version: 1, selected_item_id: 1, total: 0, shuffled: false, items: [] })
      }
      return real(input)
    }),
  )
  show()
  const card = await screen.findByRole('region', { name: 'Mixes for you' })
  fireEvent.click(await within(card).findByRole('button', { name: 'Play Radiohead Mix' }))
  await waitFor(() =>
    expect(posted.find((p) => p.url.endsWith('/player/queues'))?.body).toMatchObject({ kind: 'mix', mix: '/library/metadata/300,301' }),
  )
  fireEvent.click(within(card).getByRole('button', { name: 'Keep Radiohead Mix as a playlist' }))
  await waitFor(() =>
    expect(posted.find((p) => p.url.endsWith('/playlists/import'))?.body).toEqual({ name: 'Radiohead Mix', rating_keys: [300, 301] }),
  )
})

it('cancels the editing, with its button or Esc: back as it was', async () => {
  show()
  fireEvent.click(await screen.findByRole('button', { name: "Change what's here" }))
  fireEvent.click(screen.getByRole('button', { name: 'Hide A year ago' }))
  await waitFor(() => expect(saved.at(-1)?.play_home).toEqual(['added']))
  fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
  await waitFor(() =>
    expect(saved.at(-1)).toMatchObject({ play_home: ['added', 'yearago'], play_home_sizes: { added: 's' }, play_home_boxes: {} }),
  )
  expect(await screen.findByRole('region', { name: 'A year ago' })).toBeTruthy()
  expect(screen.queryByRole('button', { name: 'Done' })).toBeNull()

  // Esc does the same; nothing changed, nothing saved.
  const count = saved.length
  fireEvent.click(screen.getByRole('button', { name: "Change what's here" }))
  fireEvent.keyDown(window, { key: 'Escape' })
  expect(screen.queryByRole('button', { name: 'Done' })).toBeNull()
  expect(saved.length).toBe(count)
})

it('shows the hubs: your artists with the most similar artists here', async () => {
  prefs = { play_home: ['hubs'] }
  show()
  const hubs = await screen.findByRole('region', { name: 'Hubs' })
  expect(await within(hubs).findByText('12 similar artists here')).toBeTruthy()
  expect(within(hubs).getByText('1 similar artist here')).toBeTruthy()
  expect(
    within(hubs)
      .getByRole('link', { name: /Radiohead/ })
      .getAttribute('href'),
  ).toBe('/library/artists/100')
})

it('keeps a sideways list at its start until it is scrolled', async () => {
  show()
  const added = await screen.findByRole('region', { name: 'Recently added' })
  await waitFor(() => expect(within(added).getAllByRole('listitem').length).toBeGreaterThan(0))
  const list = within(added).getAllByRole('list')[0]
  // A browser re-snapping it as a picture comes in: back to the start.
  list.scrollLeft = 300
  list.dispatchEvent(new Event('load'))
  expect(list.scrollLeft).toBe(0)
  // Scrolled by hand: left where it is.
  fireEvent.pointerDown(list)
  list.scrollLeft = 300
  list.dispatchEvent(new Event('load'))
  expect(list.scrollLeft).toBe(300)
})

it('lets a tall widget have two beside it, one above the other', async () => {
  prefs = {
    play_home: ['added', 'yearago', 'hubs'],
    play_home_boxes: { added: { w: 4, h: 1 }, yearago: { w: 2, h: 2 }, hubs: { w: 4, h: 1 } },
  }
  show()
  // (As many of the grid's rows as it's tall: the others take one each.)
  expect((await screen.findByRole('region', { name: 'A year ago' })).style.gridRow).toBe('span 2')
  expect(screen.getByRole('region', { name: 'Recently added' }).style.gridRow).toBe('span 1')
})

it("shows a widget's cog only while the page is being edited", async () => {
  prefs = { play_home: ['todaynumberones'] }
  show()
  await screen.findByRole('region', { name: 'Number ones on this day' })
  expect(screen.queryByRole('button', { name: 'Number ones on this day: settings' })).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: "Change what's here" }))
  fireEvent.click(screen.getByRole('button', { name: 'Number ones on this day: settings' }))
  expect(screen.getByRole('dialog', { name: 'Number ones on this day: settings' })).toBeTruthy()
})
