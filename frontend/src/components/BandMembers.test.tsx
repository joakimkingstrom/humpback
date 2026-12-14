import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { BandMembers } from './BandMembers'

const member = (over: Record<string, unknown>) => ({
  mbid: 'm',
  name: 'Someone',
  instruments: [],
  begin: null,
  end: null,
  current: true,
  founder: false,
  item_key: null,
  bio: null,
  page_url: null,
  photo: null,
  photo_page: null,
  ...over,
})

function renderWith(body: unknown) {
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => new Response(JSON.stringify(body), { headers: { 'content-type': 'application/json' } })),
  )
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <BandMembers libraryId={1} artistKey={100} />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('BandMembers', () => {
  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
  })

  it('lists the current members, folds the past ones away, and opens a bio', async () => {
    renderWith({
      status: 'done',
      members: [
        member({
          mbid: 't',
          name: 'Thom Yorke',
          instruments: ['lead vocals', 'guitar'],
          begin: '1985-01-01',
          founder: true,
          item_key: 106,
          bio: 'Thom Yorke is an English musician.',
          page_url: 'https://en.wikipedia.org/wiki/Thom_Yorke',
          photo: '/api/band-member-photos/t',
          photo_page: 'https://commons.wikimedia.org/wiki/File:Thom.jpg',
        }),
        member({ mbid: 'e', name: 'An Early Member', instruments: ['drums'], begin: '1985', end: '1986', current: false }),
      ],
    })
    expect(await screen.findByText('lead vocals, guitar · since 1985')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Thom Yorke in your library' })).toHaveAttribute('href', '/library/artists/106')
    expect(screen.queryByText('An Early Member')).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Past members (1)' }))
    expect(screen.getByText('drums · 1985–1986')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'About Thom Yorke' }))
    const dialog = screen.getByRole('dialog')
    expect(within(dialog).getByText('Thom Yorke is an English musician.')).toBeInTheDocument()
    expect(within(dialog).getByText(/founding member/)).toBeInTheDocument()
    expect(within(dialog).getByRole('link', { name: 'Photo: Wikimedia Commons' })).toHaveAttribute(
      'href',
      'https://commons.wikimedia.org/wiki/File:Thom.jpg',
    )
  })

  it('says it is looking them up, and shows nothing for a solo artist', async () => {
    renderWith({ status: 'looking', members: [] })
    expect(await screen.findByText(/Looking up band members on MusicBrainz/)).toBeInTheDocument()
    cleanup()
    renderWith({ status: 'none', members: [] })
    await new Promise((r) => setTimeout(r, 20))
    expect(screen.queryByText('Band members')).not.toBeInTheDocument()
  })
})
