import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, expect, it, vi } from 'vitest'
import type { QueueItem } from '../api/player'
import type { PlayerState } from '../player/engine'
import { LyricsView } from './AboutLyrics'

const json = (d: unknown, status = 200) => new Response(JSON.stringify(d), { status, headers: { 'content-type': 'application/json' } })
const none = { kind: 'none', lines: [], instrumental: false }

function show(found: (itemKey: number) => Response) {
  const calls: string[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const url = new URL(input.url).pathname
      calls.push(`${input.method} ${url}`)
      if (url.endsWith('/lyrics/search')) return found(Number(url.split('/').at(-3)))
      return json(none)
    }),
  )
  const view = (itemKey: number) => (
    <QueryClientProvider client={qc}>
      <MemoryRouter>
        <LyricsView libraryId={5} item={{ item_key: itemKey } as QueueItem} player={{ position: 0 } as PlayerState} />
      </MemoryRouter>
    </QueryClientProvider>
  )
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const r = render(view(300))
  return { calls, view, rerender: r.rerender }
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it('with no lyrics, searches for them, and shows what’s found', async () => {
  const { calls } = show(() => json({ kind: 'plain', lines: [{ time_ms: null, text: 'Rain down', words: [] }], instrumental: false }))
  expect(await screen.findByText('No lyrics found.')).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Search for lyrics' }))
  expect(await screen.findByText('Rain down')).toBeInTheDocument()
  expect(calls).toContain('POST /api/libraries/5/player/tracks/300/lyrics/search')
})

it('says when LRCLIB has none, or lists the track as instrumental, and why a search failed', async () => {
  const { view, rerender } = show((key) =>
    key === 300
      ? json(none)
      : key === 301
        ? json({ ...none, instrumental: true })
        : json({ detail: 'LRCLIB is turned off (Settings → Services → Music).' }, 409),
  )
  fireEvent.click(await screen.findByRole('button', { name: 'Search for lyrics' }))
  expect(await screen.findByText('LRCLIB has no lyrics for it either.')).toBeInTheDocument()
  // Another track: its own button again.
  rerender(view(301))
  fireEvent.click(await screen.findByRole('button', { name: 'Search for lyrics' }))
  expect(await screen.findByText('No lyrics: LRCLIB lists it as instrumental.')).toBeInTheDocument()
  rerender(view(302))
  fireEvent.click(await screen.findByRole('button', { name: 'Search for lyrics' }))
  expect(await screen.findByText(/LRCLIB is turned off/)).toBeInTheDocument()
})
