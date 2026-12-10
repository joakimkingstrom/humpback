import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ProfilePage } from './ProfilePage'
import { CommonSettingsPage, PlayerSettingsPage } from './SettingsTabs'

let saved: unknown = null

beforeEach(() => {
  saved = null
  localStorage.clear()
  // A wide window: the background options show.
  vi.stubGlobal('matchMedia', (query: string) => ({
    matches: query.includes('min-width'),
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
  }))
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const url = new URL(input.url)
      const json = (body: unknown) => new Response(JSON.stringify(body), { headers: { 'content-type': 'application/json' } })
      const me = {
        id: 1,
        username: 'joakim',
        email: null,
        thumb_url: null,
        is_admin: true,
        preferences: {
          accent: null,
          skip_threshold: 80,
          phone_start: 'rate',
          theme: null,
          achievements: true,
          instance_notifications: true,
        },
      }
      if (url.pathname === '/api/auth/me/preferences') {
        saved = await input.json()
        return json({ ...me, preferences: saved })
      }
      if (url.pathname === '/api/auth/me') return json(me)
      if (url.pathname.startsWith('/api/servers') || url.pathname === '/api/auth/passkeys') return json([])
      if (url.pathname === '/api/sharing' || url.pathname === '/api/cast') return new Response(null, { status: 404 })
      if (url.pathname === '/api/auth/me/profile')
        return json({
          username: 'joakim',
          email: null,
          thumb_url: null,
          is_admin: true,
          joined_at: '2026-10-01T10:00:00Z',
          servers: [{ name: 'Home', is_owner: true }],
          scrobbles: 123456,
          first_listen_at: '2008-03-01T10:00:00Z',
          ratings: 5000,
          gigs: 42,
        })
      if (url.pathname === '/api/artwork/fonts') return json([])
      return json({})
    }),
  )
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe('Profile', () => {
  it('shows who you are, your numbers, and saves preferences to the account', async () => {
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter>
          <ProfilePage />
        </MemoryRouter>
      </QueryClientProvider>,
    )
    expect(await screen.findByRole('heading', { name: 'joakim' })).toBeInTheDocument()
    expect(screen.getByText('123,456')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Gigs been to/ })).toHaveAttribute('href', '/gigs/been-to')
    expect(screen.getByText('Yours')).toBeInTheDocument()
    // The theme and the look are in Settings → Common now (what Play and Explore both use).
    expect(screen.queryByText('Accent colour')).not.toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Settings → Common' })).toHaveAttribute('href', '/settings')
    fireEvent.click(screen.getByLabelText(/^Achievements/))
    await vi.waitFor(() => expect(saved).toMatchObject({ achievements: false }))
  })

  it('has the theme and the look in Settings → Common, saved to the account when asked', async () => {
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter>
          <CommonSettingsPage />
        </MemoryRouter>
      </QueryClientProvider>,
    )
    expect(await screen.findByText('Accent colour')).toBeInTheDocument()
    // The theme: this browser's, until saved to the account.
    fireEvent.click(screen.getByRole('button', { name: 'Light' }))
    expect(localStorage.getItem('theme')).toBe('light')
    expect(saved).toBeNull()
    expect(screen.getByRole('group', { name: 'Background' })).toBeInTheDocument()
    fireEvent.click(screen.getByLabelText(/Use this theme and style on all your devices/))
    await vi.waitFor(() => expect(saved).toMatchObject({ theme: 'light', style: 'soft' }))
  })

  it('has Common’s pages in a sidebar: the look, where the music is, and the news feeds while news is on', async () => {
    const at = (path: string) =>
      render(
        <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
          <MemoryRouter initialEntries={[path]}>
            <Routes>
              <Route path="/settings" element={<CommonSettingsPage />} />
              <Route path="/settings/common/:part" element={<CommonSettingsPage />} />
            </Routes>
          </MemoryRouter>
        </QueryClientProvider>,
      )
    at('/settings')
    const nav = screen.getByRole('navigation', { name: 'Common settings' })
    expect(await screen.findByText('Accent colour')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Theme and appearance' })).toBeInTheDocument()
    expect(within(nav).getByRole('link', { name: 'Theme and appearance' })).toHaveAttribute('aria-current', 'page')
    expect(within(nav).getByRole('link', { name: 'Your music' })).toHaveAttribute('href', '/settings/common/music')
    // (News is off here: no page for one's feeds.)
    expect(within(nav).queryByRole('link', { name: 'Your news feeds' })).not.toBeInTheDocument()
    // The search finds the other tabs' pages too.
    fireEvent.change(within(nav).getByRole('searchbox', { name: 'Search settings' }), { target: { value: 'equaliser' } })
    expect(within(nav).getByRole('link', { name: 'Player: sound' })).toHaveAttribute('href', '/settings/player/playing/sound')
    cleanup()
    at('/settings/common/music')
    expect(screen.getByRole('heading', { name: 'Your music' })).toBeInTheDocument()
    expect(screen.queryByText('Accent colour')).not.toBeInTheDocument()
    expect(within(screen.getByRole('navigation', { name: 'Common settings' })).getByRole('link', { name: 'Your music' })).toHaveAttribute(
      'aria-current',
      'page',
    )
  })

  it('has the player’s settings in Settings → Player, saved to the account', async () => {
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter>
          <PlayerSettingsPage />
        </MemoryRouter>
      </QueryClientProvider>,
    )
    expect(await screen.findByRole('radio', { name: /^1-tap/ })).toBeChecked()
    fireEvent.click(screen.getByRole('radio', { name: /^2-tap/ }))
    await vi.waitFor(() => expect(saved).toMatchObject({ player: { tap: 'two', mini_size: 'm' } }))
    // Its pages, in a sidebar (Playing's parts under it): the mini player's size is under Layout.
    const nav = screen.getByRole('navigation', { name: 'Player settings' })
    expect([...nav.querySelectorAll('a')].map((a) => a.textContent)).toEqual([
      'Playing',
      'Tapping and holding',
      'Autoplay and history',
      'Sound',
      'Fades and skipping',
      'Radios and MOAR!',
      'Layout',
      'Casting',
      'Public links',
      'Keyboard shortcuts',
    ])
    cleanup()
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter initialEntries={['/settings/player/layout']}>
          <Routes>
            <Route path="/settings/player/:part" element={<PlayerSettingsPage />} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    )
    fireEvent.click(within(await screen.findByRole('group', { name: "The mini player's size" })).getByRole('button', { name: 'Large' }))
    await vi.waitFor(() => expect(saved).toMatchObject({ player: { mini_size: 'l' } }))
    // And where artist pictures start.
    fireEvent.click(within(screen.getByRole('group', { name: 'Artist pictures' })).getByRole('button', { name: 'Whole' }))
    await vi.waitFor(() => expect(saved).toMatchObject({ player: { artist_hero: 'whole' } }))
  })

  it('fades when Next is held down, and skips at once on a click, unless told otherwise', async () => {
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter initialEntries={['/settings/player/fades']}>
          <Routes>
            <Route path="/settings/player/:part" element={<PlayerSettingsPage />} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    )
    const click = await screen.findByRole('group', { name: 'A click on Next' })
    expect(within(click).getByRole('button', { name: 'Skips at once' })).toHaveAttribute('aria-pressed', 'true')
    expect(within(screen.getByRole('group', { name: 'Holding Next down' })).getByRole('button', { name: 'Fades' })).toHaveAttribute(
      'aria-pressed',
      'true',
    )
    fireEvent.click(within(click).getByRole('button', { name: 'Fades' }))
    await vi.waitFor(() => expect(saved).toMatchObject({ player: { skip_fade: true, hold_fade: true } }))
  })
})
