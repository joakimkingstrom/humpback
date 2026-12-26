import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import type { ReactNode } from 'react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ProfilePage } from './ProfilePage'
import { Appearance, Fades, Playing, PlayLayout } from './SettingsTabs'

let saved: unknown = null
let dev = true

beforeEach(() => {
  saved = null
  localStorage.clear()
  // A wide window: the background options show.
  vi.stubGlobal('matchMedia', (query: string) => ({
    matches: query.includes('min-width'),
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
  }))
  dev = true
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
      if (url.pathname === '/api/dev') return json({ dev })
      if (url.pathname === '/api/auth/me') return json(me)
      if (url.pathname.startsWith('/api/libraries') || url.pathname === '/api/auth/passkeys') return json([])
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
    // The theme and the look are on You → Appearance; how it opens on a phone is here.
    expect(screen.queryByText('Accent colour')).not.toBeInTheDocument()
    expect(within(screen.getByRole('group', { name: 'Open on' })).getByRole('button', { name: 'Explore' })).toBeInTheDocument()
    fireEvent.click(screen.getByLabelText(/^Achievements/))
    await vi.waitFor(() => expect(saved).toMatchObject({ achievements: false }))
  })

  it('saves how you rate, and with likes, what a like counts as', async () => {
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter>
          <ProfilePage />
        </MemoryRouter>
      </QueryClientProvider>,
    )
    const rateWith = await screen.findByRole('group', { name: 'Rate with' })
    expect(screen.queryByRole('group', { name: 'A like counts as' })).not.toBeInTheDocument()
    fireEvent.click(within(rateWith).getByRole('button', { name: 'Like and dislike' }))
    await vi.waitFor(() => expect(saved).toMatchObject({ ratings: { scale: 'thumbs', like: 6 } }))
    fireEvent.click(within(await screen.findByRole('group', { name: 'A like counts as' })).getByRole('button', { name: '4 stars' }))
    await vi.waitFor(() => expect(saved).toMatchObject({ ratings: { scale: 'thumbs', like: 8 } }))
  })

  it('has the theme and the look in You → Appearance, saved to the account when asked', async () => {
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter>
          <Appearance />
        </MemoryRouter>
      </QueryClientProvider>,
    )
    expect(await screen.findByText('Accent colour')).toBeInTheDocument()
    // The theme: this browser’s, until saved to the account.
    fireEvent.click(screen.getByRole('button', { name: 'Light' }))
    expect(localStorage.getItem('theme')).toBe('light')
    expect(saved).toBeNull()
    expect(screen.getByRole('group', { name: 'Background' })).toBeInTheDocument()
    fireEvent.click(screen.getByLabelText(/Same on all devices/))
    await vi.waitFor(() => expect(saved).toMatchObject({ theme: 'light', style: 'soft' }))
  })

  it('has the player’s settings in Settings → Play, saved to the account', async () => {
    const show = (page: ReactNode) =>
      render(
        <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
          <MemoryRouter>{page}</MemoryRouter>
        </QueryClientProvider>,
      )
    show(<Playing part="taps" />)
    expect(await screen.findByRole('radio', { name: /^1-tap/ })).toBeChecked()
    fireEvent.click(screen.getByRole('radio', { name: /^2-tap/ }))
    await vi.waitFor(() => expect(saved).toMatchObject({ player: { tap: 'two', mini_size: 'm' } }))
    cleanup()
    // The mini player’s size is under Layout, with the lyrics icons and the track previews.
    show(<PlayLayout />)
    fireEvent.click(within(await screen.findByRole('group', { name: 'The mini player’s size' })).getByRole('button', { name: 'Large' }))
    await vi.waitFor(() => expect(saved).toMatchObject({ player: { mini_size: 'l' } }))
    // And where artist pictures start.
    fireEvent.click(within(screen.getByRole('group', { name: 'Artist pictures' })).getByRole('button', { name: 'Whole' }))
    await vi.waitFor(() => expect(saved).toMatchObject({ player: { artist_hero: 'whole' } }))
    // ...how big the logo on them is, and whether the round picture is left off: a card of their own.
    const header = screen.getByText('Artist header').closest('section, div')!
    expect(header).toBeTruthy()
    fireEvent.click(within(screen.getByRole('group', { name: 'The logo’s size' })).getByRole('button', { name: 'Large' }))
    await vi.waitFor(() => expect(saved).toMatchObject({ player: { artist_logo: 'large' } }))
    expect(screen.getByRole('switch', { name: 'Hide round picture' })).toBeInTheDocument()
    fireEvent.click(within(screen.getByText('Track previews').closest('section')!).getByLabelText('On'))
    await vi.waitFor(() => expect(saved).toMatchObject({ track_previews: true }))
    // And artists sorted without "The".
    fireEvent.click(screen.getByLabelText(/Ignore articles like “The”/))
    await vi.waitFor(() => expect(saved).toMatchObject({ ignore_articles: true }))
  })

  it('fades when Next is held down, and skips at once on a click, unless told otherwise', async () => {
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter>
          <Fades />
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

  it('shows Between tracks’ advanced settings only in dev mode', async () => {
    dev = false
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter>
          <Fades />
        </MemoryRouter>
      </QueryClientProvider>,
    )
    expect(await screen.findByText('Smooth fades')).toBeInTheDocument()
    await new Promise((r) => setTimeout(r, 50))
    expect(screen.queryByRole('button', { name: 'Advanced' })).not.toBeInTheDocument()
  })

  it('sets how quiet a track’s ending and intro are, for smooth fades', async () => {
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter>
          <Fades />
        </MemoryRouter>
      </QueryClientProvider>,
    )
    expect(screen.queryByRole('slider', { name: 'Quiet ending below' })).not.toBeInTheDocument()
    fireEvent.click(await screen.findByRole('button', { name: 'Advanced' }))
    const ending = screen.getByRole('slider', { name: 'Quiet ending below' })
    expect(ending).toHaveValue('-20')
    expect(screen.getByText('\u221220 dB')).toBeInTheDocument()
    expect(screen.getByRole('slider', { name: 'Quiet intro below' })).toHaveValue('-16')
    fireEvent.change(ending, { target: { value: '-15' } })
    fireEvent.pointerUp(ending)
    await vi.waitFor(() => expect(saved).toMatchObject({ player: { fade_end_db: -15 } }))
    const intro = screen.getByRole('slider', { name: 'Quiet intro below' })
    fireEvent.change(intro, { target: { value: '-25' } })
    fireEvent.keyUp(intro)
    await vi.waitFor(() => expect(saved).toMatchObject({ player: { fade_start_db: -25 } }))
  })
})
