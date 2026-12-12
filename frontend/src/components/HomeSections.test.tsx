import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { LatestRatings, UpcomingGigs } from './HomeSections'

const gig = (
  id: number,
  artist: string,
  extra: { starred?: boolean; got_ticket?: boolean; start_date?: string; end_date?: string } = {},
) => ({
  id,
  ids: [id],
  source: 'jambase',
  sources: ['jambase'],
  starred: false,
  got_ticket: false,
  tickets: [],
  name: `${artist} at Debaser`,
  festival: false,
  start_date: '2027-03-04',
  start_time: '20:00',
  end_date: null,
  status: 'scheduled',
  venue: 'Debaser',
  city: 'Stockholm',
  region: null,
  country: 'SE',
  distance_km: 2,
  first_seen_at: '2026-11-01T00:00:00Z',
  is_new: false,
  price_min: null,
  price_max: null,
  currency: null,
  ticket_url: null,
  seller: null,
  page_url: null,
  artists: [{ name: artist, headliner: true, library_id: 1, rating_key: id }],
  performers: [{ name: artist, headliner: true }],
  ...extra,
})

function serve(starred: unknown[], all: unknown[]) {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const url = new URL(input.url)
      const json = (body: unknown) => new Response(JSON.stringify(body), { headers: { 'content-type': 'application/json' } })
      if (url.pathname === '/api/live/settings') return json({ place_name: 'Stockholm, Sweden', latitude: 59.3, longitude: 18.1 })
      if (url.pathname === '/api/live/shows')
        return json({ shows: url.searchParams.get('starred') === 'true' ? starred : all, artists: [], venues: [] })
      return json({})
    }),
  )
}

const wrap = () =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <UpcomingGigs libraryId={1} />
      </MemoryRouter>
    </QueryClientProvider>,
  )

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe('UpcomingGigs', () => {
  it("shows the gigs you've got tickets for first", async () => {
    const radiohead = gig(1, 'Radiohead', { starred: true, got_ticket: true })
    const massive = gig(2, 'Massive Attack', { starred: true }) // starred, no ticket
    serve([radiohead, massive], [radiohead, massive, gig(3, 'Portishead')])
    wrap()
    expect(await screen.findByText("Gigs you've got tickets for")).toBeInTheDocument()
    expect(screen.getByText('Radiohead')).toBeInTheDocument()
    expect(screen.queryByText('Massive Attack')).not.toBeInTheDocument()
    expect(screen.queryByText('Portishead')).not.toBeInTheDocument()
  })

  it("leaves out gigs you've got tickets for that have happened", async () => {
    const past = gig(1, 'Radiohead', { starred: true, got_ticket: true, start_date: '2020-05-01' })
    const festival = gig(2, 'Massive Attack', { starred: true, got_ticket: true, start_date: '2020-05-01', end_date: '2999-01-01' })
    serve([past, festival], [gig(3, 'Portishead')])
    wrap()
    expect(await screen.findByText('Massive Attack')).toBeInTheDocument() // still on
    expect(screen.queryByText('Radiohead')).not.toBeInTheDocument()
  })

  it('falls back to the gigs coming up when the only ticketed gig has happened', async () => {
    const past = gig(1, 'Radiohead', { starred: true, got_ticket: true, start_date: '2020-05-01' })
    serve([past], [gig(3, 'Portishead')])
    wrap()
    expect(await screen.findByText('Gigs coming up')).toBeInTheDocument()
    expect(screen.queryByText('Radiohead')).not.toBeInTheDocument()
  })

  it('shows the gigs coming up when you have no tickets', async () => {
    serve([gig(2, 'Massive Attack', { starred: true })], [gig(3, 'Portishead')])
    wrap()
    expect(await screen.findByText('Gigs coming up')).toBeInTheDocument()
    expect(await screen.findByText('Portishead')).toBeInTheDocument()
  })
})

describe('LatestRatings', () => {
  const ratings = Array.from({ length: 20 }, (_, i) => ({
    rating_key: 300 + i,
    kind: 'track',
    title: `Song ${i}`,
    subtitle: 'Radiohead · OK Computer',
    thumb: null,
    user_rating: 8,
    rated_at: null,
    link_key: 200,
    undo_to: null,
    undoable: false,
  }))
  const show = () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => new Response(JSON.stringify({ items: ratings, total: 20 }), { headers: { 'content-type': 'application/json' } })),
    )
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter>
          <LatestRatings libraryId={1} />
        </MemoryRouter>
      </QueryClientProvider>,
    )
  }

  it('shows six when there is no more room', async () => {
    show()
    expect(await screen.findByText('Song 5')).toBeInTheDocument()
    expect(screen.queryByText('Song 6')).not.toBeInTheDocument()
  })

  it('fills a taller card with as many as fit whole', async () => {
    // The card's list area is 500 px tall (beside a longer card); a row is 44 px, 8 px apart.
    vi.spyOn(HTMLElement.prototype, 'clientHeight', 'get').mockReturnValue(500)
    vi.spyOn(HTMLElement.prototype, 'offsetHeight', 'get').mockReturnValue(44)
    show()
    expect(await screen.findByText('Song 8')).toBeInTheDocument() // 9 fit: 9 × 44 + 8 × 8 = 460
    expect(screen.queryByText('Song 9')).not.toBeInTheDocument()
  })
})
