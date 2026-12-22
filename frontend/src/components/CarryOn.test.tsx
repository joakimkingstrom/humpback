import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

const item = {
  item_id: 90,
  item_key: 300,
  title: 'Lighthouse',
  artist: 'Saltwater Choir',
  album: 'Low Tide Songs',
  album_item_key: 200,
  artist_item_key: 100,
  duration_ms: 235_000,
  thumb: null,
  codec: 'flac',
  container: 'flac',
  bitrate: 900,
  sampling_rate: 44100,
  bit_depth: 16,
  loudness: -9,
  gain: -3,
  peak: 1,
  start_ramp: [],
  end_ramp: [],
}
const json = (d: unknown) => new Response(JSON.stringify(d), { headers: { 'content-type': 'application/json' } })
let calls: string[] = []

beforeEach(() => {
  vi.resetModules()
  localStorage.clear()
  calls = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const url = new URL(input.url)
      calls.push(`${input.method} ${url.pathname}${url.search}`)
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
      if (url.pathname.endsWith('/player/elsewhere'))
        return json([
          {
            player: 'iphone-1',
            client: 'Humpback iOS v. 0.4',
            playing: true,
            queue_id: 9,
            item_id: 90,
            item_key: 300,
            title: 'Lighthouse',
            artist: 'Saltwater Choir',
            album: 'Low Tide Songs',
            thumb: null,
            position_ms: 84_000,
            duration_ms: 235_000,
            reported_at: new Date().toISOString(),
          },
        ])
      if (url.pathname.endsWith('/timeline')) return new Response(null, { status: 204 })
      if (url.pathname.includes('/queues/9'))
        return json({
          queue_id: 9,
          version: 1,
          selected_item_id: 90,
          total: 2,
          shuffled: false,
          items: [item, { ...item, item_id: 91, item_key: 301, title: 'Tidewater' }],
        })
      return new Response('{}', { status: 404 })
    }),
  )
  HTMLMediaElement.prototype.play = vi.fn(function (this: HTMLMediaElement) {
    this.dispatchEvent(new Event('playing'))
    return Promise.resolve()
  })
  HTMLMediaElement.prototype.pause = vi.fn()
  HTMLMediaElement.prototype.canPlayType = vi.fn(() => 'probably') as never
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

async function show() {
  const { CarryOnOffer } = await import('./CarryOn')
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <CarryOnOffer />
    </QueryClientProvider>,
  )
}

it('offers what the iPhone app is on, and carries on with it here: the same queue, from its place', async () => {
  await show()
  expect(await screen.findByText('Carry on from the iPhone app')).toBeInTheDocument()
  expect(screen.getByText('Lighthouse')).toBeInTheDocument()
  await act(async () => fireEvent.click(screen.getByRole('button', { name: 'Carry on here' })))
  const engine = await import('../player/engine')
  expect(calls.some((c) => c.startsWith('GET /api/libraries/1/player/queues/9?') && c.includes('center=90'))).toBe(true)
  expect(engine.getPlayerState().queueId).toBe(9)
  expect(engine.current()?.item_id).toBe(90)
  expect(engine.getPlayerState().position).toBeCloseTo(84, 0)
  // (Playing here now: nothing to offer.)
  expect(screen.queryByText('Carry on from the iPhone app')).toBeNull()
})

it('Not now: gone until that player moves on to another track', async () => {
  await show()
  fireEvent.click(await screen.findByRole('button', { name: 'Not now' }))
  expect(screen.queryByText('Carry on from the iPhone app')).toBeNull()
  expect(localStorage.getItem('humpback-elsewhere-declined')).toBe('iphone-1 9 90')
})
