import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { LibraryStatsPage } from './LibraryStatsPage'

beforeEach(() => {
  // jsdom has no layout: give the charts a width.
  vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(600)
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request | string) => {
      const url = new URL(typeof input === 'string' ? input : input.url, 'http://localhost')
      const json = (body: unknown) => new Response(JSON.stringify(body), { headers: { 'content-type': 'application/json' } })
      switch (url.pathname) {
        case '/api/auth/me':
          return json({ id: 1, username: 'me', email: null, thumb_url: null, is_admin: false })
        case '/api/libraries':
          return json([
            {
              id: 1,
              machine_identifier: 'm',
              name: 'Home',
              is_owner: false,
              approved: true,
              connection_kind: 'local',
              kind: 'own',
              music_section_keys: ['3'],
            },
          ])
        case '/api/libraries/1/sync':
          return json({
            active: null,
            last: null,
            last_sync_at: null,
            counts: { artists: 3, albums: 4, tracks: 6, rated_tracks: 0, plays: 0 },
          })
        case '/api/libraries/1/library/stats':
          return json({
            artists: 3,
            albums: 4,
            tracks: 1234,
            growth: [
              { month: '2025-12', artists: 1, albums: 1, tracks: 600 },
              { month: '2026-01', artists: 3, albums: 4, tracks: 1234 },
            ],
            decades: [
              { decade: 1990, albums: 2 },
              { decade: 2010, albums: 2 },
            ],
            undated_albums: 1,
          })
        case '/api/libraries/1/library/stats/released':
          if (url.searchParams.get('year'))
            return json({
              buckets: Array.from({ length: 13 }, (_, m) => ({ decade: m, albums: m === 5 ? 1 : 0 })),
              albums: [{ item_key: 200, title: 'OK Computer', thumb: null, released: '1997-05-21', artist_title: 'Radiohead', plays: 3 }],
            })
          return json({ buckets: Array.from({ length: 10 }, (_, i) => ({ decade: 1990 + i, albums: i === 7 ? 2 : 0 })), albums: [] })
        case '/api/libraries/1/library/stats/countries':
          return json({
            countries: [
              { country_code: 'GB', artists: 2 },
              { country_code: 'SE', artists: 1 },
            ],
            unknown: 4,
            pending: 3,
          })
        case '/api/libraries/1/library/stats/countries/SE':
          return json([{ item_key: 105, title: 'The Knife', thumb: null, popularity: null, user_rating: null, plays: 0, album_count: 1 }])
        case '/api/libraries/1/library/stats/colours':
          return json({
            families: [
              { name: 'red', albums: 1, hex: '#c81e1e' },
              { name: 'blue', albums: 2, hex: '#2850c8' },
            ],
            strip: ['#c81e1e', '#2850c8', '#2850c8'],
            albums: 3,
            waiting: 1,
          })
        case '/api/libraries/1/library/stats/colours/blue':
          return json([{ item_key: 200, title: 'OK Computer', thumb: null, artist_title: 'Radiohead', hex: '#2850c8' }])
        case '/api/libraries/1/library/stats/file-types':
          return json([
            { format: 'flac', tracks: 600, bytes: 18_000_000_000, sized: 600 },
            { format: 'mp3', tracks: 300, bytes: 2_400_000_000, sized: 300 },
            { format: 'm4a', tracks: 50, bytes: 300_000_000, sized: 50 },
            { format: 'ogg', tracks: 30, bytes: 150_000_000, sized: 30 },
            { format: 'opus', tracks: 12, bytes: 60_000_000, sized: 12 },
            { format: '', tracks: 8, bytes: 0, sized: 0 },
          ])
        case '/api/libraries/1/library/stats/lyrics':
          return json({ word: 100, synced: 300, plain: 100, instrumental: 50, none: 400, unknown: 50, found: 3 })
        case '/api/libraries/1/library/stats/seen-live':
          return json({
            tracks: 1234,
            seen: 9,
            setlists: 4,
            gigs: 6,
            artists_total: 300,
            artists_seen: 12,
            artists: [{ item_key: 100, title: 'Radiohead', thumb: null, tracks: 40, seen: 8 }],
          })
        case '/api/libraries/1/library/stats/covers':
          return json({
            songs: 1000,
            checked: 400,
            covers: 12,
            most_covers: [{ name: 'Johnny Cash', item_key: 160, thumb: null, songs: 5, artists: 0 }],
            most_covered: [{ name: 'Nine Inch Nails', item_key: null, thumb: null, songs: 4, artists: 3 }],
            most_versions: [{ title: 'Hurt', artist: 'Nine Inch Nails', artist_item_key: null, versions: 4, artists: 3 }],
          })
        case '/api/libraries/1/library/stats/words':
          return json([
            { word: 'Love', count: 40 },
            { word: 'Karma', count: 2 },
          ])
        default:
          return json({ detail: 'Not found' })
      }
    }),
  )
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

describe('Library stats', () => {
  it('shows the artists with the most covers, the most covered, and the track with the most versions', async () => {
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter>
          <LibraryStatsPage />
        </MemoryRouter>
      </QueryClientProvider>,
    )
    const card = (await screen.findByRole('heading', { name: 'Covers' })).closest('section')!
    expect(within(card).getByText(/12 covers found among 400 of 1,000 different tracks looked up/)).toBeInTheDocument()
    expect(within(card).getByRole('link', { name: 'Johnny Cash' })).toHaveAttribute('href', '/library/artists/160')
    expect(within(card).getByText('4 covers by 3 artists')).toBeInTheDocument() // Nine Inch Nails, covered most
    expect(within(card).getByText('Hurt')).toBeInTheDocument()
  })

  it('makes a playlist of the tracks with a word in the title, from the word cloud', async () => {
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter>
          <LibraryStatsPage />
        </MemoryRouter>
      </QueryClientProvider>,
    )
    fireEvent.click(await screen.findByRole('button', { name: 'Love: 40' }))
    const dialog = await screen.findByRole('dialog', { name: 'Tracks about Love' })
    expect(within(dialog).getByText(/the 40 tracks with “Love” in the title/)).toBeInTheDocument()
    expect(within(dialog).getByRole('link', { name: 'Adjust it first' })).toHaveAttribute('href', '/library/playlists/new?word=Love')
    fireEvent.click(within(dialog).getByRole('button', { name: 'Create the playlist' }))
    const posted = async () =>
      Promise.all(
        (vi.mocked(fetch).mock.calls as [Request | string][])
          .map(([r]) => r)
          .filter(
            (r): r is Request => typeof r !== 'string' && r.method === 'POST' && new URL(r.url).pathname === '/api/libraries/1/playlists',
          )
          .map((r) => r.clone().json()),
      )
    await vi.waitFor(async () =>
      expect(await posted()).toEqual([
        expect.objectContaining({
          name: 'Tracks about Love',
          schedule: 'weekly',
          definition: {
            title_words: ['Love'],
            forgotten: false,
            long_unheard: false,
            all_covers: false,
            whole_library: false,
            order: 'random',
            limit: null,
          },
        }),
      ]),
    )
  })

  it('shows totals, growth, decades down to months, and words', async () => {
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter>
          <LibraryStatsPage />
        </MemoryRouter>
      </QueryClientProvider>,
    )
    expect(await screen.findByText('1,234')).toBeInTheDocument()
    expect(screen.getByRole('img', { name: 'Total tracks by when they were added' })).toBeInTheDocument()
    // File types: the four most common, the rest as "Other" (named underneath).
    const types = await screen.findByRole('table', { name: 'Tracks by file type' })
    expect(
      within(types)
        .getAllByRole('row')
        .map((r) => r.textContent),
    ).toEqual(['FLAC600 tracks60%', 'MP3300 tracks30%', 'M4A50 tracks5.0%', 'OGG30 tracks3.0%', 'Other20 tracks2.0%'])
    // Each type's tracks and the room it takes under its name (the legend fits beside the ring).
    expect(screen.getByText('20 tracks · 60 MB · OPUS 12, Unknown 8')).toBeInTheDocument()
    expect(screen.getByText('600 tracks · 18 GB')).toBeInTheDocument()
    // How many files in all in the middle.
    expect(within(types.parentElement!.parentElement!).getByText('1,000')).toBeInTheDocument()
    expect(screen.getByText('files')).toBeInTheDocument()
    expect(screen.queryByText('20.9 GB')).not.toBeInTheDocument()
    expect(screen.getByText(/1 album without a year isn't counted/)).toBeInTheDocument()
    // Lyrics: each kind its own part, and how many have any in the middle.
    const lyrics = await screen.findByRole('table', { name: 'Tracks by lyrics' })
    expect(
      within(lyrics)
        .getAllByRole('row')
        .map((r) => r.textContent),
    ).toEqual([
      'Synced word by word100 tracks10%',
      'Synced line by line300 tracks30%',
      'Plain100 tracks10%',
      'Instrumental50 tracks5.0%',
      'No lyrics400 tracks40%',
      'Not known50 tracks5.0%',
    ])
    expect(within(lyrics.parentElement!.parentElement!).getByText('500')).toBeInTheDocument()
    expect(screen.getByText('with lyrics')).toBeInTheDocument()
    expect(screen.getByText(/LRCLIB found lyrics for three more tracks/)).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'The 1990s: 2 albums' }))
    fireEvent.click(await screen.findByRole('button', { name: '1997: 2 albums' }))
    expect(await screen.findByRole('link', { name: 'OK Computer' })).toHaveAttribute('href', '/library/albums/200')
    expect(screen.getByRole('button', { name: 'The 1990s' })).toBeInTheDocument()

    expect(await screen.findByTitle('Love: in 40 names')).toBeInTheDocument()

    // Where artists are from: a country's artists.
    expect(screen.getByText(/3 artists placed/)).toBeInTheDocument()
    expect(screen.getByText(/4 without a country \(3 still to be looked up/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /^Sweden/ }))
    expect(await screen.findByRole('link', { name: 'The Knife' })).toHaveAttribute('href', '/library/artists/105')

    // Seen live: the share as a number, and the artists with the most of their songs seen live.
    expect(screen.getByText('0.7%')).toBeInTheDocument()
    expect(screen.getByText(/9 of 1,234, from the setlists of 4 gigs/)).toBeInTheDocument()
    expect(screen.getByText('4.0%')).toBeInTheDocument() // artists: anyone on a gig's bill
    expect(screen.getByText(/of the artists in your library: 12 of 300, from 6 gigs/)).toBeInTheDocument()
    const seenLive = screen.getByRole('list', { name: 'Artists with the most of their tracks seen live' })
    expect(within(seenLive).getByRole('link', { name: /Radiohead/ })).toHaveAttribute('href', '/library/artists/100')
    expect(within(seenLive).getByText('20%')).toBeInTheDocument()

    // Cover colours: a family's covers.
    expect(screen.getByText(/1 cover still to be looked at/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Blue: 2 albums' }))
    expect(await screen.findByTitle('OK Computer · Radiohead')).toHaveAttribute('href', '/library/albums/200')
  })
})
