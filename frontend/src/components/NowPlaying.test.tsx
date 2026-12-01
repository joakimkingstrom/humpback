import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

const titles = ['Airbag', 'Paranoid Android', 'Karma Police']
const item = (i: number) => ({
  item_id: 500 + i, rating_key: 300 + i, title: titles[i], artist: 'Radiohead', album: 'OK Computer', album_rating_key: 200,
  artist_rating_key: 100, duration_ms: 200_000, thumb: null, codec: 'flac', container: 'flac', bitrate: 900, sampling_rate: 44100,
  bit_depth: 16, loudness: -9, gain: -3, peak: 1, start_ramp: [], end_ramp: [],
})
const json = (d: unknown) => new Response(JSON.stringify(d), { headers: { 'content-type': 'application/json' } })

beforeEach(() => {
  vi.resetModules()
  localStorage.clear()
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const url = new URL(input.url).pathname
      if (url.endsWith('/timeline')) return new Response(null, { status: 204 })
      if (url.endsWith('/lyrics')) return json({ kind: 'synced', lines: [{ time_ms: 0, text: 'In the next world war', words: [] }, { time_ms: 4000, text: 'In a jackknifed juggernaut', words: [] }] })
      if (url.includes('/library/albums/')) return json({ rating_key: 200, title: 'OK Computer', summary: 'The third album.', tracks: titles.map((t, i) => ({ rating_key: 300 + i, title: t, original_title: null, duration_ms: 200_000 })) })
      if (url.includes('/library/artists/')) return json({ rating_key: 100, title: 'Radiohead', country: null, summary: 'An English band.', similar: [] })
      if (url.includes('/auth/me')) return json({ preferences: {} })
      return json({ queue_id: 77, version: 1, selected_item_id: 500, total: 3, shuffled: false, items: titles.map((_, i) => item(i)) })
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

it('opens full screen: the song, its track list, About and the lyrics; Esc closes', async () => {
  const { NowPlaying } = await import('./NowPlaying')
  const engine = await import('../player/engine')
  const view = await import('../player/nowPlaying')
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <NowPlaying />
      </MemoryRouter>
    </QueryClientProvider>,
  )
  await act(() => engine.start(5, { kind: 'album', key: 200 }, 'OK Computer'))
  expect(screen.queryByRole('dialog', { name: 'Now playing' })).not.toBeInTheDocument()
  act(() => view.openNowPlaying())
  const dialog = screen.getByRole('dialog', { name: 'Now playing' })
  expect(within(dialog).getByRole('heading', { name: 'Airbag' })).toBeInTheDocument()
  expect(within(dialog).getByText('Playing from OK Computer')).toBeInTheDocument()
  expect(await within(dialog).findByText('LYRICS')).toBeInTheDocument() // (line-synced)

  // The cover turns over to the album's songs; one plays at a click.
  fireEvent.click(within(dialog).getByRole('button', { name: 'Show the track list' }))
  await act(async () => fireEvent.click(await within(dialog).findByRole('button', { name: /Karma Police/ })))
  expect(engine.getPlayerState().index).toBe(2)

  // About, and the lyrics.
  fireEvent.click(within(dialog).getByRole('button', { name: 'About and lyrics' }))
  expect(await screen.findByText('An English band.')).toBeInTheDocument()
  expect(screen.getByText('The third album.')).toBeInTheDocument()
  fireEvent.click(screen.getByRole('tab', { name: 'Lyrics' }))
  expect(await screen.findByRole('button', { name: 'In a jackknifed juggernaut' })).toBeInTheDocument()

  // Esc: the panel first, then the view.
  fireEvent.keyDown(document, { key: 'Escape' })
  expect(screen.queryByRole('tab', { name: 'Lyrics' })).not.toBeInTheDocument()
  fireEvent.keyDown(document, { key: 'Escape' })
  expect(screen.queryByRole('dialog', { name: 'Now playing' })).not.toBeInTheDocument()
})
