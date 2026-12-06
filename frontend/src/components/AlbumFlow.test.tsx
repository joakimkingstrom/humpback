import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router'
import { afterEach, beforeEach, expect, it, onTestFinished, vi } from 'vitest'
import type { FlowMode } from '../albumViews'
import { AlbumFlow } from './AlbumFlow'

const albums = Array.from({ length: 30 }, (_, i) => ({
  rating_key: 500 + i,
  title: `Album ${i + 1}`,
  thumb: null,
  year: 1990 + i,
  release_type: i === 1 ? 'EP' : 'Album',
  user_rating: null,
  plays: i === 1 ? 1 : 12,
  artist_rating_key: 900,
  artist_title: 'Portishead',
}))
/** The albums fetched so far, in a list as long as the library (the rest not fetched yet). */
const listOf = (loaded: typeof albums, total = 120) => [...loaded, ...Array.from<null>({ length: total - loaded.length }).fill(null)]
let asked: URL[] = []

beforeEach(() => {
  asked = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const url = new URL(input.url)
      asked.push(url)
      const keys = url.searchParams.getAll('albums').map(Number)
      const body = { albums: keys.map((k) => ({ rating_key: k, tracks: [{ title: 'Roads', duration_ms: 302_000, disc: 1, number: 1 }] })) }
      return new Response(JSON.stringify(body), { headers: { 'content-type': 'application/json' } })
    }),
  )
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

function renderFlow(
  mode: FlowMode = 'stage',
  want = vi.fn(),
  list: ((typeof albums)[number] | null)[] = listOf(albums),
  remember?: string,
) {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={['/library/albums']}>
        <Routes>
          <Route
            path="/library/albums"
            element={<AlbumFlow serverId={1} albums={list} total={120} mode={mode} want={want} remember={remember} />}
          />
          <Route path="/library/albums/:key" element={<p>the album page</p>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

const stage = (mode = 'on a stage') => screen.getByRole('region', { name: `Albums, ${mode}` })

it('moves through the albums with the keys anywhere on the page, saying which one it is', () => {
  renderFlow()
  expect(screen.getByRole('link', { name: 'Album 1' })).toHaveAttribute('href', '/library/albums/500')
  expect(screen.getByText('1 of 120')).toBeInTheDocument()
  // Quick presses all count; no need to click the albums first.
  fireEvent.keyDown(document.body, { key: 'ArrowRight' })
  fireEvent.keyDown(document.body, { key: 'ArrowRight' })
  expect(screen.getByRole('link', { name: 'Album 3' })).toBeInTheDocument()
  fireEvent.keyDown(document.body, { key: 'ArrowLeft' })
  expect(screen.getByRole('link', { name: 'Album 2' })).toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'Portishead' }).parentElement).toHaveTextContent(/Portishead.*1991 · EP · 1 play$/)
  fireEvent.keyDown(document.body, { key: 'End' })
  expect(screen.getByText('120 of 120')).toBeInTheDocument() // the library's last, not the last fetched
  fireEvent.click(screen.getByRole('button', { name: 'Previous album' }))
  expect(screen.getByText('119 of 120')).toBeInTheDocument()
})

it('leaves the keys alone while typing', () => {
  renderFlow()
  const field = document.createElement('input')
  document.body.appendChild(field)
  fireEvent.keyDown(field, { key: 'ArrowRight' })
  expect(screen.getByText('1 of 120')).toBeInTheDocument()
  field.remove()
})

it('says which albums are in view, to have them fetched', async () => {
  const want = vi.fn()
  renderFlow('stage', want)
  expect(want).toHaveBeenLastCalledWith(0, expect.any(Number))
  fireEvent.keyDown(document.body, { key: 'PageDown' })
  // The ten on, and what's around them (once it has got there).
  await vi.waitFor(() => expect(want.mock.lastCall![1]).toBeGreaterThanOrEqual(10))
  expect(want.mock.lastCall![0]).toBeLessThanOrEqual(10)
})

it('has a slider as long as the library, and blank sleeves where albums have not arrived', () => {
  renderFlow()
  const slider = screen.getByRole('slider', { name: 'Move through the albums' })
  expect(slider).toHaveAttribute('max', '119')
  fireEvent.change(slider, { target: { value: '100' } })
  // Not fetched yet: no title, nothing to rate or open; the position says where it is.
  expect(screen.getByText('101 of 120')).toBeInTheDocument()
  expect(screen.queryByRole('link', { name: 'Album 30' })).toBeNull()
  fireEvent.keyDown(document.body, { key: 'Enter' })
  expect(screen.queryByText('the album page')).toBeNull()
})

it('brings a clicked album to the front, and opens the one in front', () => {
  renderFlow('crate')
  const third = stage('as a crate of records').querySelector('[data-index="2"]')!
  fireEvent.pointerDown(third, { button: 0, pointerId: 1, clientX: 10, clientY: 10 })
  fireEvent.pointerUp(third, { button: 0, pointerId: 1, clientX: 10, clientY: 10 })
  expect(screen.getByText('3 of 120')).toBeInTheDocument()
  fireEvent.keyDown(document.body, { key: 'Enter' })
  expect(screen.getByText('the album page')).toBeInTheDocument()
})

it('asks for the track lists of the albums in the crate, for the backs of the sleeves', async () => {
  renderFlow('crate')
  await vi.waitFor(() => expect(asked.some((u) => u.pathname === '/api/servers/1/library/tracklists')).toBe(true))
  const lists = asked.find((u) => u.pathname === '/api/servers/1/library/tracklists')!
  expect(lists.searchParams.getAll('albums').slice(0, 3)).toEqual(['500', '501', '502'])
  // Wear: shown under the album in the crate.
  expect(screen.getByText('1990 · 12 plays')).toBeInTheDocument()
  expect(screen.getByText('1990 · 12 plays').parentElement?.querySelector('.bg-accent')).not.toBeNull()
})

/** A trackpad swipe's wheel events: rising, then a long tail falling off. */
function wheel(el: Element, start: number, sign = 1) {
  let t = start
  const deltas = [6, 20, 60, 90]
  for (let d = 84; d >= 1; d *= 0.94) deltas.push(Math.round(d))
  for (const d of deltas) {
    const e = new WheelEvent('wheel', { deltaY: sign * d, bubbles: true, cancelable: true })
    Object.defineProperty(e, 'timeStamp', { value: (t += 16) })
    fireEvent(el, e)
  }
  return t
}

it('moves one album for a swipe of the wheel, however long it goes on, and more for swipes close together', () => {
  renderFlow()
  const el = stage()
  const first = wheel(el, 0)
  expect(first).toBeGreaterThan(1000) // a long tail
  expect(screen.getByText('2 of 120')).toBeInTheDocument()
  // After a rest: one more.
  const second = wheel(el, first + 1500)
  expect(screen.getByText('3 of 120')).toBeInTheDocument()
  // Straight after: one more, then it builds up (the third in a row moves two).
  const third = wheel(el, second + 150)
  expect(screen.getByText('4 of 120')).toBeInTheDocument()
  wheel(el, third + 150)
  expect(screen.getByText('6 of 120')).toBeInTheDocument()
})

it('moves back with a swipe the other way', () => {
  renderFlow()
  fireEvent.keyDown(document.body, { key: 'PageDown' })
  expect(screen.getByText('11 of 120')).toBeInTheDocument()
  wheel(stage(), 0, -1)
  expect(screen.getByText('10 of 120')).toBeInTheDocument()
})

it('jumps to a letter, lighting the one the album in front is under', () => {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={['/library/albums']}>
        <Routes>
          <Route
            path="/library/albums"
            element={
              <AlbumFlow
                serverId={1}
                albums={listOf(albums)}
                total={120}
                mode="crate"
                index={[
                  { label: 'B', position: 0 },
                  { label: 'P', position: 12 },
                  { label: 'R', position: 20 },
                ]}
              />
            }
          />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
  const jump = screen.getByRole('navigation', { name: 'Jump to' })
  expect(jump.querySelectorAll('button')).toHaveLength(26) // A to Z
  expect(screen.getByRole('button', { name: 'Jump to B' })).toHaveAttribute('aria-current', 'true')
  // Nothing starts with an A: dimmed, nothing to jump to.
  expect(screen.getByRole('button', { name: 'Jump to A' })).toBeDisabled()
  fireEvent.click(screen.getByRole('button', { name: 'Jump to R' }))
  expect(screen.getByText('21 of 120')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Jump to R' })).toHaveAttribute('aria-current', 'true')
  expect(screen.getByRole('button', { name: 'Jump to B' })).not.toHaveAttribute('aria-current')
})

it('pops out the narrower jumps under a letter with many albums, a moment after resting on it', () => {
  vi.useFakeTimers()
  onTestFinished(() => void vi.useRealTimers())
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={['/library/albums']}>
        <Routes>
          <Route
            path="/library/albums"
            element={
              <AlbumFlow
                serverId={1}
                albums={listOf(albums)}
                total={120}
                mode="crate"
                index={[
                  { label: 'B', position: 0 },
                  {
                    label: 'L',
                    position: 12,
                    parts: [
                      { label: 'LAB', position: 12 },
                      { label: 'LAC', position: 30 },
                      { label: 'LE', position: 44 },
                    ],
                  },
                ]}
              />
            }
          />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
  const l = screen.getByRole('button', { name: 'Jump to L' })
  fireEvent.mouseEnter(l)
  expect(screen.queryByRole('group', { name: 'Within L' })).toBeNull() // (not straight away)
  act(() => vi.advanceTimersByTime(1000))
  const within = screen.getByRole('group', { name: 'Within L' })
  expect([...within.querySelectorAll('button')].map((b) => b.textContent)).toEqual(['LAB', 'LAC', 'LE'])
  fireEvent.click(screen.getByRole('button', { name: 'Jump to LAC' }))
  expect(screen.getByText('31 of 120')).toBeInTheDocument()
  expect(screen.queryByRole('group', { name: 'Within L' })).toBeNull()
})

it('has no letters to jump to without an index (the sorts that have none)', () => {
  renderFlow()
  expect(screen.queryByRole('navigation', { name: 'Jump to' })).toBeNull()
})

/** A click on an album (pointer down and up in the same place). */
function click(el: Element) {
  fireEvent.pointerDown(el, { button: 0, pointerId: 1, clientX: 10, clientY: 10 })
  fireEvent.pointerUp(el, { button: 0, pointerId: 1, clientX: 10, clientY: 10 })
}
const front = (mode = 'on a stage') => stage(mode).querySelector('[data-index="0"]')!

it('explains the first click: a click opens the album, a double click flips it', async () => {
  localStorage.removeItem('plekstender.album-flip-hint')
  renderFlow()
  click(front())
  const dialog = await screen.findByRole('dialog', {}, { timeout: 2000 })
  expect(dialog).toHaveTextContent(/double click/)
  expect(dialog).toHaveTextContent(
    'A click opens the album’s page. A double click flips the cover round to its back showing its track list (the F key does too; a click, F again or Esc flips it back).',
  )
  fireEvent.click(screen.getByRole('button', { name: 'Open the album' }))
  expect(screen.getByText('the album page')).toBeInTheDocument()
  expect(localStorage.getItem('plekstender.album-flip-hint')).toBe('1')
})

it('opens the album on a click once that has been explained, after a moment for a second click', async () => {
  localStorage.setItem('plekstender.album-flip-hint', '1')
  renderFlow()
  click(front())
  expect(screen.queryByText('the album page')).toBeNull() // waiting to see if it's a double click
  expect(await screen.findByText('the album page', {}, { timeout: 2000 })).toBeInTheDocument()
  localStorage.clear()
})

it('flips the album on a double click, with its record, and back with Escape or another album', async () => {
  localStorage.setItem('plekstender.album-flip-hint', '1')
  renderFlow('stage')
  expect(document.querySelector('.flow-lp')).toBeNull()
  click(front())
  click(front())
  expect(document.querySelector('.flow-lp')).not.toBeNull()
  expect(screen.queryByText('the album page')).toBeNull() // it didn't open
  await new Promise((r) => setTimeout(r, 400))
  expect(screen.queryByText('the album page')).toBeNull()
  fireEvent.keyDown(document.body, { key: 'Escape' })
  await vi.waitFor(() => expect(document.querySelector('.flow-lp')).toBeNull(), { timeout: 3000 })
  // The F key too; and moving to another album puts it back.
  fireEvent.keyDown(document.body, { key: 'f' })
  expect(document.querySelector('.flow-lp')).not.toBeNull()
  fireEvent.keyDown(document.body, { key: 'ArrowRight' })
  await vi.waitFor(() => expect(document.querySelector('.flow-lp')).toBeNull(), { timeout: 3000 })
  localStorage.clear()
})

it('asks for the track list of a flipped album on the Stage (and not before)', async () => {
  renderFlow('stage')
  expect(asked.some((u) => u.pathname.endsWith('/tracklists'))).toBe(false)
  fireEvent.keyDown(document.body, { key: 'f' })
  await vi.waitFor(() => expect(asked.some((u) => u.pathname.endsWith('/tracklists'))).toBe(true))
})

it('draws EPs and singles on smaller sleeves than albums', () => {
  const sizes = listOf(albums.map((a, i) => ({ ...a, release_type: i === 0 ? 'Single' : i === 1 ? 'EP' : 'Album' })))
  renderFlow('stage', vi.fn(), sizes)
  const scale = (i: number) =>
    (stage()
      .querySelector<HTMLElement>(`[data-index="${i}"]`)!
      .style.transform.match(/scale\(([\d.]+)\)/) ?? [])[1]
  expect(Number(scale(0))).toBeCloseTo(7 / 12, 3)
  expect(Number(scale(1))).toBeCloseTo(10 / 12, 3)
  expect(scale(2)).toBeUndefined() // a 12 inch is full size
})

it('moves with the slider', () => {
  renderFlow()
  fireEvent.change(screen.getByRole('slider', { name: 'Move through the albums' }), { target: { value: '9' } })
  expect(screen.getByRole('link', { name: 'Album 10' })).toBeInTheDocument()
})

it('comes back to the album it was on, from the album and back', () => {
  renderFlow('stage', vi.fn(), listOf(albums), 'test-list')
  fireEvent.keyDown(document.body, { key: 'PageDown' })
  fireEvent.keyDown(document.body, { key: 'ArrowRight' })
  expect(screen.getByText('12 of 120')).toBeInTheDocument()
  fireEvent.keyDown(document.body, { key: 'Enter' })
  expect(screen.getByText('the album page')).toBeInTheDocument()
  cleanup()
  // Back: the same list, in the crate too.
  renderFlow('crate', vi.fn(), listOf(albums), 'test-list')
  expect(screen.getByText('12 of 120')).toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'Album 12' })).toBeInTheDocument()
  cleanup()
  // Another list starts at its first album.
  renderFlow('stage', vi.fn(), listOf(albums), 'another-list')
  expect(screen.getByText('1 of 120')).toBeInTheDocument()
})

it('goes straight back to where it was, before the album there has arrived', () => {
  renderFlow('stage', vi.fn(), listOf(albums), 'long-list')
  fireEvent.keyDown(document.body, { key: 'PageDown' })
  fireEvent.keyDown(document.body, { key: 'PageDown' })
  fireEvent.keyDown(document.body, { key: 'PageDown' })
  expect(screen.getByText('31 of 120')).toBeInTheDocument()
  cleanup()
  // Only the first 20 fetched this time (what is at 31 isn't): it's at 31 all the same, and the
  // album fills in when its page arrives.
  const { rerender } = renderFlow('stage', vi.fn(), listOf(albums.slice(0, 20)), 'long-list')
  expect(screen.getByText('31 of 120')).toBeInTheDocument()
  expect(screen.queryByRole('link', { name: 'Album 31' })).toBeNull()
  const more = Array.from({ length: 40 }, (_, i) => ({ ...albums[0], rating_key: 500 + i, title: `Album ${i + 1}` }))
  rerender(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={['/library/albums']}>
        <Routes>
          <Route
            path="/library/albums"
            element={<AlbumFlow serverId={1} albums={listOf(more)} total={120} mode="stage" want={vi.fn()} remember="long-list" />}
          />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
  expect(screen.getByRole('link', { name: 'Album 31' })).toBeInTheDocument()
})

const lpShown = () => document.querySelector<HTMLElement>('.flow-lp')?.style.visibility === ''

it('lets an open album flip back first, and only then moves to the next one', async () => {
  renderFlow('stage')
  fireEvent.keyDown(document.body, { key: 'f' })
  await vi.waitFor(() => expect(lpShown()).toBe(true), { timeout: 3000 }) // turned, and the record out
  fireEvent.keyDown(document.body, { key: 'ArrowRight' })
  await new Promise((r) => setTimeout(r, 120))
  expect(screen.getByText('1 of 120')).toBeInTheDocument() // still on the same album, going back
  expect(document.querySelector('.flow-lp')).not.toBeNull()
  await vi.waitFor(() => expect(screen.getByText('2 of 120')).toBeInTheDocument(), { timeout: 4000 })
  await vi.waitFor(() => expect(document.querySelector('.flow-lp')).toBeNull(), { timeout: 1000 })
  expect(front()).toBeTruthy()
})

it('only moves to the last place asked for while an album is flipping back', async () => {
  renderFlow('stage')
  fireEvent.keyDown(document.body, { key: 'f' })
  await vi.waitFor(() => expect(lpShown()).toBe(true), { timeout: 3000 })
  fireEvent.keyDown(document.body, { key: 'ArrowRight' })
  fireEvent.keyDown(document.body, { key: 'ArrowRight' })
  fireEvent.keyDown(document.body, { key: 'End' })
  await vi.waitFor(() => expect(screen.getByText('120 of 120')).toBeInTheDocument(), { timeout: 4000 })
})

it('only shows the record once the album has turned round, then slides it out', async () => {
  renderFlow('stage')
  fireEvent.keyDown(document.body, { key: 'f' })
  expect(document.querySelector('.flow-lp')).not.toBeNull()
  expect(lpShown()).toBe(false) // not while it turns
  await vi.waitFor(() => expect(lpShown()).toBe(true), { timeout: 3000 })
})

it('keeps the record inside the plastic of an album that has not been played', async () => {
  const sealed = listOf(albums.map((a, i) => (i === 0 ? { ...a, plays: 0 } : a)))
  renderFlow('crate', vi.fn(), sealed)
  fireEvent.keyDown(document.body, { key: 'f' })
  await new Promise((r) => setTimeout(r, 1200)) // longer than the album takes to turn
  expect(lpShown()).toBe(false)
  fireEvent.keyDown(document.body, { key: 'Escape' })
})

it('stands smaller sleeves on the same floor in the crate (scaled about the foot, not moved down)', () => {
  const sizes = listOf(albums.map((a, i) => ({ ...a, release_type: i === 0 ? 'Single' : 'Album' })))
  renderFlow('crate', vi.fn(), sizes)
  const transform = (stage('as a crate of records').querySelector<HTMLElement>('[data-index="0"]') as HTMLElement).style.transform
  expect(transform).toMatch(/scale\(0\.58/)
  expect(transform).not.toMatch(/translateY\(/)
})

it('turns a flipped album back to its front with a click on its back (its tracks still play)', async () => {
  localStorage.setItem('plekstender.album-flip-hint', '1')
  renderFlow('stage')
  fireEvent.keyDown(document.body, { key: 'f' })
  await vi.waitFor(() => expect(lpShown()).toBe(true), { timeout: 3000 })
  // The back's track list takes clicks on its tracks only: the rest of it reaches the album.
  const list = await screen.findByRole('list', { name: /its tracks/ })
  expect(list.className).toContain('pointer-events-none')
  for (const b of within(list).queryAllByRole('listitem')) expect(b.className).toContain('pointer-events-auto')
  click(front())
  await vi.waitFor(() => expect(document.querySelector('.flow-lp')).toBeNull(), { timeout: 3000 })
  expect(screen.queryByText('the album page')).toBeNull() // (turned back, not opened)
  localStorage.clear()
})
