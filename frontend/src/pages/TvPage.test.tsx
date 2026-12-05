import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import type { TvState } from '../player/tv'
import { TvPage } from './TvPage'

const json = (d: unknown) => new Response(JSON.stringify(d), { status: 200, headers: { 'content-type': 'application/json' } })
beforeEach(() => {
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => json({ albums: [] })),
  )
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const item = {
  item_id: 1,
  rating_key: 300,
  title: 'Walk on the Mild Side',
  artist: 'Satin Tube',
  album: 'Grate Slowly and See',
  thumb: null,
  artist_rating_key: 100,
  album_rating_key: 200,
}
const lines = [{ t: 0, e: 4, text: 'Took the long way round', words: [] }]

it('shows what the player plays, then karaoke, as the player tells it', async () => {
  const player = new BroadcastChannel('plekstender-tv')
  const hellos: string[] = []
  const asked: unknown[] = []
  player.onmessage = (e) => {
    hellos.push(e.data.type)
    if (e.data.type === 'karaoke') asked.push(e.data.mode)
  }
  render(
    <QueryClientProvider client={new QueryClient()}>
      <TvPage />
    </QueryClientProvider>,
  )
  expect(screen.getByText(/Waiting for the player/)).toBeTruthy()
  await vi.waitFor(() => expect(hellos).toContain('hello'))

  const say = (over: Partial<TvState>) =>
    act(() =>
      player.postMessage({
        type: 'state',
        state: { serverId: 5, item, position: 1, duration: 200, playing: true, sentAt: Date.now(), karaoke: null, ...over },
      }),
    )
  say({})
  expect(await screen.findByText('Walk on the Mild Side')).toBeTruthy()
  expect(screen.getByText('Satin Tube · Grate Slowly and See')).toBeTruthy()
  say({ karaoke: { mode: 'karaoke', lines, byWord: false, nudge: 0, size: 1 } })
  expect(await screen.findByText('Took the long way round')).toBeTruthy()
  // Its own switch: it asks the player's window for sing-along, or what's playing.
  expect(screen.getByRole('radio', { name: 'Karaoke' })).toHaveAttribute('aria-checked', 'true')
  fireEvent.click(screen.getByRole('radio', { name: 'Sing-along' }))
  fireEvent.click(screen.getByRole('radio', { name: 'Now playing' }))
  await vi.waitFor(() => expect(asked).toEqual(['sing', null]))
  player.close()
})
