import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { BroadcastPage } from './BroadcastPage'

// The line, as the page reads it (jsdom has no streams).
let sent: Uint8Array[]
const asked: [string, string, unknown][] = []
let waiting: ((chunk: { value: Uint8Array; done: false }) => void) | null
const reader = {
  read: () =>
    new Promise<{ value: Uint8Array; done: false }>((next) => {
      const value = sent.shift()
      if (value) next({ value, done: false })
      else waiting = next
    }),
}
const say = (event: string, data: unknown) =>
  act(async () => {
    const value = new TextEncoder().encode(`event: ${event}\ndata: ${JSON.stringify(data)}\n\n`)
    if (waiting) waiting({ value, done: false })
    else sent.push(value)
    waiting = null
    await new Promise((r) => setTimeout(r, 5))
  })
const json = (d: unknown) => new Response(JSON.stringify(d), { headers: { 'content-type': 'application/json' } })
const track = {
  id: 7,
  title: 'Glass Harbour',
  artist: 'The Pale Engines',
  album: 'Low Tide',
  year: 2019,
  duration_ms: 200_000,
  playable: true,
}
const now = {
  state: 'playing',
  by: 'robin',
  listeners: 3,
  track,
  position_ms: 30_000,
  next_id: 8,
  coming: [{ ...track, id: 8, title: 'Salt' }],
}

function open() {
  const router = createMemoryRouter([{ path: '/live/:token', element: <BroadcastPage /> }], { initialEntries: ['/live/tok'] })
  render(
    <QueryClientProvider client={new QueryClient()}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
}

beforeEach(() => {
  sent = []
  asked.length = 0
  waiting = null
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request | string) => {
      const url = new URL(typeof input === 'string' ? input : input.url, 'http://x').pathname
      if (url.endsWith('/line')) return { ok: true, status: 200, body: { getReader: () => reader } }
      if (typeof input !== 'string' && input.method !== 'GET') {
        asked.push([input.method, url, await input.clone().json()])
        return new Response(null, { status: 204 })
      }
      if (url.endsWith('/search'))
        return json([
          { key: 31, title: 'Undertow', artist: 'Mira Holt', album: 'Tides', duration_ms: 1000, on: null },
          { key: 32, title: 'Under Glass', artist: 'Mira Holt', album: 'Tides', duration_ms: 1000, on: 'coming' },
        ])
      if (url.endsWith('/levels')) return json({ levels: [] })
      if (url.endsWith('/lyrics')) return json({ kind: 'plain', lines: [{ time_ms: null, text: 'Lights on the water', words: [] }] })
      if (url.endsWith('/about'))
        return json({
          artist: 'The Pale Engines',
          artist_text: { text: 'A band from the coast.', source: 'Wikipedia', url: 'https://example.org', licence: 'CC BY-SA' },
          country: null,
          genres: ['Dream pop'],
          members: [],
          similar: ['Mira Holt'],
          picture: false,
          album: 'Low Tide',
          year: 2019,
          album_text: null,
        })
      return json({})
    }),
  )
  HTMLMediaElement.prototype.play = vi.fn(() => Promise.resolve())
  HTMLMediaElement.prototype.pause = vi.fn()
  HTMLMediaElement.prototype.load = vi.fn()
  open()
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it('shows what’s on, what’s coming, about, and the lyrics; Listen starts it', async () => {
  await say('hello', { listener: 'me' })
  await say('now', now)
  expect(screen.getByRole('heading', { name: 'Glass Harbour' })).toBeTruthy()
  expect(screen.getByText('robin is playing · 3 listening')).toBeTruthy()
  expect(screen.getByText('Salt')).toBeTruthy()
  fireEvent.click(screen.getByRole('tab', { name: 'About' }))
  expect(await screen.findByText('A band from the coast.')).toBeTruthy()
  expect(screen.getByText('Mira Holt')).toBeTruthy()
  fireEvent.click(screen.getByRole('tab', { name: 'Lyrics' }))
  expect(await screen.findByText('Lights on the water')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Listen' }))
  expect(screen.getByRole('button', { name: 'Stop listening' })).toBeTruthy()

  await say('now', { ...now, state: 'paused', coming: null })
  expect(screen.getByText(/robin has paused the music/)).toBeTruthy()
  // (What's coming up isn't shown any more: no tab for it.)
  expect(screen.queryByRole('tab', { name: 'Coming up' })).toBeNull()
  await say('now', { ...now, track: { ...track, playable: false } })
  expect(screen.getByText(/plays from another server/)).toBeTruthy()
})

it('says when it’s full, off air, and over', async () => {
  await say('full', { most: 20 })
  expect(screen.getByRole('heading', { name: 'It’s full' })).toBeTruthy()
  await say('hello', { listener: 'me' })
  await say('now', { state: 'off', by: 'robin', listeners: 1, track: null, position_ms: 0, next_id: null, coming: null })
  expect(screen.getByRole('heading', { name: 'Off air' })).toBeTruthy()
  await say('over', {})
  expect(screen.getByRole('heading', { name: 'This broadcast has ended' })).toBeTruthy()
})

it('asks for tracks and votes, when it may', async () => {
  await say('hello', { listener: 'me' })
  await say('now', now)
  expect(screen.queryByRole('tab', { name: /Requests/ })).toBeNull()
  const asks = { ...now, can: 'request', requests_open: true, look_in: null, requests: [] }
  await say('now', asks)
  expect(screen.getByText(/No requests yet/)).toBeTruthy()
  fireEvent.change(screen.getByLabelText('Your name'), { target: { value: 'Sam' } })
  fireEvent.change(screen.getByLabelText('Search for a track'), { target: { value: 'under' } })
  fireEvent.click(await screen.findByRole('button', { name: 'Request Undertow' }))
  // (One that's coming up already can't be asked for.)
  expect(screen.queryByRole('button', { name: 'Request Under Glass' })).toBeNull()
  await waitFor(() => expect(asked).toEqual([['POST', '/api/broadcast/tok/requests', { listener: 'me', key: 31, name: 'Sam' }]]))

  const request = { id: 5, key: 31, title: 'Undertow', artist: 'Mira Holt', by: 'Sam', votes: 1, voted: false }
  await say('now', { ...asks, requests: [request] })
  expect(screen.getByRole('tab', { name: 'Requests · 1' })).toBeTruthy()
  expect(screen.getByText('Mira Holt · Sam')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Vote for Undertow: 1 so far' }))
  await waitFor(() => expect(asked[1]).toEqual(['PUT', '/api/broadcast/tok/requests/5/vote', { listener: 'me', on: true }]))

  await say('now', { ...asks, requests_open: false })
  expect(screen.getByText('Requests are closed for now.')).toBeTruthy()
})

it('adds tracks to the queue, where listeners may', async () => {
  await say('hello', { listener: 'me' })
  const adds = { ...now, can: 'add', requests_open: true, look_in: 'Late night', requests: [] }
  await say('now', adds)
  expect(screen.getByRole('tab', { name: 'Add tracks' })).toBeTruthy()
  expect(screen.getByText('Search for a track, and it goes in the queue.')).toBeTruthy()
  fireEvent.change(screen.getByLabelText('Your name'), { target: { value: 'Alex' } })
  fireEvent.change(screen.getByLabelText('Search Late night'), { target: { value: 'under' } })
  fireEvent.click(await screen.findByRole('button', { name: 'Add Undertow' }))
  await waitFor(() => expect(asked).toEqual([['POST', '/api/broadcast/tok/requests', { listener: 'me', key: 31, name: 'Alex' }]]))
  expect(await screen.findByText('Undertow is in the queue.')).toBeTruthy()

  // Who added what shows with what's coming up.
  await say('now', { ...adds, coming: [{ ...track, id: 9, title: 'Undertow', artist: 'Mira Holt', requested: true, by: 'Sam' }] })
  fireEvent.click(screen.getByRole('tab', { name: 'Coming up' }))
  expect(screen.getByText('Mira Holt · Sam')).toBeTruthy()
  expect(screen.getByText('Added')).toBeTruthy()
  fireEvent.click(screen.getByRole('tab', { name: 'Add tracks' }))
  await say('now', { ...adds, requests_open: false })
  expect(screen.getByText('No more tracks are taken for now.')).toBeTruthy()
})

it('says that tracks can’t fade where a page can’t set the volume', async () => {
  await say('hello', { listener: 'me' })
  await say('now', now)
  expect(screen.queryByText(/iPhone or iPad/)).toBeNull()
  cleanup()
  const volume = vi.spyOn(HTMLMediaElement.prototype, 'volume', 'get').mockReturnValue(1)
  sent = []
  waiting = null
  open()
  await say('hello', { listener: 'me' })
  await say('now', now)
  expect(screen.getByText(/iPhone or iPad/)).toBeTruthy()
  volume.mockRestore()
})
