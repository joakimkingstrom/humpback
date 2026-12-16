import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { followCount, formatPrice } from '../live'
import { LivePage } from './LivePage'

const base = {
  place_name: null as string | null,
  latitude: null as number | null,
  longitude: null as number | null,
  radius_km: 100,
  top_percent: 10,
  period_months: null as number | null,
  listened_artists: 40,
  followed_artists: 4,
  refresh_status: null as string | null,
  refresh_error: null,
  refreshed_at: null as string | null,
  refresh_available_at: null,
  source_ready: true,
  sources: ['jambase', 'ticketmaster'],
  datathistle_at: null as string | null,
  datathistle_error: null as string | null,
}
const placed = {
  ...base,
  place_name: 'Stockholm, Sweden',
  latitude: 59.33,
  longitude: 18.07,
  refresh_status: 'done',
  refreshed_at: '2026-11-19T05:20:00Z',
}
const concert = {
  id: 1,
  ids: [1, 3],
  source: 'jambase',
  sources: ['jambase', 'ticketmaster'],
  starred: false,
  got_ticket: false,
  tickets: [
    { source: 'jambase', url: 'https://www.ticketmaster.se/event/radiohead', seller: 'Ticketmaster', is_ticket: true },
    { source: 'ticketmaster', url: 'https://www.ticketmaster.se/event/A1', seller: 'Ticketmaster', is_ticket: true },
    { source: 'calendar', url: 'https://www.songkick.com/concerts/42-radiohead', seller: null, is_ticket: false },
  ],
  name: 'Radiohead at Avicii Arena',
  festival: false,
  start_date: '2027-03-04',
  start_time: '19:30',
  end_date: null,
  status: 'scheduled',
  venue: 'Avicii Arena',
  city: 'Stockholm',
  region: null,
  country: 'SE',
  distance_km: 4.1,
  first_seen_at: new Date(Date.now() - 2 * 86_400_000).toISOString(),
  is_new: true,
  price_min: 650,
  price_max: 1295,
  currency: 'SEK',
  ticket_url: 'https://www.ticketmaster.se/event/radiohead',
  seller: 'Ticketmaster',
  page_url: 'https://www.jambase.com/show/radiohead',
  artists: [{ name: 'Radiohead', headliner: true, library_id: 1, item_key: 100 }],
  performers: [
    { name: 'Radiohead', headliner: true },
    { name: 'Support Act', headliner: false },
  ],
}
const festival = {
  ...concert,
  id: 2,
  ids: [2],
  is_new: false,
  sources: ['jambase'],
  starred: true,
  got_ticket: false,
  tickets: [{ source: 'jambase', url: 'https://www.jambase.com/show/radiohead', seller: null, is_ticket: false }],
  name: 'Way Out West 2027',
  festival: true,
  start_date: '2027-08-12',
  start_time: null,
  end_date: '2027-08-14',
  status: 'postponed',
  ticket_url: null,
  artists: [{ name: 'Portishead', headliner: true, library_id: 1, item_key: 101 }],
  performers: [{ name: 'Portishead', headliner: true }],
}

let settings: typeof base = base
let feeds: Record<string, unknown>[] = []
let calendarMade: string | null = null
let hidden = new Set<number>()
/** Nothing found in the past week: the New filter lists no gigs. */
let nothingNew = false
let fetchMock: ReturnType<typeof vi.fn<(input: Request | string, init?: RequestInit) => Promise<Response>>>

beforeEach(() => {
  settings = base
  feeds = []
  hidden = new Set()
  nothingNew = false
  festival.got_ticket = false
  fetchMock = vi.fn<(input: Request | string, init?: RequestInit) => Promise<Response>>(async (input) => {
    const request = typeof input === 'string' ? null : input
    const url = new URL(typeof input === 'string' ? input : input.url, 'http://localhost')
    const json = (body: unknown, status = 200) =>
      new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })
    switch (url.pathname) {
      case '/api/auth/me':
        return json({ id: 1, username: 'owner', email: null, thumb_url: null, is_admin: true })
      case '/api/libraries':
        return json([
          {
            id: 1,
            machine_identifier: 'm',
            name: 'Home',
            is_owner: true,
            approved: true,
            connection_kind: 'local',
            kind: 'own',
            music_section_keys: ['3'],
          },
        ])
      case '/api/live/settings':
        if (request?.method === 'PUT') {
          const body = await request.clone().json()
          return json({ ...placed, ...body, refresh_status: 'queued', refreshed_at: null })
        }
        return json(settings)
      case '/api/live/listened':
        return json({ listened_artists: url.searchParams.get('period_months') ? 12 : 40 })
      case '/api/live/tickets':
        festival.got_ticket = (await request!.clone().json()).got_ticket
        return new Response(null, { status: 204 })
      case '/api/live/shows/2/playlist':
        return json({ playlist_id: 9, songs: 12, missing: 2 })
      case '/api/live/stars':
        return new Response(null, { status: 204 })
      case '/api/live/hidden': {
        const body = await request!.clone().json()
        for (const id of body.ids) {
          if (body.hidden) hidden.add(id)
          else hidden.delete(id)
        }
        return new Response(null, { status: 204 })
      }
      case '/api/live/calendar':
        if (request?.method === 'POST') {
          calendarMade = '2026-11-23T10:00:00Z'
          return json({
            exists: true,
            created_at: calendarMade,
            url: 'https://humpback.example/api/live/calendar/secret-token-1234567890.ics',
          })
        }
        return json({ exists: calendarMade !== null, created_at: calendarMade, url: null })
      case '/api/live/feeds':
        if (request?.method === 'POST') {
          const { url: added } = await request.clone().json()
          if (new URL(added).hostname !== 'www.songkick.com') return json({ detail: 'That address isn’t a calendar (iCal) file.' }, 422)
          feeds.push({ id: 9, host: 'songkick.com', name: 'Songkick: tracked artists', fetched_at: null, error: null, show_count: null })
          return json(feeds.at(-1), 201)
        }
        return json(feeds)
      case '/api/live/places':
        return json([{ name: 'Stockholm, Stockholm County, Sweden', latitude: 59.33, longitude: 18.07, country: 'SE' }])
      case '/api/live/shows': {
        const artist = url.searchParams.get('artist')
        const shown = (s: { ids: number[] }) => !s.ids.some((id) => hidden.has(id))
        const shows = [concert, festival].filter((s) => shown(s) && (!artist || s.artists.some((a) => a.name === artist)))
        const venue = url.searchParams.get('venue')
        if (url.searchParams.get('new')) shows.splice(0, shows.length, ...shows.filter((s) => s.is_new && !nothingNew))
        // As the server does: the filters' lists count only the gigs the filters let through.
        return json({
          shows: shows.filter((s) => !venue || s.venue === venue),
          artists: shows.length
            ? [
                { name: 'Radiohead', shows: 1 },
                { name: 'Portishead', shows: 1 },
              ]
            : [],
          venues: shows.length ? [{ name: 'Avicii Arena', city: 'Stockholm', shows: 2 }] : [],
          hidden: [concert, festival].filter((s) => !shown(s)).map((s) => ({ ...s, hidden: true })),
        })
      }
      default:
        return json({ detail: 'Not found' }, 404)
    }
  })
  vi.stubGlobal('fetch', fetchMock)
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

function renderPage(path = '/gigs') {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[path]}>
        <LivePage />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

function requestsTo(path: string) {
  return fetchMock.mock.calls
    .map(([input]) => input)
    .filter((input): input is Request => typeof input !== 'string' && new URL(input.url).pathname === path)
}

describe('LivePage', () => {
  it('formats ticket prices', () => {
    expect(formatPrice(0, 0, 'GBP')).toBe('Free')
    expect(formatPrice(null, null, 'GBP')).toBeNull()
    expect(formatPrice(12, 12, 'GBP')).toBe(
      new Intl.NumberFormat(undefined, { style: 'currency', currency: 'GBP', maximumFractionDigits: 0, minimumFractionDigits: 0 }).format(
        12,
      ),
    )
    expect(formatPrice(8.5, 12, 'GBP')).toMatch(/8\.50.+12\.00/)
  })

  it('counts the artists to follow like the server', () => {
    expect([0, 1, 9, 25, 5000].map((n) => followCount(n, 10))).toEqual([0, 1, 1, 3, 500])
  })

  it('sets up a place, a distance and the artists to follow', async () => {
    renderPage()
    expect(await screen.findByText('Your 4 most played of the 40 artists you’ve played in all time.')).toBeInTheDocument()
    fireEvent.change(screen.getByRole('searchbox', { name: 'Search for a city' }), { target: { value: 'Stock' } })
    fireEvent.click(await screen.findByRole('button', { name: 'Stockholm, Stockholm County, Sweden' }))
    fireEvent.change(screen.getByRole('slider'), { target: { value: '25' } })
    expect(screen.getByText('Your 10 most played of the 40 artists you’ve played in all time.')).toBeInTheDocument()
    // The past 6 months instead of all time.
    fireEvent.click(screen.getByRole('button', { name: /^Most played over/ }))
    fireEvent.click(screen.getByRole('option', { name: 'The past…' }))
    fireEvent.change(screen.getByRole('spinbutton', { name: 'How many' }), { target: { value: '6' } })
    fireEvent.click(screen.getByRole('button', { name: /^Months or years/ }))
    fireEvent.click(screen.getByRole('option', { name: 'months' }))
    expect(await screen.findByText('Your 3 most played of the 12 artists you’ve played in the past 6 months.')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Save' }))
    await vi.waitFor(async () => {
      const [put] = requestsTo('/api/live/settings').filter((r) => r.method === 'PUT')
      expect(await put.clone().json()).toEqual({
        place_name: 'Stockholm, Stockholm County, Sweden',
        latitude: 59.33,
        longitude: 18.07,
        radius_km: 100,
        top_percent: 25,
        period_months: 6,
      })
    })
    expect(await screen.findByText('Looking up gigs…', { selector: 'p[aria-live]' })).toBeInTheDocument()
  })

  it('lists upcoming shows with ticket links, the JamBase credit, and an artist filter', async () => {
    settings = placed
    renderPage()
    const row = (await screen.findByRole('link', { name: 'Radiohead' })).closest('li')!
    expect(screen.getByRole('link', { name: 'Radiohead' })).toHaveAttribute('href', '/library/artists/100')
    expect(within(row).getByText('with Support Act')).toBeInTheDocument()
    expect(within(row).getByText(/Avicii Arena · Stockholm · .* · 19:30/)).toBeInTheDocument()
    expect(within(row).getByText('4 km away')).toBeInTheDocument()
    expect(within(row).getByText('New')).toHaveAttribute('title', expect.stringMatching(/^First found/))
    expect(within(row).getByText(formatPrice(650, 1295, 'SEK')!.replace(/\s/g, ' '))).toBeInTheDocument()
    const tickets = within(row).getByRole('link', { name: 'Tickets' })
    expect(tickets).toHaveAttribute('href', 'https://www.ticketmaster.se/event/radiohead')
    expect(tickets).toHaveAttribute('rel', 'nofollow noopener noreferrer')
    // No ticket link: the JamBase page instead; a postponed show says so.
    expect(screen.getByRole('link', { name: 'Details' })).toHaveAttribute('href', 'https://www.jambase.com/show/radiohead')
    expect(screen.getByText('Postponed')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Powered by JamBase' })).toHaveAttribute('href', 'https://www.jambase.com')
    expect(screen.getByRole('link', { name: 'Gigs also from Ticketmaster' })).toBeInTheDocument()
    // Found by both sources: Ticketmaster’s own link too.
    expect(within(row).getByRole('link', { name: 'Also on Ticketmaster' })).toHaveAttribute('href', 'https://www.ticketmaster.se/event/A1')
    // From a calendar link: named after the site (a Songkick calendar).
    expect(within(row).getByRole('link', { name: 'Songkick' })).toHaveAttribute('href', 'https://www.songkick.com/concerts/42-radiohead')
    // A starred show can be added to a calendar by hand.
    expect(screen.getByRole('link', { name: 'Add to calendar' })).toHaveAttribute('href', '/api/live/shows/2.ics')
    // Only starred shows offer "Got a ticket?".
    expect(within(row).queryByRole('button', { name: /Got a ticket\?/ })).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /Got a ticket\?/ }))
    const pill = await screen.findByRole('button', { name: '🎟 Got a ticket' })
    await vi.waitFor(async () => {
      const put = requestsTo('/api/live/tickets').at(-1)
      expect(put && (await put.clone().json())).toEqual({ ids: [2], got_ticket: true })
    })
    // The pill asks before taking it back.
    fireEvent.click(pill)
    const confirm = await screen.findByRole('dialog', { name: 'No ticket after all?' })
    fireEvent.click(within(confirm).getByRole('button', { name: 'I don’t have a ticket' }))
    await vi.waitFor(async () => {
      const put = requestsTo('/api/live/tickets').at(-1)
      expect(put && (await put.clone().json())).toEqual({ ids: [2], got_ticket: false })
    })

    // A playlist of what they’ve been playing lately, made now.
    fireEvent.click(screen.getAllByRole('button', { name: 'Create a playlist for this gig' }).at(-1)!)
    expect(await screen.findByText(/Playlist ready: 12 tracks, 2 not in your library/)).toBeInTheDocument()

    fireEvent.click(within(row).getByRole('button', { name: 'Star' }))
    await vi.waitFor(async () => {
      const put = requestsTo('/api/live/stars').at(-1)
      expect(put && (await put.clone().json())).toEqual({ ids: [1, 3], starred: true })
    })

    fireEvent.click(screen.getByRole('button', { name: /^Artist/ }))
    fireEvent.click(screen.getByRole('option', { name: 'Portishead (1)' }))
    await vi.waitFor(() => expect(screen.queryByRole('link', { name: 'Radiohead' })).not.toBeInTheDocument())
    expect(requestsTo('/api/live/shows').at(-1)!.url).toContain('artist=Portishead')
    fireEvent.click(screen.getByRole('button', { name: /^Venue/ }))
    fireEvent.click(screen.getByRole('option', { name: 'Avicii Arena, Stockholm (2)' }))
    await vi.waitFor(() => expect(requestsTo('/api/live/shows').at(-1)!.url).toContain('venue=Avicii%20Arena'))
    expect(screen.getByRole('link', { name: 'Find Portishead on Songkick' })).toHaveAttribute(
      'href',
      'https://www.songkick.com/search?type=artists&query=Portishead',
    )
  })

  it('hides a gig, and shows it again from Hidden at the bottom', async () => {
    settings = placed
    renderPage()
    fireEvent.click(await screen.findByRole('button', { name: /^Hide Radiohead on / }))
    await vi.waitFor(async () => {
      const put = requestsTo('/api/live/hidden').at(-1)
      expect(put && (await put.clone().json())).toEqual({ ids: [1, 3], hidden: true })
    })
    await vi.waitFor(() => expect(screen.queryByRole('link', { name: 'Radiohead' })).not.toBeInTheDocument())
    // Folded away at the bottom, with Unhide.
    fireEvent.click(await screen.findByRole('button', { name: 'Hidden (1)' }))
    const list = screen.getByRole('list', { name: 'Hidden gigs' })
    expect(within(list).queryByRole('button', { name: 'Star' })).not.toBeInTheDocument()
    fireEvent.click(within(list).getByRole('button', { name: 'Unhide Radiohead' }))
    await vi.waitFor(async () => {
      const put = requestsTo('/api/live/hidden').at(-1)
      expect(put && (await put.clone().json())).toEqual({ ids: [1, 3], hidden: false })
    })
    expect(await screen.findByRole('link', { name: 'Radiohead' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^Hidden/ })).not.toBeInTheDocument()
  })

  it('shows a new private calendar address once, to subscribe to', async () => {
    settings = placed
    calendarMade = null
    renderPage()
    fireEvent.click(await screen.findByRole('button', { name: 'Create calendar address' }))
    expect(await screen.findByRole('textbox', { name: 'Calendar address' })).toHaveValue(
      'https://humpback.example/api/live/calendar/secret-token-1234567890.ics',
    )
    expect(screen.getByRole('link', { name: 'Subscribe' })).toHaveAttribute(
      'href',
      'webcal://humpback.example/api/live/calendar/secret-token-1234567890.ics',
    )
    expect(screen.getByText(/only shown once/)).toBeInTheDocument()
  })

  it('offers a new calendar address when there is one already (it is not shown again)', async () => {
    settings = placed
    calendarMade = '2026-11-01T10:00:00Z'
    renderPage()
    expect(await screen.findByText(/You have a calendar address, created/)).toBeInTheDocument()
    expect(screen.queryByRole('textbox', { name: 'Calendar address' })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'New address' })).toBeInTheDocument()
  })

  it('adds a calendar link', async () => {
    settings = placed
    renderPage()
    const input = await screen.findByRole('textbox', { name: 'Calendar link' })
    fireEvent.change(input, { target: { value: 'https://example.com/not-a-calendar' } })
    fireEvent.click(screen.getByRole('button', { name: 'Add link' }))
    expect(await screen.findByText('That address isn’t a calendar (iCal) file.')).toBeInTheDocument()
    fireEvent.change(input, { target: { value: 'webcal://www.songkick.com/users/someone/calendars.ics' } })
    fireEvent.click(screen.getByRole('button', { name: 'Add link' }))
    expect(await screen.findByText('Songkick: tracked artists')).toBeInTheDocument()
    expect(screen.getByText('Not updated yet')).toBeInTheDocument()
  })

  it('credits Data Thistle with its logo and event links', async () => {
    settings = { ...placed, sources: ['jambase', 'datathistle'], datathistle_error: 'Today’s Data Thistle requests are used up.' }
    renderPage()
    expect(await screen.findByRole('img', { name: 'Data Thistle' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Add or update an event' })).toHaveAttribute(
      'href',
      'https://www.datathistle.com/update/event-listing/',
    )
    expect(screen.getByText(/Data Thistle: Today’s Data Thistle requests are used up/)).toBeInTheDocument()
  })

  it('lists only new shows with the New filter', async () => {
    settings = placed
    renderPage()
    await screen.findByRole('link', { name: 'Radiohead' })
    fireEvent.click(screen.getByRole('button', { name: 'New' }))
    await vi.waitFor(() => expect(requestsTo('/api/live/shows').at(-1)!.url).toContain('new=true'))
    await vi.waitFor(() => expect(screen.queryByText('Way Out West 2027')).not.toBeInTheDocument())
    expect(screen.getByRole('link', { name: 'Radiohead' })).toBeInTheDocument()
  })

  it('keeps the filters when nothing is new, to go back to every gig', async () => {
    settings = placed
    nothingNew = true
    renderPage()
    await screen.findByRole('link', { name: 'Radiohead' })
    fireEvent.click(screen.getByRole('button', { name: 'New' }))
    expect(await screen.findByText(/Nothing new this past week/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Any time' }))
    expect(await screen.findByRole('link', { name: 'Radiohead' })).toBeInTheDocument()
  })

  it('opens on the new shows from the bell’s link', async () => {
    settings = placed
    renderPage('/gigs?show=new')
    expect(await screen.findByRole('button', { name: 'New' })).toHaveAttribute('aria-pressed', 'true')
    await vi.waitFor(() => expect(requestsTo('/api/live/shows').at(-1)!.url).toContain('new=true'))
  })

  it('lists the gigs you have tickets for with the Got tickets filter', async () => {
    settings = placed
    renderPage()
    await screen.findByRole('link', { name: 'Radiohead' })
    fireEvent.click(screen.getByRole('button', { name: '🎟 Got tickets' }))
    await vi.waitFor(() => expect(requestsTo('/api/live/shows').at(-1)!.url).toContain('tickets=true'))
    expect(screen.getByRole('button', { name: '🎟 Got tickets' })).toHaveAttribute('aria-pressed', 'true')
  })

  it('says when JamBase has no key yet', async () => {
    settings = { ...placed, source_ready: false, sources: [] }
    renderPage()
    expect(await screen.findByText(/Upcoming gigs need a JamBase or Ticketmaster API key/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Refresh' })).toBeDisabled()
  })
})
