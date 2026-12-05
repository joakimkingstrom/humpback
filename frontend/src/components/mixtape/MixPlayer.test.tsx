import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { DEFAULT_LOOK } from '../../player/mixtape'
import { MixPlayer } from './MixPlayer'

const look = { ...DEFAULT_LOOK, title: 'For Ana', note: 'winter 2026', message: 'Side B is for when it rains.\n\nx Sam' }
const songs = [
  { title: 'Glory Box', artist: 'Portishead' },
  { title: 'Teardrop', artist: 'Massive Attack' },
  { title: 'Unfinished Sympathy', artist: 'Massive Attack' },
]
// Side A: the first two (40 minutes); side B: the third.
const seconds = [1200, 1200, 600]

let played: HTMLMediaElement[] = []
beforeEach(() => {
  vi.useFakeTimers()
  played = []
  vi.spyOn(HTMLMediaElement.prototype, 'play').mockImplementation(function (this: HTMLMediaElement) {
    played.push(this)
    return Promise.resolve()
  })
  vi.spyOn(HTMLMediaElement.prototype, 'pause').mockImplementation(() => undefined)
})
afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.restoreAllMocks()
})

/** What the deck says: the side, the counter, what's playing. */
const line = () => document.querySelector('[aria-live="polite"]')?.textContent ?? ''

const show = (kind: 'tape' | 'cd') =>
  render(
    <MixPlayer
      kind={kind}
      look={look}
      songs={songs}
      seconds={seconds}
      picture={null}
      by="Sam"
      lasts="until Dec 24"
      stream={(n) => `/s/tok/tracks/${n}/stream`}
    />,
  )

it('a CD: shut until it’s opened, then it plays; a song on the card plays it', () => {
  show('cd')
  expect(screen.getByText('Sam burned you a CD')).toBeTruthy()
  expect(screen.getByText(/Side B is for when it rains/)).toBeTruthy() // (the note beside it)
  expect(screen.getByText('Open the case ↑')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'The CD: open it' }))
  act(() => vi.advanceTimersByTime(1000))
  expect(played.at(-1)?.getAttribute('src')).toBe('/s/tok/tracks/0/stream')
  fireEvent.click(screen.getByRole('button', { name: 'Play Teardrop by Massive Attack' }))
  expect(played.at(-1)?.getAttribute('src')).toBe('/s/tok/tracks/1/stream')
  fireEvent.click(screen.getByRole('button', { name: 'Next' }))
  expect(played.at(-1)?.getAttribute('src')).toBe('/s/tok/tracks/2/stream')
})

it('a tape: it slides out and plays; no skipping, but winding, and turning it over', () => {
  show('tape')
  expect(screen.getByText('Sam made you a mix tape')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'The mix tape: open it' }))
  act(() => vi.advanceTimersByTime(2300))
  expect(played.at(-1)?.getAttribute('src')).toBe('/s/tok/tracks/0/stream')
  expect(screen.getByRole('button', { name: 'Play' }).getAttribute('aria-pressed')).toBe('true')
  expect(screen.queryByRole('button', { name: 'Next' })).toBeNull()
  expect(line()).toContain('Glory Box')

  // Fast forward: twenty times as fast; a minute on, 20 minutes of tape (into the second song).
  fireEvent.click(screen.getByRole('button', { name: 'Fast forward' }))
  act(() => vi.advanceTimersByTime(61_000))
  expect(line()).toContain('20:2')
  fireEvent.click(screen.getByRole('button', { name: 'Play' }))
  expect(played.at(-1)?.getAttribute('src')).toBe('/s/tok/tracks/1/stream')
  expect(line()).toContain('Teardrop')

  // Turned over: side B, where side A stopped (45 minutes less that far in).
  fireEvent.click(screen.getByRole('button', { name: 'Turn the tape over: side B' }))
  expect(line()).toContain('24:')
  // (Past side B's one song: blank tape.)
  expect(line()).toContain('blank tape')
})

it('a tape: the deck stops itself at the end of a side, and won’t play on until it’s turned', () => {
  show('tape')
  fireEvent.click(screen.getByRole('button', { name: 'The mix tape: open it' }))
  act(() => vi.advanceTimersByTime(2300))
  fireEvent.click(screen.getByRole('button', { name: 'Fast forward' }))
  act(() => vi.advanceTimersByTime(140_000 + 2500)) // (a side in two and a quarter minutes, then the strain)
  expect(line()).toContain('45:00')
  expect(screen.getByRole('button', { name: 'Stop' }).getAttribute('aria-pressed')).toBe('true')
  fireEvent.click(screen.getByRole('button', { name: 'Play' }))
  expect(screen.getByRole('status').textContent).toBe('The end of side A: turn the tape over')
})
