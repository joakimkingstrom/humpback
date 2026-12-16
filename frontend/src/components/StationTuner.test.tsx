import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { DjButton } from './StationTuner'

let spec: Record<string, unknown>
let hidden: string[]

vi.mock('../player/engine', () => ({
  usePlayer: () => ({ libraryId: 1, guestDj: null, station: { id: 4, name: 'Late', startedAt: 1, spec } }),
  setGuestDj: vi.fn(),
  tuneStation: vi.fn(),
}))

beforeEach(() => {
  hidden = []
  spec = { dj: 'bridge', dials: { energy: 0, heavy: 0, popularity: 0, rating: 0 }, own_dials: {}, instrument: null }
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const url = new URL(input.url, 'http://localhost')
      const json = (body: unknown) => new Response(JSON.stringify(body), { headers: { 'content-type': 'application/json' } })
      if (url.pathname === '/api/libraries/1/sonic')
        return json({
          available: true,
          dials: ['heavy', 'energy'],
          own_dials: [{ slug: 'happy', low: 'Sad', high: 'Happy', preset: true }],
          tuner_hidden: hidden,
        })
      if (url.pathname === '/api/libraries/1/radio/stations') return json([])
      return new Response(JSON.stringify({ detail: 'Not found' }), { status: 404, headers: { 'content-type': 'application/json' } })
    }),
  )
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

async function open(waitFor = 'Mood') {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <DjButton />
    </QueryClientProvider>,
  )
  fireEvent.click(screen.getByRole('button', { name: 'The station’s dials' }))
  await screen.findByRole('slider', { name: waitFor })
}

it('shows every dial in use', async () => {
  await open()
  for (const name of ['Energy', 'Heaviness', 'Popularity', 'Your rating', 'Mood'])
    expect(screen.getByRole('slider', { name })).toBeInTheDocument()
})

it('leaves off the dials the owner has, unless the station has them turned', async () => {
  hidden = ['popularity', 'rating', 'heavy']
  spec = { ...spec, dials: { energy: 0, heavy: 1, popularity: 0, rating: 0 } }
  await open()
  expect(screen.queryByRole('slider', { name: 'Popularity' })).not.toBeInTheDocument()
  expect(screen.queryByRole('slider', { name: 'Your rating' })).not.toBeInTheDocument()
  // Turned, so it can be turned back; and it stays while it is.
  const heavy = screen.getByRole('slider', { name: 'Heaviness' })
  fireEvent.change(heavy, { target: { value: '0' } })
  expect(screen.getByRole('slider', { name: 'Heaviness' })).toBeInTheDocument()
})

it('leaves off the server’s own dials too', async () => {
  hidden = ['happy']
  await open('Heaviness')
  expect(screen.queryByRole('slider', { name: 'Mood' })).not.toBeInTheDocument()
})

it('is no taller than the room above its button, and scrolls past that', async () => {
  vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockReturnValue({
    top: 700,
    bottom: 736,
    left: 400,
    right: 436,
    width: 36,
    height: 36,
    x: 400,
    y: 700,
    toJSON: () => ({}),
  })
  await open()
  const box = screen.getByRole('dialog', { name: 'The station’s dials' })
  expect(box.style.maxHeight).toBe('682px')
  expect(box.className).toContain('overflow-y-auto')
  vi.restoreAllMocks()
})
