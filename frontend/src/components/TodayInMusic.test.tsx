import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, expect, it, vi } from 'vitest'
import { localDay } from '../api/today'
import { TodayCharts, TodayMore, TodayNumberOnes, TodayPeople, TodayReleases } from './TodayInMusic'
import { RoomOf } from './widgetRoom'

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
      album_key: null,
      artist_key: null,
    },
    {
      kind: 'number_one',
      year: 1997,
      text: 'Paranoid Android',
      artist: 'Radiohead',
      chart: 'billboard',
      link: null,
      album_key: 200,
      artist_key: 100,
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

it("asks for the browser's day; each widget shows its own", async () => {
  const fetch = vi.fn(async (req: Request) => (new URL(req.url).pathname === '/api/today' ? json(TODAY) : json({ id: 1, preferences: {} })))
  vi.stubGlobal('fetch', fetch)
  shown(
    <>
      <TodayReleases libraryId={1} />
      <TodayPeople libraryId={1} />
      <TodayNumberOnes libraryId={1} />
      <TodayMore libraryId={1} />
    </>,
  )
  const released = await screen.findByRole('list', { name: 'Released on this day' })
  const asked = fetch.mock.calls.map(([r]) => new URL(r.url)).find((u) => u.pathname === '/api/today')!
  expect(asked.searchParams.get('date')).toBe(localDay())
  // (One question for all four.)
  expect(fetch.mock.calls.filter(([r]) => new URL(r.url).pathname === '/api/today')).toHaveLength(1)
  expect(within(released).getByText('Radiohead · Out 1997')).toBeTruthy()
  expect(within(released).queryByText('Formed 1985')).toBeNull()
  expect(within(screen.getByRole('list', { name: 'Births and deaths' })).getByText('Formed 1985')).toBeTruthy()
  // A round anniversary stands out.
  expect(screen.getByText('30 years').className).toContain('text-accent')
  expect(screen.getByText('42 years').className).not.toContain('text-accent')
  expect(screen.getByText('OK Computer').closest('a')!.getAttribute('href')).toBe('/library/albums/200')
  // Number ones: to Wikipedia, or to your library when they're in it.
  const ones = screen.getByRole('list', { name: 'Number ones' })
  expect(within(ones).getByText('Shape of You').closest('a')!.getAttribute('href')).toBe('https://en.wikipedia.org/wiki/Shape_of_You')
  expect(within(ones).getByRole('link', { name: 'Paranoid Android' }).getAttribute('href')).toBe('/library/albums/200')
  expect(within(ones).getByRole('link', { name: 'Radiohead' }).getAttribute('href')).toBe('/library/artists/100')
  expect(within(ones).queryByRole('link', { name: 'Ed Sheeran' })).toBeNull()
  expect(screen.getByText('A band plays a famous concert.')).toBeTruthy()
  expect(screen.queryByText('Films about music')).toBeNull()
  expect(screen.getAllByText('Wikipedia').length).toBeGreaterThan(0)
})

it('says when it is still looking', async () => {
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => json({ ...TODAY, library: [], number_ones: [], events: [], pending: true })),
  )
  shown(<TodayMore libraryId={1} />)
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

it('goes sideways where the widget is wider than a third: a column for each year', async () => {
  const day = {
    ...TODAY,
    number_ones: [
      {
        kind: 'number_one',
        year: 2016,
        text: 'Black Beatles',
        artist: 'Rae Sremmurd',
        chart: 'billboard',
        link: null,
        album_key: null,
        artist_key: null,
      },
      { kind: 'number_one', year: 2016, text: 'Call on Me', artist: 'Starley', chart: 'se', link: null, album_key: null, artist_key: null },
      {
        kind: 'number_one',
        year: 2006,
        text: 'I Wanna Love You',
        artist: 'Akon',
        chart: 'billboard',
        link: null,
        album_key: null,
        artist_key: null,
      },
    ],
    films: [{ kind: 'film', year: 1991, text: 'A Film About a Band', link: null }],
  }
  vi.stubGlobal(
    'fetch',
    vi.fn(async (req: Request) => (new URL(req.url).pathname === '/api/today' ? json(day) : json({ id: 1, preferences: {} }))),
  )
  // Two thirds of the page.
  shown(
    <RoomOf.Provider value={{ width: 900, height: 400, share: 0.66 }}>
      <TodayNumberOnes libraryId={1} />
      <TodayMore libraryId={1} />
      <TodayReleases libraryId={1} />
    </RoomOf.Provider>,
  )
  const years = await screen.findByRole('list', { name: 'Number ones' })
  const columns = within(years).getAllByRole('listitem', { name: /^\d{4}$/ })
  expect(columns.map((c) => c.getAttribute('aria-label'))).toEqual(['2016', '2006'])
  // The year heads its column (with how long ago); the lines under it don't say it again.
  expect(within(columns[0]).getByRole('heading').textContent).toMatch(/^2016\d+ years ago$/)
  expect(within(columns[0]).getByText('Black Beatles')).toBeTruthy()
  expect(within(columns[0]).getByText('Call on Me')).toBeTruthy()
  expect(within(columns[1]).getByText('I Wanna Love You')).toBeTruthy()
  // On this day in music: a year's film under its events, marked as one.
  const more = screen.getByRole('list', { name: 'On this day in music' })
  const y1991 = within(more).getByRole('listitem', { name: '1991' })
  expect(within(y1991).getByText('A band plays a famous concert.')).toBeTruthy()
  expect(within(y1991).getByText('Film')).toBeTruthy()
  // Your library's: the column says the year, so the line just says what (and no pill).
  const released = screen.getByRole('list', { name: 'Released on this day' })
  expect(within(released).getByText('Radiohead')).toBeTruthy()
  expect(within(released).queryByText('30 years')).toBeNull()
})

it('stays a list at a third of the page', async () => {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (req: Request) => (new URL(req.url).pathname === '/api/today' ? json(TODAY) : json({ id: 1, preferences: {} }))),
  )
  shown(
    <RoomOf.Provider value={{ width: 480, height: 400, share: 0.32 }}>
      <TodayNumberOnes libraryId={1} />
    </RoomOf.Provider>,
  )
  const list = await screen.findByRole('list', { name: 'Number ones' })
  expect(within(list).queryByRole('heading')).toBeNull()
  expect(within(list).getByText('2017')).toBeTruthy()
})
