import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

const next = vi.fn()
const toggle = vi.fn()
const state = { status: 'playing', position: 30, volume: 0.5 }
vi.mock('../player/engine', () => ({
  getPlayerState: () => state,
  next: () => next(),
  previous: vi.fn(),
  seek: vi.fn(),
  setVolume: vi.fn(),
  toggle: () => toggle(),
  toggleMute: vi.fn(),
  toggleShuffle: vi.fn(),
  cycleRepeat: vi.fn(),
}))

const json = (d: unknown) => new Response(JSON.stringify(d), { headers: { 'content-type': 'application/json' } })
let prefs: Record<string, unknown>
let saved: Record<string, unknown>[]
beforeEach(() => {
  prefs = { shortcuts: {} }
  saved = []
  next.mockClear()
  toggle.mockClear()
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const path = new URL(input.url).pathname
      if (path === '/api/auth/me/preferences') {
        prefs = await input.json()
        saved.push(prefs)
      }
      return json({ id: 1, username: 'me', preferences: prefs })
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

async function show(children: React.ReactNode) {
  const { Shortcuts } = await import('./Shortcuts')
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={['/library/albums']}>
        <Shortcuts />
        <Routes>
          <Route
            path="*"
            element={
              <>
                <Where />
                {children}
              </>
            }
          />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

it('plays, skips and goes places from the keyboard, but not while typing', async () => {
  await show(<input aria-label="A field" />)
  fireEvent.keyDown(window, { key: 'n' })
  expect(next).toHaveBeenCalledTimes(1)
  fireEvent.keyDown(window, { key: ' ' })
  expect(toggle).toHaveBeenCalledTimes(1)
  fireEvent.keyDown(screen.getByRole('textbox', { name: 'A field' }), { key: 'n' })
  expect(next).toHaveBeenCalledTimes(1) // (typing)
  fireEvent.keyDown(window, { key: 'g' })
  fireEvent.keyDown(window, { key: 'r' })
  expect(screen.getByTestId('where')).toHaveTextContent('/play/radios')
})

it('follows one’s own keys, and they’re changed in Settings (a clash swaps)', async () => {
  const { ShortcutSettings } = await import('./ShortcutSettings')
  await show(<ShortcutSettings />)
  const row = (await screen.findByText('Next track')).closest('li')!
  expect(within(row).getByText('N')).toBeTruthy()
  fireEvent.click(within(row).getByRole('button', { name: 'Change: Next track' }))
  fireEvent.keyDown(window, { key: 'p' }) // (Previous’s key)
  await act(() => new Promise((r) => setTimeout(r, 950)))
  await waitFor(() => expect(saved.at(-1)?.shortcuts).toEqual({ next: 'P', previous: 'N' }))
  expect(screen.getByRole('status')).toHaveTextContent('P was Previous track (or back to its start), so that’s now N.')
  // The new key works at once.
  fireEvent.keyDown(window, { key: 'p' })
  expect(next).toHaveBeenCalledTimes(1)
})

it('steps to the previous or next artist or album with , and ., as the page’s arrows do', async () => {
  const { setPageSteps } = await import('../player/pageSteps')
  await show(null)
  // (Not on an artist’s or an album’s page: nothing.)
  fireEvent.keyDown(window, { key: '.' })
  expect(screen.getByTestId('where')).toHaveTextContent('/library/albums')
  act(() => setPageSteps({ previous: '/library/artists/7', next: '/library/artists/9' }))
  fireEvent.keyDown(window, { key: '.' })
  expect(screen.getByTestId('where')).toHaveTextContent('/library/artists/9')
  fireEvent.keyDown(window, { key: ',' })
  expect(screen.getByTestId('where')).toHaveTextContent('/library/artists/7')
  act(() => setPageSteps({ previous: null, next: '/library/artists/9' }))
  fireEvent.keyDown(window, { key: ',' }) // (the first: nothing before it)
  expect(screen.getByTestId('where')).toHaveTextContent('/library/artists/7')
  setPageSteps(null)
})

it('shows the queue, About and the lyrics beside the page, or in now playing while that’s open', async () => {
  const { closeNowPlaying, openNowPlaying, setPanel, useNowPlayingView } = await import('../player/nowPlaying')
  const { getPanels } = await import('../player/sidePanels')
  const Panel = () => <p data-testid="panel">{useNowPlayingView().panel ?? 'none'}</p>
  await show(<Panel />)
  const press = (key: string) => fireEvent.keyDown(window, { key })
  const panel = () => screen.getByTestId('panel').textContent

  press('i')
  expect(getPanels().info).toMatchObject({ shown: true, tab: 'about' })
  press('l')
  expect(getPanels().info).toMatchObject({ shown: true, tab: 'lyrics' })
  press('l')
  expect(getPanels().info.shown).toBe(false)
  press('q')
  expect(getPanels().queue.shown).toBe(true)
  press('q')
  expect(panel()).toBe('none') // (now playing’s own: left alone)

  act(() => openNowPlaying())
  const page = getPanels()
  for (const [key, shown] of [
    ['i', 'about'],
    ['l', 'lyrics'],
    ['q', 'queue'],
    ['q', 'none'],
  ]) {
    press(key)
    expect(panel()).toBe(shown)
  }
  expect(getPanels()).toBe(page) // (the page’s own: left alone)
  act(() => {
    setPanel(null)
    closeNowPlaying()
  })
})

it('leaves a key the person gave to something else', async () => {
  const { keysOf, shortcutFor } = await import('../player/shortcuts')
  const keys = keysOf({ home: 'I' })
  expect(shortcutFor(keys, 'I')).toBe('home')
  expect(keys.about).toBe('')
  expect(keysOf({}).about).toBe('I')
})
