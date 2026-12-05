import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { Suspense } from 'react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

const player = { status: 'paused' }
vi.mock('./player/engine', () => ({ getPlayerState: () => player }))

beforeEach(() => {
  vi.resetModules()
  sessionStorage.clear()
  player.status = 'paused'
})
afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

const lazyPages = () => import('./lazyPages')
const show = (Page: React.ComponentType<{ name?: string }>) =>
  render(
    <Suspense fallback={<p>Waiting</p>}>
      <Page name="Pool" />
    </Suspense>,
  )

it('loads a page when it is first shown, by its name in its file', async () => {
  const { pages } = await lazyPages()
  const load = vi.fn(async () => ({
    AlbumPage: ({ name }: { name?: string }) => <h1>Album {name}</h1>,
    ArtistPage: () => <h1>Artist</h1>,
    SORTS: ['title'],
  }))
  const { AlbumPage, ArtistPage } = pages(load, 'AlbumPage', 'ArtistPage')
  expect(load).not.toHaveBeenCalled()
  show(AlbumPage)
  expect(screen.getByText('Waiting')).toBeInTheDocument()
  expect(await screen.findByRole('heading', { name: 'Album Pool' })).toBeInTheDocument()
  cleanup()
  show(ArtistPage)
  expect(await screen.findByRole('heading', { name: 'Artist' })).toBeInTheDocument()
})

it('loads the rest in the background, one file at a time', async () => {
  vi.useFakeTimers()
  const { pages, loadTheRest } = await lazyPages()
  const order: string[] = []
  let first!: () => void
  pages(() => new Promise<{ A: () => null }>((done) => ((first = () => done({ A: () => null })), order.push('a'))), 'A')
  pages(async () => (order.push('b'), Promise.reject(new Error('gone'))) as Promise<{ B: () => null }>, 'B')
  pages(async () => (order.push('c'), { C: () => null }), 'C')
  loadTheRest(2000)
  await vi.advanceTimersByTimeAsync(1900)
  expect(order).toEqual([]) // (the page you landed on comes first)
  await vi.advanceTimersByTimeAsync(200)
  expect(order).toEqual(['a']) // (the second waits for the first)
  first()
  await vi.advanceTimersByTimeAsync(0)
  expect(order).toEqual(['a', 'b', 'c']) // (one that fails doesn't stop the others)
})

it("doesn't load the rest for someone saving data", async () => {
  vi.useFakeTimers()
  vi.stubGlobal('navigator', { connection: { saveData: true } })
  const { pages, loadTheRest } = await lazyPages()
  const load = vi.fn(async () => ({ A: () => null }))
  pages(load, 'A')
  loadTheRest(0)
  await vi.advanceTimersByTimeAsync(20_000)
  expect(load).not.toHaveBeenCalled()
})

it("reloads once when a page's file is gone (an update), if nothing is playing", async () => {
  const { pages, browser } = await lazyPages()
  browser.reload = vi.fn()
  const gone = () => Promise.reject(new Error('Failed to fetch dynamically imported module')) as Promise<{ A: () => null }>
  show(pages(gone, 'A').A)
  await vi.waitFor(() => expect(browser.reload).toHaveBeenCalledTimes(1))
  expect(screen.queryByRole('button', { name: 'Reload' })).not.toBeInTheDocument()
  // Still gone after that reload: it says so, and doesn't go round again.
  cleanup()
  show(pages(gone, 'A').A)
  fireEvent.click(await screen.findByRole('button', { name: 'Reload' }))
  expect(screen.getByText(/couldn’t be loaded/)).toBeInTheDocument()
  expect(browser.reload).toHaveBeenCalledTimes(2) // (the button's)
})

it('leaves the music playing: it asks first', async () => {
  player.status = 'playing'
  const { pages, browser } = await lazyPages()
  browser.reload = vi.fn()
  show(pages(() => Promise.reject(new Error('gone')) as Promise<{ A: () => null }>, 'A').A)
  expect(await screen.findByRole('button', { name: 'Reload' })).toBeInTheDocument()
  expect(browser.reload).not.toHaveBeenCalled()
})
