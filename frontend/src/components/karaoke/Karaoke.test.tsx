import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

const item = { item_id: 500, rating_key: 300, title: 'Glory Box', artist: 'Portishead', album: 'Dummy', album_rating_key: 202, artist_rating_key: 101, thumb: '/t/202', duration_ms: 300_000 }
const state = { serverId: 5, status: 'playing', items: [item, { ...item, item_id: 501, rating_key: 301, title: 'Roads' }], index: 0, position: 12, duration: 300 }
let time = 12
const voice = vi.fn()
vi.mock('../../player/engine', () => ({
  current: () => item,
  usePlayer: () => state,
  playingTime: () => time,
  setVoiceQuieter: (on: boolean) => voice(on),
  toggle: vi.fn(),
}))

const { Karaoke } = await import('./Karaoke')
const { openKaraoke } = await import('../../player/karaoke')

const json = (d: unknown) => new Response(JSON.stringify(d), { status: 200, headers: { 'content-type': 'application/json' } })
let lyrics: unknown
beforeEach(() => {
  time = 12
  lyrics = {
    kind: 'word',
    lines: [
      { time_ms: 11_000, text: 'Give me a reason', words: [{ time_ms: 11_000, text: 'Give ' }, { time_ms: 11_500, text: 'me ' }, { time_ms: 12_000, text: 'a ' }, { time_ms: 12_500, text: 'reason' }] },
      { time_ms: 15_000, text: 'to love you', words: [] },
    ],
  }
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const path = new URL(input.url).pathname
      if (path.endsWith('/lyrics')) return json(lyrics)
      if (path.includes('/library/artists/')) return json({ rating_key: 101, title: 'Portishead', albums: [{ rating_key: 203, title: 'Portishead', thumb: '/t/203' }] })
      return new Response('{}', { status: 404 })
    }),
  )
})
afterEach(() => {
  act(() => openKaraoke(null))
  cleanup()
  vi.unstubAllGlobals()
})

const show = () =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <Karaoke />
    </QueryClientProvider>,
  )

it('karaoke: two lines, the words filling as they’re sung; Esc leaves', async () => {
  show()
  expect(screen.queryByRole('dialog')).toBeNull()
  act(() => openKaraoke('karaoke'))
  expect(await screen.findByRole('dialog', { name: 'Karaoke' })).toBeTruthy()
  const word = await screen.findByText('me')
  expect(word.getAttribute('style')).toContain('--f: 100%') // (sung)
  expect(screen.getByText('reason').getAttribute('style')).toContain('--f: 0%') // (not yet)
  expect(screen.getByText('to love you')).toBeTruthy() // (the next line, waiting)
  // The voice quieter: an experiment, put back on leaving.
  fireEvent.click(screen.getByRole('button', { name: 'Quieter' }))
  expect(voice).toHaveBeenLastCalledWith(true)
  fireEvent.keyDown(window, { key: 'Escape' })
  expect(screen.queryByRole('dialog')).toBeNull()
  expect(voice).toHaveBeenLastCalledWith(false)
})

it('sing along, and a song with no timed lyrics', async () => {
  lyrics = { kind: 'plain', lines: [{ time_ms: null, text: 'Give me a reason', words: [] }] }
  show()
  act(() => openKaraoke('sing'))
  expect(await screen.findByText('No lyrics to sing to')).toBeTruthy()
  expect(screen.getByText('Portishead · Roads')).toBeTruthy() // (up next)
})
