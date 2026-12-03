import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, cleanup, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import type { TvState } from '../player/tv'
import { TvPage } from './TvPage'

const json = (d: unknown) => new Response(JSON.stringify(d), { status: 200, headers: { 'content-type': 'application/json' } })
beforeEach(() => {
  vi.stubGlobal('fetch', vi.fn(async () => json({ albums: [] })))
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const item = { item_id: 1, rating_key: 300, title: 'Walk on the Mild Side', artist: 'Satin Tube', album: 'Grate Slowly and See', thumb: null, artist_rating_key: 100, album_rating_key: 200 }
const lines = [{ t: 0, e: 4, text: 'Took the long way round', words: [] }]

it('shows what the player plays, then karaoke, as the player tells it', async () => {
  const player = new BroadcastChannel('plekstender-tv')
  const hellos: string[] = []
  player.onmessage = (e) => hellos.push(e.data.type)
  render(
    <QueryClientProvider client={new QueryClient()}>
      <TvPage />
    </QueryClientProvider>,
  )
  expect(screen.getByText(/Waiting for the player/)).toBeTruthy()
  await vi.waitFor(() => expect(hellos).toContain('hello'))

  const say = (over: Partial<TvState>) =>
    act(() => player.postMessage({ type: 'state', state: { serverId: 5, item, position: 1, duration: 200, playing: true, sentAt: Date.now(), karaoke: null, ...over } }))
  say({})
  expect(await screen.findByText('Walk on the Mild Side')).toBeTruthy()
  expect(screen.getByText('Satin Tube · Grate Slowly and See')).toBeTruthy()
  say({ karaoke: { mode: 'karaoke', lines, byWord: false, nudge: 0, size: 1 } })
  expect(await screen.findByText('Took the long way round')).toBeTruthy()
  player.close()
})
