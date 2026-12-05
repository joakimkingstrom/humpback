import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { PlayerSettingsPage } from './SettingsTabs'

let prefs: Record<string, unknown>
let saved: Record<string, unknown>[]
beforeEach(() => {
  prefs = {}
  saved = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const url = new URL(input.url)
      const json = (body: unknown) => new Response(JSON.stringify(body), { headers: { 'content-type': 'application/json' } })
      if (url.pathname === '/api/auth/me/preferences') {
        const body = await input.json()
        saved.push(body)
        prefs = { ...prefs, ...body }
        return json({ id: 1, username: 'me', is_admin: false, preferences: prefs })
      }
      if (url.pathname === '/api/auth/me') return json({ id: 1, username: 'me', is_admin: false, preferences: prefs })
      return json([])
    }),
  )
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it('turns loudness levelling on, with the preamp and the rest', async () => {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={['/settings/player/playing/sound']}>
        <Routes>
          <Route path="/settings/player/:part/:sub?" element={<PlayerSettingsPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
  const levelling = await screen.findByRole('switch', { name: 'Loudness levelling' })
  expect(levelling).toHaveAttribute('aria-checked', 'false')
  // (Off: what goes with it is dimmed; the limiter can't be switched.)
  expect(screen.getByRole('switch', { name: 'Limiter' })).toBeDisabled()
  fireEvent.click(levelling)
  await waitFor(() => expect(saved.at(-1)).toMatchObject({ player: { loudness: true, limiter: true, preamp_db: 0 } }))
  expect(await screen.findByRole('switch', { name: 'Loudness levelling' })).toHaveAttribute('aria-checked', 'true')
  fireEvent.click(screen.getByRole('button', { name: /^Preamp/ }))
  fireEvent.click(screen.getByRole('option', { name: '+4 dB' }))
  await waitFor(() => expect(saved.at(-1)).toMatchObject({ player: { preamp_db: 4 } }))
  fireEvent.click(screen.getByRole('switch', { name: 'Downmix to stereo' }))
  await waitFor(() => expect(saved.at(-1)).toMatchObject({ player: { downmix: true } }))
})

it('splits Playing into its parts, each its own page', async () => {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={['/settings/player/playing']}>
        <Routes>
          <Route path="/settings/player/:part/:sub?" element={<PlayerSettingsPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
  // (The old address lands on the first part.)
  const nav = screen.getByRole('navigation', { name: 'Player settings' })
  expect(screen.getByRole('heading', { name: 'Tapping and holding' })).toBeInTheDocument()
  expect(await screen.findByRole('radiogroup', { name: 'Tapping a cover' })).toBeInTheDocument()
  expect(screen.queryByRole('switch', { name: 'Loudness levelling' })).toBeNull()
  expect(within(nav).getByRole('link', { name: 'Playing' })).toHaveAttribute('href', '/settings/player/playing/taps')
  fireEvent.click(within(nav).getByRole('link', { name: 'Autoplay and history' }))
  expect(await screen.findByRole('heading', { name: 'Autoplay and history' })).toBeInTheDocument()
  expect(screen.getByText('Record what plays')).toBeInTheDocument()
  expect(screen.queryByRole('radiogroup', { name: 'Tapping a cover' })).toBeNull()
  fireEvent.click(within(nav).getByRole('link', { name: 'Sound' }))
  expect(await screen.findByRole('switch', { name: 'Loudness levelling' })).toBeInTheDocument()
  expect(screen.getByRole('heading', { name: 'Quality' })).toBeInTheDocument()
  // Elsewhere, Playing's parts fold away.
  fireEvent.click(within(nav).getByRole('link', { name: 'Fades and skipping' }))
  await waitFor(() => expect(within(nav).queryByRole('link', { name: 'Sound' })).toBeNull())
})
