import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, describe, expect, it } from 'vitest'
import type { LiveShow } from '../api/live'
import { GigRow } from './GigRow'

const gig = {
  id: 1,
  ids: [1],
  source: 'jambase',
  sources: ['jambase'],
  starred: true,
  got_ticket: false,
  tickets: [{ source: 'jambase', url: 'https://www.ticketmaster.se/event/radiohead', seller: 'Ticketmaster', is_ticket: true }],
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
  distance_km: null,
  first_seen_at: null,
  is_new: false,
  price_min: null,
  price_max: null,
  currency: null,
  ticket_url: 'https://www.ticketmaster.se/event/radiohead',
  seller: 'Ticketmaster',
  page_url: null,
  artists: [{ name: 'Radiohead', headliner: true, library_id: 1, rating_key: 100 }],
  performers: [{ name: 'Radiohead', headliner: true }],
} as unknown as LiveShow

function renderRow(show: LiveShow) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <ul>
          <GigRow show={show} libraryId={1} />
        </ul>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('GigRow', () => {
  afterEach(cleanup)

  it('links to the tickets until you have one', () => {
    renderRow(gig)
    expect(screen.getByRole('link', { name: 'Tickets' })).toHaveAttribute('title', 'Tickets on Ticketmaster')
  })

  it('links to the same page as "Details" once you have a ticket', () => {
    renderRow({ ...gig, got_ticket: true })
    expect(screen.queryByRole('link', { name: 'Tickets' })).not.toBeInTheDocument()
    const details = screen.getByRole('link', { name: 'Details' })
    expect(details).toHaveAttribute('href', 'https://www.ticketmaster.se/event/radiohead')
    expect(details).toHaveAttribute('title', 'The gig on Ticketmaster')
  })
})
