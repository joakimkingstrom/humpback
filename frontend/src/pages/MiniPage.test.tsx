import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import type { QueueItem } from '../api/player'
import { getPlayerState } from '../player/engine'
import { MiniPage } from './MiniPage'

const item = {
  item_id: 500,
  item_key: 300,
  title: 'Paranoid Android',
  artist: 'Radiohead',
  album: 'OK Computer',
  year: 1997,
  album_item_key: 200,
  artist_item_key: 100,
  duration_ms: 383_000,
  thumb: null,
  user_rating: null,
  start_ramp: [],
  end_ramp: [],
  added_by: 'you',
} as unknown as QueueItem

/** The window that plays, at the other end of the channel. */
let page: EventTarget | null = null
const asked: { type: string; action?: string; path?: string }[] = []
class Channel extends EventTarget {
  constructor() {
    super()
    // eslint-disable-next-line @typescript-eslint/no-this-alias
    page = this
  }
  postMessage(m: (typeof asked)[number]) {
    asked.push(m)
  }
  close() {}
}
const say = (data: unknown) => act(() => void page?.dispatchEvent(new MessageEvent('message', { data })))
const size = (w: number, h: number) =>
  act(() => {
    Object.assign(window, { innerWidth: w, innerHeight: h })
    window.dispatchEvent(new Event('resize'))
  })

beforeEach(() => {
  asked.length = 0
  vi.stubGlobal('BroadcastChannel', Channel)
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => new Response('[]', { headers: { 'content-type': 'application/json' } })),
  )
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  Object.assign(window, { innerWidth: 1024, innerHeight: 768 })
})

function open() {
  const router = createMemoryRouter([{ path: '/mini', element: <MiniPage /> }], { initialEntries: ['/mini?with=abc'] })
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
  const own = {
    ...getPlayerState(),
    label: 'OK Computer',
    libraryId: 1,
    queueId: 7,
    items: [item],
    index: 0,
    total: 1,
    status: 'playing',
    duration: 383,
  }
  say({ type: 'state', state: { own, shown: null, controlled: null, others: [] }, sentAt: Date.now() })
  return router
}

it('shows what plays, laid out by its size, and hands each press over', async () => {
  size(340, 624)
  const router = open()
  expect(screen.getByRole('heading', { name: 'Paranoid Android' })).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Pause' }))
  fireEvent.click(screen.getByRole('button', { name: 'Shuffle' }))
  expect(asked.filter((m) => m.type === 'do').map((m) => m.action)).toEqual(['toggle', 'toggleShuffle'])
  // The queue takes the cover's place, and the small cover puts it back.
  fireEvent.click(screen.getByRole('button', { name: 'Queue' }))
  expect(screen.getByRole('region', { name: 'Queue' })).toBeTruthy()
  expect(screen.queryByRole('button', { name: /Save this session/ })).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Back to the cover' }))
  expect(screen.queryByRole('region', { name: 'Queue' })).toBeNull()
  // The app's pages open in the window that plays.
  await act(() => router.navigate('/library/artists/100'))
  expect(asked.at(-1)).toEqual({ type: 'open', path: '/library/artists/100' })
  expect(router.state.location.pathname).toBe('/mini')
  // Smallest: just the cover with the buttons over it.
  size(200, 200)
  expect(screen.queryByRole('button', { name: 'Shuffle' })).toBeNull()
  expect(screen.getByRole('button', { name: 'Pause' })).toBeTruthy()
})

it('on its side, says where it plays from once there’s room', () => {
  size(640, 245)
  open()
  expect(screen.queryByText('Playing from OK Computer')).toBeNull()
  size(720, 360)
  expect(screen.getByText('Playing from OK Computer')).toBeTruthy()
})

it('says when nothing plays', () => {
  open()
  say({
    type: 'state',
    state: { own: { ...getPlayerState(), items: [], index: -1 }, shown: null, controlled: null, others: [] },
    sentAt: 0,
  })
  expect(screen.getByText('Nothing playing')).toBeTruthy()
})
