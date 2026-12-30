import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { tuneStation } from '../player/engine'
import { DjButton } from './StationTuner'

let spec: Record<string, unknown>
let hidden: string[]
let analysed: boolean | undefined
let stations: Record<string, unknown>[]

let startedAt: number

vi.mock('../player/engine', () => ({
  usePlayer: () => ({ libraryId: 1, guestDj: null, station: { id: 4, name: 'Late', startedAt: 1, spec } }),
  getPlayerState: () => ({ station: { startedAt } }),
  setGuestDj: vi.fn(),
  tuneStation: vi.fn(),
}))

beforeEach(() => {
  hidden = []
  analysed = undefined
  stations = []
  startedAt = 1
  vi.mocked(tuneStation).mockClear()
  spec = { dj: 'bridge', dials: { energy: 0, heavy: 0, popularity: 0, crowd: 0, rating: 0 }, own_dials: {}, instrument: null }
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const url = new URL(input.url, 'http://localhost')
      const json = (body: unknown) => new Response(JSON.stringify(body), { headers: { 'content-type': 'application/json' } })
      if (url.pathname === '/api/libraries/1/sonic')
        return json({
          available: true,
          analysed,
          dials: ['heavy', 'energy'],
          own_dials: [{ slug: 'happy', low: 'Sad', high: 'Happy', preset: true }],
          tuner_hidden: hidden,
        })
      if (url.pathname === '/api/libraries/1/radio/stations') return json(stations)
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
  fireEvent.click(screen.getByRole('button', { name: 'The radio’s DJ and dials' }))
  await screen.findByRole('slider', { name: waitFor })
}

it('shows every dial in use', async () => {
  await open()
  for (const name of ['Energy', 'Heaviness', 'Popularity', 'Your rating', 'Mood'])
    expect(screen.getByRole('slider', { name })).toBeInTheDocument()
})

it('leaves off the dials the owner has, unless the station has them turned', async () => {
  hidden = ['popularity', 'rating', 'heavy']
  spec = { ...spec, dials: { energy: 0, heavy: 1, popularity: 0, crowd: 0, rating: 0 } }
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

it('keeps the way back in place, greyed out with nothing to go back to', async () => {
  stations = [{ id: 4, name: 'Late', ...spec }]
  await open()
  const back = await screen.findByRole('button', { name: 'Back to the radio’s' })
  expect(back).toBeDisabled()
  const energy = screen.getByRole('slider', { name: 'Energy' })
  fireEvent.change(energy, { target: { value: '1' } })
  expect(back).toBeEnabled()
  fireEvent.click(back)
  expect(energy).toHaveValue('0')
  expect(back).toBeInTheDocument()
  expect(back).toBeDisabled()
})

const turnEnergy = (to: string) => fireEvent.change(screen.getByRole('slider', { name: 'Energy' }), { target: { value: to } })

it('changes nothing until it’s closed, then all of it at once', async () => {
  await open()
  vi.useFakeTimers()
  turnEnergy('1')
  turnEnergy('2')
  fireEvent.change(screen.getByRole('slider', { name: 'Mood' }), { target: { value: '-1' } })
  vi.advanceTimersByTime(5000)
  vi.useRealTimers()
  expect(tuneStation).not.toHaveBeenCalled()
  fireEvent.pointerDown(document.body)
  expect(screen.queryByRole('dialog')).toBeNull()
  expect(tuneStation).toHaveBeenCalledExactlyOnceWith({
    dials: { energy: 2, heavy: 0, popularity: 0, crowd: 0, rating: 0 },
    own_dials: { happy: -1 },
  })
})

it('changes nothing when what’s turned is turned back', async () => {
  await open()
  turnEnergy('1')
  turnEnergy('0')
  fireEvent.pointerDown(document.body)
  expect(tuneStation).not.toHaveBeenCalled()
})

it('leaves another radio alone, started while it was open', async () => {
  await open()
  turnEnergy('1')
  startedAt = 2
  fireEvent.pointerDown(document.body)
  expect(tuneStation).not.toHaveBeenCalled()
})

it('changes the radio once when its window closes', async () => {
  await open()
  turnEnergy('1')
  fireEvent(window, new Event('pagehide'))
  expect(tuneStation).toHaveBeenCalledOnce()
  fireEvent.pointerDown(document.body)
  expect(tuneStation).toHaveBeenCalledOnce()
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
  const box = screen.getByRole('dialog', { name: 'The radio’s DJ and dials' })
  expect(box.style.maxHeight).toBe('682px')
  expect(box.className).toContain('overflow-y-auto')
  vi.restoreAllMocks()
})

it('moves to stay above its button as it grows', async () => {
  // The first time it opens, the dials come in after it's shown: it grows, and goes up.
  let tall = 200
  let grown: () => void = () => {}
  vi.stubGlobal(
    'ResizeObserver',
    class {
      constructor(changed: () => void) {
        grown = changed
      }
      observe() {}
      disconnect() {}
    },
  )
  const rect = (top: number, height: number, left: number, width: number) =>
    ({ top, bottom: top + height, left, right: left + width, width, height, x: left, y: top, toJSON: () => ({}) }) as DOMRect
  vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function (this: HTMLElement) {
    return this.getAttribute('role') === 'dialog' ? rect(0, tall, 0, 360) : rect(700, 36, 400, 36)
  })
  await open()
  const box = screen.getByRole('dialog', { name: 'The radio’s DJ and dials' })
  expect(box.style.top).toBe('490px')
  tall = 500
  grown()
  expect(box.style.top).toBe('190px')
  vi.restoreAllMocks()
})

it('a station with no DJ can have any of them while it plays', async () => {
  spec = { ...spec, dj: 'none' }
  await open()
  // The DJ shows as its logo; choosing it lists them all, as the DJ menu does.
  fireEvent.click(screen.getByRole('button', { name: 'DJ: No DJ. Change the DJ' }))
  expect(screen.queryByRole('slider', { name: 'Energy' })).toBeNull()
  const names = screen.getAllByRole('menuitemradio').map((o) => o.querySelector('.font-medium')?.textContent)
  expect(names).toEqual([
    'No DJ',
    'The Roadie',
    'The Stagehand',
    'The Residency',
    'The Revival Night',
    'The Encore',
    'The Groupie',
    'Energy arc',
  ])
  expect(screen.getByRole('menuitemradio', { name: /^No DJ/ })).toHaveAttribute('aria-checked', 'true')
  fireEvent.click(screen.getByRole('menuitemradio', { name: /^The Encore/ }))
  // Then the dials again, with the DJ chosen; the station changes once it's closed.
  expect(screen.getByRole('slider', { name: 'Energy' })).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'DJ: The Encore. Change the DJ' })).toBeInTheDocument()
  expect(tuneStation).not.toHaveBeenCalled()
  fireEvent.keyDown(document, { key: 'Escape' })
  expect(tuneStation).toHaveBeenCalledExactlyOnceWith({ dj: 'twofer' })
})

it('shows the station’s DJ’s logo on the button: a radio for no DJ, the dial for the energy arc', () => {
  const button = () => {
    render(
      <QueryClientProvider client={new QueryClient()}>
        <DjButton />
      </QueryClientProvider>,
    )
    return screen.getByRole('button', { name: 'The radio’s DJ and dials' })
  }
  spec = { ...spec, dj: 'groupie' }
  const withLogo = button().innerHTML
  cleanup()
  spec = { ...spec, dj: 'none' }
  const radio = button().innerHTML
  cleanup()
  spec = { ...spec, dj: 'arc' }
  const dial = button().innerHTML
  expect(radio).toContain('mask')
  expect(new Set([withLogo, radio, dial]).size).toBe(3)
})

it('greys out the DJ and the sound dials without the sound analysis, keeping what they’re set to', async () => {
  analysed = false
  spec = { ...spec, dials: { energy: 0, heavy: 1, popularity: 0, crowd: 0, rating: 0 }, own_dials: { happy: 2 } }
  await open()
  expect(await screen.findByText(/need Humpback’s sound analysis, which isn’t ready yet/)).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'DJ: The Roadie. Change the DJ' })).toBeDisabled()
  expect(screen.getByRole('slider', { name: 'Heaviness' })).toBeDisabled()
  expect(screen.getByRole('slider', { name: 'Heaviness' })).toHaveValue('1')
  expect(screen.getByRole('slider', { name: 'Mood' })).toBeDisabled()
  // (The others have more to go on than the sound.)
  expect(screen.getByRole('slider', { name: 'Energy' })).toBeEnabled()
  expect(screen.getByRole('slider', { name: 'Popularity' })).toBeEnabled()
})
