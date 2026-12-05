import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, expect, it, vi } from 'vitest'
import { localDay } from '../api/today'
import { TodayCharts, TodayInMusic } from './TodayInMusic'

const TODAY = {
  day: '05-21',
  charts: ['billboard', 'se'],
  pending: false,
  library: [
    { kind: 'album', year: 1997, years: 30, title: 'OK Computer', artist: 'Radiohead', rating_key: 200, artist_key: 100, thumb: null },
    { kind: 'formed', year: 1985, years: 42, title: 'Radiohead', rating_key: 100, artist_key: 100, thumb: null },
  ],
  number_ones: [
    {
      kind: 'number_one',
      year: 2017,
      text: 'Shape of You',
      artist: 'Ed Sheeran',
      chart: 'se',
      link: 'https://en.wikipedia.org/wiki/Shape_of_You',
    },
  ],
  events: [{ kind: 'event', year: 1991, text: 'A band plays a famous concert.', link: null }],
  films: [],
}

function json(body: unknown) {
  return new Response(JSON.stringify(body), { headers: { 'content-type': 'application/json' } })
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

function shown(ui: React.ReactNode) {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>{ui}</MemoryRouter>
    </QueryClientProvider>,
  )
}

it("asks for the browser's day and shows your library's first, then music's", async () => {
  const fetch = vi.fn(async (req: Request) => (new URL(req.url).pathname === '/api/today' ? json(TODAY) : json({ id: 1, preferences: {} })))
  vi.stubGlobal('fetch', fetch)
  shown(<TodayInMusic serverId={1} />)
  expect(await screen.findByText('OK Computer')).toBeTruthy()
  const asked = fetch.mock.calls.map(([r]) => new URL(r.url)).find((u) => u.pathname === '/api/today')!
  expect(asked.searchParams.get('date')).toBe(localDay())
  expect(screen.getByText('Radiohead · Out 1997')).toBeTruthy()
  expect(screen.getByText('Formed 1985')).toBeTruthy()
  // A round anniversary stands out.
  expect(screen.getByText('30 years').className).toContain('text-accent')
  expect(screen.getByText('42 years').className).not.toContain('text-accent')
  expect(screen.getByText('OK Computer').closest('a')!.getAttribute('href')).toBe('/library/albums/200')
  expect(screen.getByText('Shape of You').closest('a')!.getAttribute('href')).toBe('https://en.wikipedia.org/wiki/Shape_of_You')
  expect(screen.getByText('Ed Sheeran · Sverigetopplistan')).toBeTruthy()
  expect(screen.getByText('A band plays a famous concert.')).toBeTruthy()
  expect(screen.queryByText('Films out on this day')).toBeNull()
  expect(screen.getByText('Wikipedia')).toBeTruthy()
})

it('says when it is still looking', async () => {
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => json({ ...TODAY, library: [], number_ones: [], events: [], pending: true })),
  )
  shown(<TodayInMusic serverId={1} />)
  expect(await screen.findByText(/Looking up today in music history/)).toBeTruthy()
})

it("saves the person's charts", async () => {
  const sent: unknown[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (req: Request) => {
      if (req.method === 'PUT') {
        sent.push(await req.json())
        return json({ id: 1, preferences: sent.at(-1) })
      }
      return json({ id: 1, preferences: { today_charts: ['billboard', 'uk', 'se'] } })
    }),
  )
  shown(<TodayCharts />)
  const uk = await screen.findByRole('switch', { name: 'UK Singles Chart' })
  await waitFor(() => expect(uk.getAttribute('aria-checked')).toBe('true'))
  fireEvent.click(uk)
  await waitFor(() => expect(sent.length).toBe(1))
  expect((sent[0] as { today_charts: string[] }).today_charts).toEqual(['billboard', 'se'])
})
