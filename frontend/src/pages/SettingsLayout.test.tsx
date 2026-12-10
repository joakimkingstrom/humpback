import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { SettingsLayout } from './SettingsPage'

let admin = true
let owner = true

beforeEach(() => {
  admin = true
  owner = true
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request | string) => {
      const url = new URL(typeof input === 'string' ? input : input.url, 'http://localhost')
      const json = (body: unknown) => new Response(JSON.stringify(body), { headers: { 'content-type': 'application/json' } })
      if (url.pathname === '/api/auth/me') return json({ id: 1, username: 'me', email: null, thumb_url: null, is_admin: admin })
      return json([
        {
          id: 1,
          machine_identifier: 'm',
          name: 'Home',
          is_owner: owner,
          approved: true,
          connection_kind: 'local',
          music_section_keys: ['3'],
        },
      ])
    }),
  )
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

function renderAt(path: string) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/settings" element={<SettingsLayout />}>
            <Route index element={<p>servers</p>} />
            <Route path="*" element={<p>a section</p>} />
          </Route>
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('Settings', () => {
  it('narrows the list to the pages that match a search, like the macOS settings', async () => {
    renderAt('/settings/scrobbling')
    const nav = screen.getByRole('navigation', { name: 'Settings' })
    const search = within(nav).getByRole('searchbox', { name: 'Search settings' })
    await within(nav).findByRole('link', { name: 'Services' })
    // By what's on a page: Ticketmaster's key is on Services → Gigs.
    fireEvent.change(search, { target: { value: 'ticketm' } })
    expect([...nav.querySelectorAll('a')].map((a) => a.textContent)).toEqual(['Services', 'Gigs'])
    expect([...nav.querySelectorAll('p')].map((p) => p.textContent)).toEqual(['Admin'])
    // Enter opens the first page left.
    fireEvent.keyDown(search, { key: 'Enter' })
    expect(await screen.findByRole('heading', { name: /^Services\s*·\s*Gigs$/ })).toBeInTheDocument()
    // Every word has to match, accents or not; the page's own name keeps all its parts.
    fireEvent.change(search, { target: { value: 'músic   FILES' } })
    expect(within(nav).getByRole('link', { name: 'Folder scan' })).toBeInTheDocument()
    expect(within(nav).getByRole('link', { name: 'Tag history' })).toBeInTheDocument()
    // What's on the other tabs and the profile is found from here too.
    fireEvent.change(search, { target: { value: 'theme' } })
    expect(within(nav).getByRole('link', { name: /^Common/ })).toHaveAttribute('href', '/settings')
    fireEvent.change(search, { target: { value: '2-tap' } })
    expect(within(nav).getByRole('link', { name: 'Player: tapping and holding' })).toHaveAttribute('href', '/settings/player/playing/taps')
    fireEvent.change(search, { target: { value: 'equaliser' } })
    expect(within(nav).getByRole('link', { name: 'Player: sound' })).toHaveAttribute('href', '/settings/player/playing/sound')
    fireEvent.change(search, { target: { value: 'long press' } })
    expect(within(nav).getByRole('link', { name: 'Player: fades and skipping' })).toHaveAttribute('href', '/settings/player/fades')
    fireEvent.change(search, { target: { value: 'achievements' } })
    expect(within(nav).getByRole('link', { name: 'Your profile' })).toHaveAttribute('href', '/profile')
    fireEvent.change(search, { target: { value: 'nothing like this' } })
    expect(within(nav).getByText('No settings match.')).toBeInTheDocument()
    // Esc clears it: the whole list again.
    fireEvent.keyDown(search, { key: 'Escape' })
    expect([...nav.querySelectorAll('p')].map((p) => p.textContent)).toEqual(['You', 'Library', 'Admin'])
  })

  it('groups the sections: yours, the library’s (owners) and the admin’s', async () => {
    renderAt('/settings/services/gigs')
    const nav = screen.getByRole('navigation', { name: 'Settings' })
    expect(await within(nav).findByRole('link', { name: 'Services' })).toHaveAttribute('aria-current', 'page')
    // Services opens its kinds underneath; the one shown is marked.
    expect(within(nav).getByRole('link', { name: 'Gigs' })).toHaveAttribute('aria-current', 'page')
    expect(within(nav).getByRole('link', { name: 'Identifying files' })).toHaveAttribute('href', '/settings/services/files')
    expect(within(nav).getByRole('link', { name: 'MusicBrainz' })).toHaveAttribute('href', '/settings/services/musicbrainz')
    // Text logo fonts' parts only open when it's the section shown.
    expect(within(nav).queryByRole('link', { name: 'Add from Google Fonts' })).not.toBeInTheDocument()
    expect([...nav.querySelectorAll('p')].map((p) => p.textContent)).toEqual(['You', 'Library', 'Admin'])
    expect(within(nav).getByRole('link', { name: 'Scrobbling' })).toHaveAttribute('href', '/settings/scrobbling')
    expect(screen.getByRole('heading', { name: /^Services\s*·\s*Gigs$/ })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /^Settings section/ })).toBeInTheDocument() // the phone's picker
  })

  it('splits Export & import into parts, with artist logos for owners only', async () => {
    renderAt('/settings/export/gigs')
    const nav = screen.getByRole('navigation', { name: 'Settings' })
    expect(await within(nav).findByRole('link', { name: 'Export & import' })).toHaveAttribute('href', '/settings/export/history')
    expect(within(nav).getByRole('link', { name: 'Gigs' })).toHaveAttribute('aria-current', 'page')
    expect(within(nav).getByRole('link', { name: 'Library' })).toHaveAttribute('href', '/settings/export/library')
    expect(await within(nav).findByRole('link', { name: 'Artist logos' })).toHaveAttribute('href', '/settings/export/logos')
    expect(screen.getByRole('heading', { name: /^Export & import\s*·\s*Gigs$/ })).toBeInTheDocument()
    cleanup()
    owner = false
    renderAt('/settings/export/history')
    const again = screen.getByRole('navigation', { name: 'Settings' })
    expect(await within(again).findByRole('link', { name: 'History' })).toHaveAttribute('aria-current', 'page')
    await new Promise((r) => setTimeout(r, 20))
    expect(within(again).queryByRole('link', { name: 'Artist logos' })).not.toBeInTheDocument()
  })

  it('splits Music files into its folder and tools, the tags in the files, unknown files and tag history', async () => {
    renderAt('/settings/files/unknown')
    const nav = screen.getByRole('navigation', { name: 'Settings' })
    expect(await within(nav).findByRole('link', { name: 'Music files' })).toHaveAttribute('href', '/settings/files')
    expect(within(nav).getByRole('link', { name: 'Unknown files' })).toHaveAttribute('aria-current', 'page')
    // The main page is only marked when it's the one shown (not for every page under it).
    expect(within(nav).getByRole('link', { name: 'Folder and tools' })).not.toHaveAttribute('aria-current')
    expect(within(nav).getByRole('link', { name: 'Folder scan' })).toHaveAttribute('href', '/settings/files/scan')
    expect(within(nav).getByRole('link', { name: 'Tag history' })).toHaveAttribute('href', '/settings/files/history')
    expect(screen.getByRole('heading', { name: /^Music files\s*·\s*Unknown files$/ })).toBeInTheDocument()
  })

  it('shows only your own sections to someone who isn’t an admin or owner', async () => {
    admin = false
    owner = false
    renderAt('/settings/scrobbling')
    const nav = screen.getByRole('navigation', { name: 'Settings' })
    expect(await within(nav).findByRole('link', { name: 'Scrobbling' })).toHaveAttribute('aria-current', 'page')
    await new Promise((r) => setTimeout(r, 20))
    expect([...nav.querySelectorAll('p')].map((p) => p.textContent)).toEqual(['You'])
    expect(within(nav).queryByRole('link', { name: 'Services' })).not.toBeInTheDocument()
  })

  it('has four tabs: Explore (with its list), Player (with its own), Common and About', async () => {
    renderAt('/settings/player')
    const tabs = screen.getByRole('navigation', { name: 'Settings tabs' })
    expect(within(tabs).getByRole('link', { name: 'About' })).toHaveAttribute('href', '/settings/about')
    expect(within(tabs).getByRole('link', { name: 'Player' })).toHaveAttribute('aria-current', 'page')
    expect(within(tabs).getByRole('link', { name: 'Explore' })).toHaveAttribute('href', '/settings/scrobbling')
    expect(within(tabs).getByRole('link', { name: 'Common' })).toHaveAttribute('href', '/settings')
    expect(screen.queryByRole('navigation', { name: 'Settings' })).not.toBeInTheDocument() // (Explore's list)
    cleanup()
    renderAt('/settings/scrobbling')
    expect(within(screen.getByRole('navigation', { name: 'Settings tabs' })).getByRole('link', { name: 'Explore' })).toHaveAttribute(
      'aria-current',
      'page',
    )
  })
})
