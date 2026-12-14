import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { endTour, placeBubble, startTour } from '../tour'
import { TourHost, TourOffer } from './Tour'

function json(body: unknown) {
  return new Response(JSON.stringify(body), { headers: { 'content-type': 'application/json' } })
}

beforeEach(() => {
  // (jsdom lays nothing out: everything is somewhere on screen here.)
  vi.spyOn(Element.prototype, 'getBoundingClientRect').mockReturnValue({
    top: 100,
    left: 100,
    width: 200,
    height: 50,
    bottom: 150,
    right: 300,
    x: 100,
    y: 100,
    toJSON: () => ({}),
  } as DOMRect)
  Element.prototype.scrollIntoView = vi.fn()
})
afterEach(() => {
  act(() => endTour())
  cleanup()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

it('shows the steps whose things are on screen, back and forth, and ends with Esc', async () => {
  render(
    <MemoryRouter initialEntries={['/play']}>
      <main>
        <section data-widget="played">
          <ul>
            <li>A tile</li>
          </ul>
        </section>
      </main>
      <aside aria-label="Sidebar">The sidebar</aside>
      <TourHost />
    </MemoryRouter>,
  )
  act(() => startTour('play'))
  // Of Play's steps, three have their things here: the widget, a tile in it, the sidebar.
  const first = await screen.findByRole('dialog', { name: 'Your home' }, { timeout: 3000 })
  expect(first.textContent).toContain('1 of 3')
  await waitFor(() => expect(document.activeElement).toBe(first))
  fireEvent.keyDown(document, { key: 'ArrowRight' })
  expect(screen.getByRole('dialog', { name: 'Quick menu' }).textContent).toContain('2 of 3')
  fireEvent.click(screen.getByRole('button', { name: 'Next' }))
  expect(screen.getByRole('dialog', { name: 'The sidebar' })).toBeTruthy()
  expect(screen.getByRole('button', { name: 'Done' })).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Back' }))
  expect(screen.getByRole('dialog', { name: 'Quick menu' })).toBeTruthy()
  // Other keys wait (the app's shortcuts don't run under it).
  const space = new KeyboardEvent('keydown', { key: 'k', bubbles: true, cancelable: true })
  document.body.dispatchEvent(space)
  expect(space.defaultPrevented).toBe(true)
  fireEvent.keyDown(document, { key: 'Escape' })
  expect(screen.queryByRole('dialog')).toBeNull()
})

it('puts the bubble under what is lit, else over it, else beside it', () => {
  expect(placeBubble({ top: 100, left: 100, width: 200, height: 50 }, 150, 1000, 800)).toEqual({ top: 162, left: 40, width: 320 })
  expect(placeBubble({ top: 600, left: 100, width: 200, height: 150 }, 150, 1000, 800)).toEqual({ top: 438, left: 40, width: 320 })
  // A tall sidebar: beside it.
  expect(placeBubble({ top: 10, left: 0, width: 240, height: 780 }, 150, 1000, 800)).toEqual({ top: 325, left: 252, width: 320 })
})

it('is offered once to a new account with a library, once Get started is done, and remembers the answer', async () => {
  const sent: unknown[] = []
  let setUp = false
  const queryClient = new QueryClient()
  const fetchMock = vi.fn(async (req: Request) => {
    const path = new URL(req.url).pathname
    if (req.method === 'PUT') {
      sent.push(await req.json())
      return json({ id: 1, username: 'a', preferences: sent.at(-1) })
    }
    if (path === '/api/libraries') return json([{ id: 1, kind: 'own', music_section_keys: ['3'] }])
    return json({ id: 1, username: 'a', preferences: { tour_offered: false, get_started: { step: 'done', done: setUp } } })
  })
  vi.stubGlobal('fetch', fetchMock)
  render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={['/play']}>
        <TourOffer />
      </MemoryRouter>
    </QueryClientProvider>,
  )
  // Not while Get started is still to finish: it pops up once that's done.
  await waitFor(() => expect(fetchMock.mock.calls.length).toBeGreaterThanOrEqual(2))
  expect(screen.queryByText('New here?')).toBeNull()
  setUp = true
  await act(() => queryClient.invalidateQueries())
  expect(await screen.findByText('New here?')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'No thanks' }))
  await waitFor(() => expect(sent.length).toBe(1))
  expect((sent[0] as { tour_offered: boolean }).tour_offered).toBe(true)
  await waitFor(() => expect(screen.queryByText('New here?')).toBeNull())
})
