import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { findSettings, settingsTabs, TABS } from '../settingsSearch'
import { SettingsLayout } from './SettingsLayout'

let admin = true
let owner = true
let kind = 'own'
let plexToo = false

beforeEach(() => {
  admin = true
  owner = true
  kind = 'own'
  plexToo = false
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request | string) => {
      const url = new URL(typeof input === 'string' ? input : input.url, 'http://localhost')
      const json = (body: unknown) => new Response(JSON.stringify(body), { headers: { 'content-type': 'application/json' } })
      if (url.pathname === '/api/auth/me')
        return json({ id: 1, username: 'me', email: null, thumb_url: null, is_admin: admin, preferences: {} })
      if (url.pathname === '/api/libraries')
        return json([
          {
            id: 1,
            machine_identifier: 'm',
            name: 'Home',
            kind,
            is_owner: owner,
            approved: true,
            connection_kind: 'local',
            music_section_keys: ['3'],
          },
          ...(plexToo
            ? [
                {
                  id: 2,
                  machine_identifier: 'p',
                  name: 'Plexy',
                  kind: 'plex',
                  is_owner: true,
                  approved: true,
                  connection_kind: 'local',
                  music_section_keys: ['1'],
                },
              ]
            : []),
        ])
      if (url.pathname === '/api/news/mine') return json({ enabled: false, feeds: [] })
      if (url.pathname === '/api/admin/services') return json([])
      if (url.pathname === '/api/admin/lidarr') return json({ configured: false })
      if (url.pathname === '/api/news/admin') return json({ enabled: false, feeds: [] })
      return json({})
    }),
  )
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

function Where() {
  return <p data-testid="where">{useLocation().pathname}</p>
}

function renderAt(path: string) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route
            path="/settings/*"
            element={
              <>
                <SettingsLayout />
                <Where />
              </>
            }
          />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

const all = { owner: true, admin: true, plex: true, news: true }

describe('Settings', () => {
  it('has five tabs, each opening on its first page', async () => {
    renderAt('/settings/play/layout')
    const tabs = await screen.findByRole('navigation', { name: 'Settings tabs' })
    expect(
      within(tabs)
        .getAllByRole('link')
        .map((a) => a.textContent),
    ).toEqual(['Common', 'Explore', 'Play', 'You', 'About'])
    expect(within(tabs).getByRole('link', { name: 'Play' })).toHaveAttribute('aria-current', 'page')
    expect(within(tabs).getByRole('link', { name: 'You' })).toHaveAttribute('href', '/settings/you/profile') // (its first page, not the address that leads there)
    expect(findSettings(settingsTabs(all), 'you')).toEqual({ to: '/settings/you/profile' })
    expect(findSettings(settingsTabs(all), '')).toEqual({ to: '/settings/common/library/folders' })
    // The tag history moved into the tag editor.
    expect(findSettings(settingsTabs(all), 'common/library/history')).toEqual({ to: '/library/edit/tags/history' })
    expect(findSettings(settingsTabs(all), 'files/history')).toEqual({ to: '/library/edit/tags/history' })
    // Every tab's own address leads into that tab (an old address never shadows one).
    for (const tab of settingsTabs(all)) {
      const found = findSettings(settingsTabs(all), tab.slug)
      expect('to' in found && found.to.startsWith(`/settings/${tab.slug}/`)).toBe(true)
    }
  })

  it('lists a tab’s pages in groups, with the open page’s parts under it', async () => {
    renderAt('/settings/common/services/gigs')
    const nav = await screen.findByRole('navigation', { name: 'Common settings' })
    expect(within(nav).getByText('Your music')).toBeInTheDocument()
    expect(within(nav).getByText('Admin')).toBeInTheDocument()
    expect(within(nav).getByRole('link', { name: 'Library' })).toHaveAttribute('href', '/settings/common/library/folders')
    expect(within(nav).getByRole('link', { name: 'humpback.network' })).toHaveAttribute('href', '/settings/common/network/general')
    // Services is open: its parts are listed; Library's aren't.
    expect(within(nav).getByRole('link', { name: 'Artwork' })).toHaveAttribute('href', '/settings/common/services/artwork')
    expect(within(nav).queryByRole('link', { name: 'Tools' })).toBeNull()
  })

  it('has importing from Plex in Library → Tools, and no Plex page', async () => {
    plexToo = true
    renderAt('/settings/common/library/tools')
    expect(await screen.findByRole('heading', { name: 'Import from Plex' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Disconnect' })).toBeInTheDocument()
    const nav = screen.getByRole('navigation', { name: 'Common settings' })
    expect(within(nav).queryByRole('link', { name: 'Plex' })).toBeNull()
  })

  it('has Last.fm and Lidarr added on Services → Other when wanted, news folded above', async () => {
    renderAt('/settings/common/services/other')
    const add = (await screen.findByRole('heading', { name: 'Add new source' })).closest('section')!
    expect(screen.getByRole('button', { name: 'Music news', expanded: false })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Where this server is' })).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'Lidarr' })).toBeNull()
    expect(within(add).getByRole('button', { name: 'Add Last.fm API' })).toBeInTheDocument()
    fireEvent.click(within(add).getByRole('button', { name: 'Add Lidarr' }))
    expect(await screen.findByRole('heading', { name: 'Lidarr' })).toBeInTheDocument()
  })

  it('keeps the owner’s and the admins’ pages to them', async () => {
    admin = false
    owner = false
    // Nothing in Common is theirs: its tab is gone, and its address leads to their first page.
    renderAt('/settings/common/users')
    const tabs = await screen.findByRole('navigation', { name: 'Settings tabs' })
    expect(
      within(tabs)
        .getAllByRole('link')
        .map((a) => a.textContent),
    ).toEqual(['Explore', 'Play', 'You', 'About'])
    expect(screen.getByTestId('where')).toHaveTextContent('/settings/explore/games/intro')
    const nav = screen.getByRole('navigation', { name: 'Explore settings' })
    expect(within(nav).queryByRole('link', { name: 'Playlist images' })).toBeNull()
    expect(within(nav).queryByRole('link', { name: 'Text logo fonts' })).toBeNull()
    // (An owner who isn't an admin has the library, without its tuning; someone with only a Plex
    // server, nothing here: theirs is on You → Export & import.)
    const mine = settingsTabs({ owner: true, admin: false, plex: false, news: false })
    const common = mine[0].groups.flatMap((g) => g.pages)
    expect(common.map((p) => p.slug)).toEqual(['library'])
    expect(common[0].parts!.map((p) => p.slug)).toEqual(['folders', 'tools'])
    expect(settingsTabs({ owner: false, admin: false, plex: true, news: false }).map((t) => t.slug)).not.toContain('common')
  })

  it('narrows the list to the pages that match a search, in every tab', async () => {
    renderAt('/settings/play/casting')
    const nav = await screen.findByRole('navigation', { name: 'Play settings' })
    const search = within(nav).getByRole('searchbox', { name: 'Search settings' })
    // By what's on a page: Ticketmaster's key is on Common → Services → Gigs.
    fireEvent.change(search, { target: { value: 'ticketmaster' } })
    expect(
      within(nav)
        .getAllByRole('link')
        .map((a) => a.textContent),
    ).toEqual(['Services', 'Gigs'])
    expect(within(nav).getByRole('link', { name: 'Gigs' })).toHaveAttribute('href', '/settings/common/services/gigs')
    // This tab's own pages come first.
    fireEvent.change(search, { target: { value: 'tap' } })
    expect(within(nav).getAllByRole('link')[0]).toHaveTextContent('Player')
    fireEvent.change(search, { target: { value: 'no such thing' } })
    expect(within(nav).getByText('No settings match.')).toBeInTheDocument()
    // Enter opens the first page found; Esc clears the search.
    fireEvent.change(search, { target: { value: 'equaliser' } })
    fireEvent.keyDown(search, { key: 'Enter' })
    expect(screen.getByTestId('where')).toHaveTextContent('/settings/play/player/audio')
    fireEvent.keyDown(search, { key: 'Escape' })
    expect(search).toHaveValue('')
  })

  it('sends the addresses from before to where their pages are now', async () => {
    renderAt('/settings/scrobbling')
    await screen.findByRole('navigation', { name: 'You settings' })
    expect(screen.getByTestId('where')).toHaveTextContent('/settings/you/account/scrobbling')
    const tabs = settingsTabs(all)
    const moved: [string, string][] = [
      ['common/music', 'common/library/folders'],
      ['player/playing/sound', 'play/player/audio'],
      ['services/musicbrainz', 'common/services/music'],
      ['export/logos', 'common/library/tools'],
      ['common/plex', 'common/library/tools'],
      ['other-servers', 'common/network/general'],
      ['about', 'about/about'],
      ['jobs', 'about/jobs'],
    ]
    for (const [old, now] of moved) {
      const first = findSettings(tabs, old)
      expect(first).toEqual({ to: `/settings/${now}` })
      // …and where it leads is a page that's there.
      const then = findSettings(tabs, now)
      expect('to' in then ? findSettings(tabs, then.to.slice('/settings/'.length)) : then).toHaveProperty('page')
    }
    // Unknown files moved out of Settings, to the tag editor.
    for (const old of ['files/unknown', 'common/library/scans', 'common/library/unknown'])
      expect(findSettings(tabs, old)).toEqual({ to: '/library/edit/tags/unknown' })
  })

  it('has every page’s name once within its tab, and an address of its own', () => {
    const seen = new Set<string>()
    for (const tab of TABS)
      for (const page of tab.groups.flatMap((g) => g.pages))
        for (const part of page.parts ?? [undefined]) {
          const at = [tab.slug, page.slug, part?.slug].filter(Boolean).join('/')
          expect(seen.has(at)).toBe(false)
          seen.add(at)
          expect(findSettings(settingsTabs(all), at)).toHaveProperty('page.slug', page.slug)
        }
  })
})
