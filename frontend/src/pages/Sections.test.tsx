import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { GigsLayout, LibraryLayout, PlaylistRedirect } from './Sections'

let owner = true
let shared: 'none' | 'all' | 'mine' = 'none'
let friend: number | null = null
let asked: unknown[] = []

beforeEach(() => {
  owner = true
  shared = 'none'
  friend = null
  asked = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const server = {
        id: 1,
        machine_identifier: 'm',
        name: 'Home',
        is_owner: owner,
        approved: true,
        connection_kind: 'local',
        kind: 'own',
        music_section_keys: ['3'],
        shared,
        shared_friend: friend,
      }
      const json = (data: unknown) => new Response(JSON.stringify(data), { headers: { 'content-type': 'application/json' } })
      if (input.method === 'PUT' && new URL(input.url).pathname === '/api/libraries/1/shared') {
        const body = (await input.json()) as { shown: boolean; friend?: number }
        asked.push(body)
        shared = body.shown ? 'all' : 'mine'
        friend = body.friend ?? null
        return json({ ...server, shared, shared_friend: friend })
      }
      if (new URL(input.url).pathname === '/api/shared-libraries')
        return json({
          most: 10,
          libraries: [
            { id: 1, peer_id: 7, server: 'Away', name: 'Away’s music', accepted: true },
            { id: 2, peer_id: 8, server: 'Offered', name: 'Not taken', accepted: false },
          ],
        })
      return new Response(JSON.stringify([server]), { headers: { 'content-type': 'application/json' } })
    }),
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
    expect([...pages.querySelectorAll('a')].map((a) => a.textContent)).toEqual([
      'Artists',
      'Albums',
      'Playlists',
      'Collections',
      'Stats',
      'Soniverse',
      'Rate',
    ])
    expect(within(pages).getByRole('link', { name: 'Playlists' })).toHaveAttribute('aria-current', 'page')
    expect(screen.getByRole('heading', { level: 1, name: 'Playlists' })).toHaveClass('sr-only')
  })

  it('offers everything, only your own music or one friend’s, once a library is shared with you', async () => {
    renderAt('/library/artists')
    await screen.findByRole('link', { name: 'Edit' })
    expect(screen.queryByRole('button', { name: 'Whose music' })).toBeNull()
    cleanup()
    shared = 'all'
    renderAt('/library/artists')
    const choice = await screen.findByRole('button', { name: 'Whose music' })
    expect(choice).toHaveTextContent('Everything')
    fireEvent.click(choice)
    fireEvent.click(screen.getByRole('option', { name: 'Only mine' }))
    await waitFor(() => expect(asked).toEqual([{ shown: false }]))
    await waitFor(() => expect(screen.getByRole('button', { name: 'Whose music' })).toHaveTextContent('Only mine'))
    // Each friend whose library you've taken, on its own (not one only offered).
    fireEvent.click(screen.getByRole('button', { name: 'Whose music' }))
    expect(screen.queryByRole('option', { name: 'Offered' })).toBeNull()
    fireEvent.click(await screen.findByRole('option', { name: 'Away' }))
    await waitFor(() => expect(asked.at(-1)).toEqual({ shown: true, friend: 7 }))
    await waitFor(() => expect(screen.getByRole('button', { name: 'Whose music' })).toHaveTextContent('Away'))
  })

  it('opens Explore’s pages on its own address', async () => {
    renderAt('/library/releases/upcoming')
    const main = screen.getByRole('navigation', { name: 'Library' })
    expect(within(main).getByRole('link', { name: 'Explore' })).toHaveAttribute('aria-current', 'true')
    await screen.findByRole('link', { name: 'Discover' }) // once the server's owner is known
    const pages = screen.getByRole('navigation', { name: 'Explore pages' })
    expect([...pages.querySelectorAll('a')].map((a) => a.textContent)).toEqual([
      'New releases',
      'Upcoming releases',
      'Discover',
      'Missing',
      'Requests',
    ])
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

  it('Artists and Albums are the whole width as they are (no button for it); Playlists makes a new one', async () => {
    localStorage.setItem('humpback-play-mode', '1')
    renderAt('/library/artists')
    expect(await screen.findByRole('heading', { name: 'Artists' })).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'The whole width' })).toBeNull()
    cleanup()
    localStorage.setItem('humpback-play-mode', '1')
    renderAt('/library/playlists')
    expect(await screen.findByRole('link', { name: 'New playlist' })).toBeTruthy()
  })
})
