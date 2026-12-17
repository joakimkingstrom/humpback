import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, expect, it, vi } from 'vitest'

let playing = 300
vi.mock('../player/engine', () => ({
  usePlayer: () => ({ libraryId: 5, position: 0 }),
  current: () => ({ item_key: playing }),
  seek: vi.fn(),
}))

const json = (d: unknown) => new Response(JSON.stringify(d), { headers: { 'content-type': 'application/json' } })
const none = { kind: 'none', lines: [], instrumental: false, look_up: false }

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it('looks up the playing track’s lyrics by itself, once, when they’re worth asking for', async () => {
  const { LookUpLyrics, LyricsView } = await import('./AboutLyrics')
  const searched: string[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const url = new URL(input.url).pathname
      const key = Number(url.split('/').at(url.endsWith('/search') ? -3 : -2))
      if (url.endsWith('/search')) {
        searched.push(String(key))
        return json({ kind: 'plain', lines: [{ time_ms: null, text: 'Rain down', words: [] }], instrumental: false, look_up: false })
      }
      // 300: not asked yet; 301: asked lately, and LRCLIB had none.
      return json({ ...none, look_up: key === 300 })
    }),
  )
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const view = () => (
    <QueryClientProvider client={qc}>
      <MemoryRouter>
        <LookUpLyrics />
        <LyricsView libraryId={5} item={{ item_key: playing } as never} player={{ position: 0 } as never} />
      </MemoryRouter>
    </QueryClientProvider>
  )
  const { rerender } = render(view())
  // What's found shows in the lyrics.
  expect(await screen.findByText('Rain down')).toBeInTheDocument()
  expect(searched).toEqual(['300'])
  rerender(view())
  playing = 301
  rerender(view())
  expect(await screen.findByRole('button', { name: 'Search for lyrics' })).toBeInTheDocument()
  expect(searched).toEqual(['300'])
})
