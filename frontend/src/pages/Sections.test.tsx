import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { GigsLayout, LibraryLayout, PlaylistRedirect } from './Sections'

let owner = true

beforeEach(() => {
  owner = true
  vi.stubGlobal(
    'fetch',
    vi.fn(async () =>
      new Response(
        JSON.stringify([{ id: 1, machine_identifier: 'm', name: 'Home', is_owner: owner, approved: true, connection_kind: 'local', music_section_keys: ['3'] }]),
        { headers: { 'content-type': 'application/json' } },
      ),
    ),
  )
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

function Where() {
  return <p>at {useLocation().pathname}</p>
}

function renderAt(path: string) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/library" element={<LibraryLayout />}>
            <Route path="*" element={<Where />} />
            <Route index element={<Where />} />
          </Route>
          <Route path="/gigs" element={<GigsLayout />}>
            <Route index element={<Where />} />
            <Route path="been-to" element={<Where />} />
          </Route>
          <Route path="/playlists/:id" element={<PlaylistRedirect />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('Library and Gigs', () => {
  it('has Library, Edit and Explore, with the chosen one’s pages on a row below', async () => {
    renderAt('/library/playlists')
    const main = screen.getByRole('navigation', { name: 'Library' })
    expect(await within(main).findByRole('link', { name: 'Edit' })).toHaveAttribute('href', '/library/edit/artist-pics')
    expect([...main.querySelectorAll('a')].map((a) => a.textContent)).toEqual(['Library', 'Edit', 'Explore'])
    expect(within(main).getByRole('link', { name: 'Library' })).toHaveAttribute('aria-current', 'true')
    // Library's pages, the one shown marked; no page title but for screen readers.
    const pages = screen.getByRole('navigation', { name: 'Library pages' })
    expect([...pages.querySelectorAll('a')].map((a) => a.textContent)).toEqual(['Artists', 'Albums', 'Playlists', 'Stats', 'Rate'])
    expect(within(pages).getByRole('link', { name: 'Playlists' })).toHaveAttribute('aria-current', 'page')
    expect(screen.getByRole('heading', { level: 1, name: 'Playlists' })).toHaveClass('sr-only')
  })

  it('opens Explore’s pages on its own address', async () => {
    renderAt('/library/releases/upcoming')
    const main = screen.getByRole('navigation', { name: 'Library' })
    expect(within(main).getByRole('link', { name: 'Explore' })).toHaveAttribute('aria-current', 'true')
    await screen.findByRole('link', { name: 'Discover' }) // once the server's owner is known
    const pages = screen.getByRole('navigation', { name: 'Explore pages' })
    expect([...pages.querySelectorAll('a')].map((a) => a.textContent)).toEqual(['New releases', 'Upcoming releases', 'Discover', 'Missing', 'Requests'])
    expect(within(pages).getByRole('link', { name: 'Upcoming releases' })).toHaveAttribute('aria-current', 'page')
    expect(within(pages).getByRole('link', { name: 'New releases' })).not.toHaveAttribute('aria-current')
  })

  it('leaves Edit and Discover out for people who don’t own the server', async () => {
    owner = false
    renderAt('/library/releases')
    await screen.findByRole('link', { name: 'Explore' })
    expect(screen.queryByRole('link', { name: 'Edit' })).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Discover' })).not.toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Missing' })).toHaveAttribute('href', '/library/releases/missing')
  })

  it('has Upcoming and Been to under Gigs', () => {
    renderAt('/gigs/been-to')
    expect(screen.getByRole('link', { name: 'Been to' })).toHaveAttribute('aria-current', 'page')
    expect(screen.getByRole('link', { name: 'Upcoming' })).toHaveAttribute('href', '/gigs')
  })

  it('sends old playlist addresses to the new ones', () => {
    renderAt('/playlists/7')
    expect(screen.getByText('at /library/playlists/7')).toBeInTheDocument()
  })
})

describe('Play: the library lists', () => {
  afterEach(() => localStorage.clear())

  it('Artists and Albums can use the whole width (each its own choice); Playlists makes a new one', async () => {
    localStorage.setItem('plekstender-play-mode', '1')
    renderAt('/library/artists')
    expect(await screen.findByRole('heading', { name: 'Artists' })).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'The whole width' }))
    expect(JSON.parse(localStorage.getItem('plekstender-wide-pages')!)).toEqual({ artists: true })
    cleanup()
    localStorage.setItem('plekstender-play-mode', '1')
    renderAt('/library/albums')
    expect(await screen.findByRole('heading', { name: 'Albums' })).toBeTruthy()
    expect(screen.getByRole('button', { name: 'The whole width' })).toHaveAttribute('aria-pressed', 'false')
    cleanup()
    localStorage.setItem('plekstender-play-mode', '1')
    renderAt('/library/playlists')
    expect(await screen.findByRole('link', { name: 'New playlist' })).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'The whole width' })).toBeNull()
  })
})
