import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

const json = (d: unknown, status = 200) => new Response(JSON.stringify(d), { status, headers: { 'content-type': 'application/json' } })
const day = 864e5
const session = (id: number, label: string, ago: number) => ({
  id,
  label,
  source: { kind: 'album', key: 200, shuffle: false },
  queue_id: 77,
  item_id: 5,
  position: 81,
  songs: [
    { item_key: 300, title: 'Teardrop', artist: 'Massive Attack', thumb: null },
    { item_key: 301, title: 'Glory Box', artist: 'Portishead', thumb: null },
  ],
  created_at: new Date(Date.now() - ago).toISOString(),
  expires_at: new Date(Date.now() - ago + 7 * day).toISOString(),
})
let calls: string[] = []
let plexLists: unknown[] = []

beforeEach(() => {
  vi.resetModules()
  localStorage.clear()
  calls = []
  plexLists = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const url = new URL(input.url).pathname
      calls.push(`${input.method} ${url}`)
      if (url === '/api/libraries')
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
      if (url === '/api/auth/me')
        return json({
          id: 1,
          username: 'me',
          preferences: { play_pins: [{ kind: 'album', key: '200', title: 'OK Computer', subtitle: 'Radiohead', thumb: null }] },
        })
      if (url.endsWith('/radio/stations'))
        return json([
          {
            id: 3,
            name: 'Library Radio',
            picture: 0,
            picture_preset: null,
            source: { kind: 'library' },
            dj: 'bridge',
            dials: {},
            left_out: [],
            rules: { queue: 'shown', skip: true, back: true },
          },
        ])
      if (url.endsWith('/playlists')) return json([])
      if (url.endsWith('/playlists/other')) return json(plexLists)
      if (url.endsWith('/player/sessions')) return json([session(2, 'Library Radio', 3600e3), session(1, 'Deep Cuts Radio', 2 * day)])
      if (input.method === 'DELETE') return new Response(null, { status: 204 })
      return json({ detail: 'no' }, 404)
    }),
  )
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

async function show() {
  const { PlaySidebar } = await import('./PlaySidebar')
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <PlaySidebar />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

it('shows the saved sessions, what’s pinned and the radios', async () => {
  await show()
  const sessions = await screen.findByRole('region', { name: 'Sessions' })
  expect(within(sessions).getAllByRole('button', { name: /^Resume the session from/ })).toHaveLength(2)
  expect(within(screen.getByRole('region', { name: 'Pinned' })).getByText('OK Computer')).toBeTruthy()
  expect(await within(screen.getByRole('region', { name: 'Your radios' })).findByText('Library Radio')).toBeTruthy()
  // (No playlists: the section’s left out.)
  expect(screen.queryByRole('region', { name: 'Playlists' })).toBeNull()
})

it('folds a section, and narrows (kept in the browser)', async () => {
  await show()
  const pinned = await screen.findByRole('region', { name: 'Pinned' })
  fireEvent.click(within(pinned).getByRole('button', { name: /Pinned/ }))
  expect(within(pinned).queryByText('OK Computer')).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Narrow the sidebar' }))
  expect(screen.getByRole('button', { name: 'Widen the sidebar' })).toBeTruthy()
  expect(JSON.parse(localStorage.getItem('humpback-play-sidebar')!)).toEqual({ rail: true, shut: { pinned: true } })
})

it('slides shut showing what it shows wide, then the pictures; widened, it can be made wider', async () => {
  await show()
  const radios = await screen.findByRole('region', { name: 'Your radios' })
  await within(radios).findByText('Library Radio')
  const aside = document.querySelector<HTMLElement>('aside[aria-label="Sidebar"]')!
  expect(aside.style.width).toBe('240px')
  // (Its pictures stay as they are, wide or narrow: nothing’s drawn again as it settles.)
  const picture = radios.querySelector('.pop-thumb')
  expect(picture).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Narrow the sidebar' }))
  expect(aside.style.width).toBe('78px')
  // (Still as it is wide while it narrows: only less of it shows.)
  expect(within(radios).getByText('Library Radio')).toBeTruthy()
  expect(screen.queryByRole('separator', { name: 'The sidebar’s width' })).toBeNull()
  await waitFor(() => expect(within(radios).queryByText('Library Radio')).toBeNull())
  // (Narrowed, a click on your station plays it, rather than opening its page.)
  expect(within(radios).getByRole('button', { name: 'Library Radio' }).dataset.click).toBe('play')
  expect(radios.querySelector('.pop-thumb')).toBe(picture)

  fireEvent.click(screen.getByRole('button', { name: 'Widen the sidebar' }))
  expect(within(radios).getByText('Library Radio')).toBeTruthy()
  const edge = screen.getByRole('separator', { name: 'The sidebar’s width' })
  fireEvent.keyDown(edge, { key: 'ArrowRight' })
  expect(aside.style.width).toBe('264px')
  expect(JSON.parse(localStorage.getItem('humpback.side-widths')!)).toEqual({ sidebar: 264 })
  fireEvent.doubleClick(edge)
  expect(aside.style.width).toBe('240px')
})

it('forgets a session', async () => {
  await show()
  const sessions = await screen.findByRole('region', { name: 'Sessions' })
  fireEvent.click(within(sessions).getAllByRole('button', { name: /^Forget the session/ })[0])
  await waitFor(() => expect(calls).toContain('DELETE /api/libraries/1/player/sessions/2'))
})

it('shows a radio’s and a playlist’s picture in its menu', async () => {
  const station = {
    id: 7,
    name: 'Sunday morning',
    picture: 'preset',
    picture_preset: 'dusk',
    source: { kind: 'library' },
    dj: null,
    dials: {},
    leave_out: {},
    rules: { queue: 'shown', skip: true, back: true },
  }
  const playlist = { id: 4, name: 'Rainy Sunday', playlist_key: 900, art: { applied: 'abc' }, last_result: { covers: [] } }
  const base = vi.mocked(fetch).getMockImplementation()!
  vi.mocked(fetch).mockImplementation(async (input) => {
    const url = new URL((input as Request).url).pathname
    if (url.endsWith('/radio/stations')) return json([station])
    if (url.endsWith('/playlists')) return json([playlist])
    return base(input)
  })
  const { QuickMenu } = await import('./QuickMenu')
  const { PlaySidebar } = await import('./PlaySidebar')
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <PlaySidebar />
        <QuickMenu />
      </MemoryRouter>
    </QueryClientProvider>,
  )
  fireEvent.contextMenu(await within(await screen.findByRole('region', { name: 'Your radios' })).findByText('Sunday morning'))
  let menu = await screen.findByRole('menu', { name: 'Sunday morning' })
  expect(menu.querySelector('img')?.getAttribute('src')).toMatch(/^\/api\/libraries\/1\/radio\/stations\/7\/picture\?size=120/)
  expect(within(menu).getByText('Your station')).toBeTruthy()
  fireEvent.keyDown(document, { key: 'Escape' })
  fireEvent.contextMenu(await within(screen.getByRole('region', { name: 'Playlists' })).findByText('Rainy Sunday'))
  menu = await screen.findByRole('menu', { name: 'Rainy Sunday' })
  expect(menu.querySelector('img')?.getAttribute('src')).toBe('/api/libraries/1/playlists/4/image?v=abc')
  expect(within(menu).getByText('Playlist')).toBeTruthy()
})

it('shows what was played lately, takes a pinned one out of its own section, and swipes', async () => {
  const saved: Record<string, unknown>[] = []
  const playlists = [
    { id: 4, name: 'Rainy Sunday', playlist_key: 900, art: null, last_result: { covers: [] } },
    { id: 5, name: 'Road trip', playlist_key: 901, art: null, last_result: { covers: [] } },
  ]
  let prefs: Record<string, unknown> = {
    play_pins: [{ kind: 'playlist', key: '5', title: 'Road trip', subtitle: 'Playlist', thumb: null }],
    play_recent: [
      { kind: 'album', key: '201', title: 'Mezzanine', subtitle: 'Massive Attack', thumb: null },
      { kind: 'playlist', key: '4', title: 'Rainy Sunday', subtitle: 'Playlist', thumb: null },
    ],
  }
  const base = vi.mocked(fetch).getMockImplementation()!
  vi.mocked(fetch).mockImplementation(async (input) => {
    const req = input as Request
    const url = new URL(req.url).pathname
    if (url === '/api/auth/me') return json({ id: 1, username: 'me', preferences: prefs })
    if (url === '/api/auth/me/preferences') {
      prefs = await req.json()
      saved.push(prefs)
      return json({ id: 1, username: 'me', preferences: prefs })
    }
    if (url.endsWith('/playlists')) return json(playlists)
    return base(input)
  })
  await show()
  expect(await within(await screen.findByRole('region', { name: 'Recently played' })).findByText('Mezzanine')).toBeTruthy()
  // Road trip is pinned: in Pinned, not in Playlists too.
  const lists = await screen.findByRole('region', { name: 'Playlists' })
  await within(lists).findByText('Rainy Sunday')
  expect(within(lists).queryByText('Road trip')).toBeNull()
  expect(within(screen.getByRole('region', { name: 'Pinned' })).getByText('Road trip')).toBeTruthy()
  // The pointer says what a click does: a playlist’s name plays it, an album’s opens its page.
  expect(within(lists).getByText('Rainy Sunday').closest('button')!.dataset.click).toBe('play')
  expect(
    within(screen.getByRole('region', { name: 'Recently played' }))
      .getByText('Mezzanine')
      .closest('button')!.dataset.click,
  ).toBe('open')
  // Rainy Sunday was played too, but it’s in Playlists already: not in Recently played twice.
  expect(within(screen.getByRole('region', { name: 'Recently played' })).queryByText('Rainy Sunday')).toBeNull()
  // A swipe right takes Rainy Sunday off the sidebar.
  const row = within(lists).getByText('Rainy Sunday').closest('[data-testid=swipe-row]')!
  fireEvent.pointerDown(row, { button: 0, clientX: 10, clientY: 10, pointerId: 1 })
  fireEvent.pointerMove(row, { clientX: 40, clientY: 10, pointerId: 1 })
  fireEvent.pointerMove(row, { clientX: 110, clientY: 11, pointerId: 1 })
  fireEvent.pointerUp(row, { clientX: 110, clientY: 11, pointerId: 1 })
  await waitFor(() => expect((saved.at(-1)?.play_sidebar as { hidden: string[] } | undefined)?.hidden).toEqual(['playlist:4']))
  // It says so in the bar, with Undo. (The player as the sidebar has it: modules are new each test.)
  const { getPlayerState } = await import('../player/engine')
  expect(getPlayerState().note).toBe('Took “Rainy Sunday” off the sidebar')
  expect(getPlayerState().noteAction?.label).toBe('Undo')
  // A finger’s swipe left pins Mezzanine, though its pointer is cancelled on the way (an
  // iPad, with enough in the sidebar to scroll): it goes by the touch events.
  const recent = screen.getByRole('region', { name: 'Recently played' })
  const album = within(recent).getByText('Mezzanine').closest('[data-testid=swipe-row]')!
  const finger = (x: number, y: number) => ({
    touches: [{ identifier: 4, clientX: x, clientY: y }],
    changedTouches: [{ identifier: 4, clientX: x, clientY: y }],
  })
  fireEvent.pointerDown(album, { button: 0, clientX: 150, clientY: 10, pointerId: 9, pointerType: 'touch' })
  fireEvent.touchStart(album, finger(150, 10))
  fireEvent.pointerCancel(album, { pointerId: 9, pointerType: 'touch' })
  fireEvent.touchMove(album, finger(110, 12))
  fireEvent.touchMove(album, finger(60, 13))
  fireEvent.touchEnd(album, { touches: [], changedTouches: [{ identifier: 4, clientX: 60, clientY: 13 }] })
  await waitFor(() => expect(within(screen.getByRole('region', { name: 'Pinned' })).getByText('Mezzanine')).toBeTruthy())
  // A trackpad’s sideways swipe right unpins Road trip: it waits for your next move (no glide
  // here, and none seen yet, so past its line it goes).
  const pinned = screen.getByRole('region', { name: 'Pinned' })
  const pinnedRow = within(pinned).getByText('Road trip').closest('[data-testid=swipe-row]')!
  for (let i = 0; i < 4; i++) fireEvent.wheel(pinnedRow, { deltaX: -25, deltaY: 0 })
  expect(within(screen.getByRole('region', { name: 'Pinned' })).getByText('Road trip')).toBeTruthy()
  fireEvent.pointerMove(document, { clientX: 30, clientY: 0 })
  await waitFor(() => expect(within(screen.getByRole('region', { name: 'Pinned' })).queryByText('Road trip')).toBeNull())
  // The plus buttons, and the sidebar’s own editor.
  expect(screen.getByRole('button', { name: 'A new station' })).toBeTruthy()
  expect(screen.getByRole('button', { name: 'A new playlist' })).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Edit the sidebar' }))
  const editor = screen.getByRole('group', { name: 'Edit the sidebar' })
  fireEvent.click(within(editor).getByRole('checkbox', { name: 'Recently played' }))
  await waitFor(() =>
    expect(
      (saved.at(-1)?.play_sidebar as { sections: { id: string; shown: boolean }[] }).sections.find((s) => s.id === 'recent')?.shown,
    ).toBe(false),
  )
  fireEvent.click(within(editor).getByRole('button', { name: /Put back the 1 taken off/ }))
  await waitFor(() => expect((saved.at(-1)?.play_sidebar as { hidden: string[] }).hidden).toEqual([]))
})

it('lists your other playlists too (made by hand, brought over, or imported)', async () => {
  plexLists = [
    {
      key: 900,
      title: 'Road trip',
      summary: null,
      smart: false,
      tracks: 12,
      duration_ms: 3_000_000,
      picture: '/playlists/900/composite/1',
    },
  ]
  await show()
  const section = await screen.findByRole('region', { name: 'Playlists' })
  expect(await within(section).findByText('Road trip')).toBeTruthy()
})

it('has small, medium and large rows while editing (kept in the browser), narrow too', async () => {
  await show()
  await screen.findByRole('region', { name: 'Pinned' })
  // Only once the pencil’s clicked.
  expect(screen.queryByRole('group', { name: 'The sidebar’s size' })).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Edit the sidebar' }))
  const bar = screen.getByRole('group', { name: 'The sidebar’s size' })
  expect(within(bar).getByRole('button', { name: 'Medium' })).toHaveAttribute('aria-pressed', 'true')
  const aside = screen.getByRole('complementary', { name: 'Sidebar' })
  expect(aside.style.getPropertyValue('--sb-pic')).toBe('46px')
  fireEvent.click(within(bar).getByRole('button', { name: 'Large' }))
  expect(within(bar).getByRole('button', { name: 'Large' })).toHaveAttribute('aria-pressed', 'true')
  expect(aside.style.getPropertyValue('--sb-pic')).toBe('60px')
  expect(JSON.parse(localStorage.getItem('humpback-play-sidebar') ?? '{}')).toMatchObject({ rows: 'l' })
  // Narrowed, the pictures stay as big, and the rail’s as wide as they need.
  fireEvent.click(screen.getByRole('button', { name: 'Narrow the sidebar' }))
  expect(aside.style.getPropertyValue('--sb-pic')).toBe('60px')
  expect(aside.style.width).toBe('92px')
})

it('takes the sizes from before as the ones that look the same', async () => {
  localStorage.setItem('humpback-play-sidebar', JSON.stringify({ rail: true, shut: {}, size: 'l' }))
  await show()
  const aside = await screen.findByRole('complementary', { name: 'Sidebar' })
  expect(aside.style.getPropertyValue('--sb-pic')).toBe('46px')
  expect(aside.style.width).toBe('78px')
})

it('moves what’s pinned and the playlists about (Alt + arrows here), but not what was played lately', async () => {
  const saved: Record<string, unknown>[] = []
  const playlists = [
    { id: 4, name: 'Rainy Sunday', playlist_key: 900, art: null, last_result: { covers: [] } },
    { id: 5, name: 'Road trip', playlist_key: 901, art: null, last_result: { covers: [] } },
    { id: 6, name: 'Late night', playlist_key: 902, art: null, last_result: { covers: [] } },
  ]
  let prefs: Record<string, unknown> = {
    play_pins: [
      { kind: 'album', key: '200', title: 'OK Computer', subtitle: 'Radiohead', thumb: null },
      { kind: 'album', key: '202', title: 'Dummy', subtitle: 'Portishead', thumb: null },
    ],
    play_recent: [{ kind: 'album', key: '201', title: 'Mezzanine', subtitle: 'Massive Attack', thumb: null }],
    play_sidebar: { sections: [], hidden: [], playlists: ['playlist:6'] },
  }
  const base = vi.mocked(fetch).getMockImplementation()!
  vi.mocked(fetch).mockImplementation(async (input) => {
    const req = input as Request
    const url = new URL(req.url).pathname
    if (url === '/api/auth/me') return json({ id: 1, username: 'me', preferences: prefs })
    if (url === '/api/auth/me/preferences') {
      prefs = await req.json()
      saved.push(prefs)
      return json({ id: 1, username: 'me', preferences: prefs })
    }
    if (url.endsWith('/playlists')) return json(playlists)
    return base(input)
  })
  await show()
  const lists = await screen.findByRole('region', { name: 'Playlists' })
  await within(lists).findByText('Rainy Sunday')
  // Late night was dragged first before: it comes first.
  const names = () =>
    within(lists)
      .getAllByText(/^(Rainy Sunday|Road trip|Late night)$/)
      .map((el) => el.textContent)
  expect(names()).toEqual(['Late night', 'Rainy Sunday', 'Road trip'])
  // Road trip up one.
  fireEvent.keyDown(within(lists).getByText('Road trip'), { key: 'ArrowUp', altKey: true })
  await waitFor(() =>
    expect(((saved.at(-1) ?? {}).play_sidebar as { playlists: string[] }).playlists).toEqual(['playlist:6', 'playlist:5', 'playlist:4']),
  )
  // OK Computer down one in Pinned.
  const pinned = screen.getByRole('region', { name: 'Pinned' })
  fireEvent.keyDown(within(pinned).getByText('OK Computer'), { key: 'ArrowDown', altKey: true })
  await waitFor(() => expect(((saved.at(-1) ?? {}).play_pins as { title: string }[]).map((p) => p.title)).toEqual(['Dummy', 'OK Computer']))
  // Pinned, radios and playlists can be dragged; what was played lately can't.
  expect(pinned.querySelectorAll('[data-drag-row]')).toHaveLength(2)
  expect(screen.getByRole('region', { name: 'Your radios' }).querySelectorAll('[data-drag-row]')).toHaveLength(1)
  expect(screen.getByRole('region', { name: 'Recently played' }).querySelectorAll('[data-drag-row]')).toHaveLength(0)
})
