import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { Link, MemoryRouter, Route, Routes } from 'react-router'
import { afterEach, expect, it, vi } from 'vitest'
import { Announce, SkipLink } from './components/Announce'
import { TabNav } from './components/TabNav'
import { PageTitle } from './components/ui'
import { PageName } from './pageName'

const player = vi.hoisted(() => ({ now: { status: 'idle', items: [] as { artist: string; title: string }[], index: 0 } }))
vi.mock('./player/playingOn', () => ({ useShownPlayer: () => player.now }))

afterEach(() => {
  cleanup()
  player.now = { status: 'idle', items: [], index: 0 }
})

const app = (at: string) => (
  <MemoryRouter initialEntries={[at]}>
    <SkipLink />
    <Announce />
    <main id="content" tabIndex={-1}>
      <Routes>
        <Route
          path="/history/scrobbles"
          element={
            <>
              <PageTitle>History</PageTitle>
              <TabNav label="History" tabs={[{ to: '/history/scrobbles', label: 'Scrobbles' }]} />
              <Link to="/album">OK Computer</Link>
            </>
          }
        />
        <Route path="/album" element={<PageName name="OK Computer" />} />
      </Routes>
    </main>
  </MemoryRouter>
)

it('names the page by its tab, then by what it’s about, and says so as it opens', async () => {
  render(app('/history/scrobbles'))
  await waitFor(() => expect(document.title).toBe('Scrobbles · History · Humpback'))
  // (Not said as the app opens: the window's title is.)
  expect(screen.queryByText('Scrobbles · History')).toBeNull()

  const link = screen.getByText('OK Computer')
  link.focus()
  fireEvent.click(link)
  await waitFor(() => expect(document.title).toBe('OK Computer · Humpback'))
  expect(screen.getByText('OK Computer')).toHaveAttribute('aria-live', 'polite')
  // The link went with its page: the focus is on the new one.
  expect(screen.getByRole('main')).toHaveFocus()
})

it('says each track as it starts', () => {
  const { rerender } = render(app('/album'))
  const items = [
    { artist: 'Radiohead', title: 'Airbag' },
    { artist: 'Radiohead', title: 'Lucky' },
  ]
  player.now = { status: 'playing', items, index: 0 }
  rerender(app('/album'))
  expect(screen.getByText('Now playing: Radiohead, Airbag')).toHaveAttribute('aria-live', 'polite')
  player.now = { status: 'playing', items, index: 1 }
  rerender(app('/album'))
  expect(screen.getByText('Now playing: Radiohead, Lucky')).toBeInTheDocument()
})

it('skips to the page', () => {
  render(app('/album'))
  fireEvent.click(screen.getByText('Skip to content'))
  expect(screen.getByRole('main')).toHaveFocus()
})
