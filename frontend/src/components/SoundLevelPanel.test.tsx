import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import type { DeckLevel, OutputLevel } from '../player/engine'
import { log } from '../player/devLog'
import { wholeLevel } from '../player/soundLevel'
import { SoundLevelPanel } from './SoundLevelPanel'

let on: boolean
let dev: boolean
let outlook: unknown
let djLines: { at: number; text: string }[]
let decks: DeckLevel[]
let outs: OutputLevel[] | null
const mutate = vi.fn()

vi.mock('../player/engine', () => ({
  usePlayer: () => ({ libraryId: 1 }),
  setMetering: vi.fn(),
  deckLevels: () => decks,
  fadeOutlook: () => outlook,
  outputLevels: () => outs,
}))
vi.mock('../api/hooks', () => ({
  useDevMode: () => dev,
  usePlayerSettings: () => ({ sound_level_panel: on, fade_end_db: -20, fade_start_db: -15 }),
  useSetPreferences: () => ({ mutate }),
}))

const item = (item_key: number, title: string) =>
  ({ item_id: item_key, item_key, title, artist: 'Crippled Black Phoenix' }) as DeckLevel['item']

beforeEach(() => {
  on = true
  dev = true
  outlook = null
  djLines = []
  decks = []
  outs = null
  localStorage.clear()
  mutate.mockReset()
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: Request) => {
      const json = (d: unknown) => new Response(JSON.stringify(d), { headers: { 'content-type': 'application/json' } })
      if (new URL(input.url).pathname === '/api/dev/dj-log') return json(djLines)
      return json({ levels: [-10, -10, -10, -10], start_ramp: [], end_ramp: [] })
    }),
  )
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

function show() {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <SoundLevelPanel />
    </QueryClientProvider>,
  )
}

it('takes a track’s whole loudness from its levels, by their power', () => {
  expect(wholeLevel([-10, -10])).toBeCloseTo(-10)
  expect(wholeLevel([0, -90])).toBeCloseTo(-3.01, 1) // (half the power)
  expect(wholeLevel([])).toBeNull()
})

it('isn’t there unless it’s switched on, in dev mode', () => {
  on = false
  show()
  expect(screen.queryByRole('region', { name: 'Sound level' })).toBeNull()
  cleanup()
  on = true
  dev = false
  show()
  expect(screen.queryByRole('region', { name: 'Sound level' })).toBeNull()
})

it('shows each track playing against its own loudness, with the limit that counts there', async () => {
  decks = [
    { item: item(1, 'Faced With Complete Failure'), role: 'outgoing', db: -45, at: 790, length: 800 },
    { item: item(2, 'Burnt Reynolds'), role: 'incoming', db: -12, at: 3, length: 400 },
  ]
  show()
  const ending = await screen.findByRole('meter', { name: 'Crippled Black Phoenix · Faced With Complete Failure: against the track' })
  await waitFor(() => expect(ending).toHaveAttribute('aria-valuetext', '−35.0 dB')) // (−45 against a track at −10)
  expect(screen.getByText('Ending')).toBeInTheDocument()
  expect(screen.getByText('Quiet ending below −20 dB: quiet now')).toBeInTheDocument()
  expect(await screen.findByRole('meter', { name: 'Crippled Black Phoenix · Burnt Reynolds: against the track' })).toHaveAttribute(
    'aria-valuetext',
    '−2.0 dB',
  )
  expect(screen.getByText('Quiet intro below −15 dB')).toBeInTheDocument()
  expect(screen.getByText('−45.0 dB full scale')).toBeInTheDocument()
})

it('goes by the loudness analysis where the sound can’t be heard', async () => {
  decks = [{ item: item(1, 'Faced With Complete Failure'), role: 'playing', db: null, at: 100, length: 400 }]
  show()
  const meter = await screen.findByRole('meter')
  await waitFor(() => expect(meter).toHaveAttribute('aria-valuetext', '0.0 dB'))
  expect(screen.getByText(/From the loudness analysis/)).toBeInTheDocument()
})

it('sits above now playing’s screen, under dialogs', () => {
  show()
  expect(screen.getByRole('region', { name: 'Sound level' })).toHaveClass('z-[45]')
})

it('is switched off by its close button', () => {
  show()
  expect(screen.getByText('Nothing’s playing here.')).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Hide the sound level' }))
  expect(mutate).toHaveBeenCalledWith({ player: expect.objectContaining({ sound_level_panel: false }) })
})

it('says when the next track starts, and what it’s timed by', async () => {
  decks = [{ item: item(1, 'Faced With Complete Failure'), role: 'playing', db: -20, at: 600, length: 800 }]
  outlook = {
    next: item(2, 'Burnt Reynolds'),
    tail: 120,
    intro: 3,
    plan: { start: 123, cut: { after: 3, seconds: 15 } },
    startsIn: 77,
    why: null,
  }
  show()
  const next = await screen.findByRole('region', { name: 'Next track' })
  expect(next).toHaveTextContent('Crippled Black Phoenix · Burnt Reynolds')
  expect(next).toHaveTextContent('in 1:17, 123.0 s before the end')
  expect(next).toHaveTextContent('Quiet ending120.0 s')
  expect(next).toHaveTextContent('fades out over 15.0 s, 3.0 s after the next starts')
})

it('says why there’s no fade', async () => {
  decks = [{ item: item(1, 'Faced With Complete Failure'), role: 'playing', db: -20, at: 600, length: 800 }]
  outlook = {
    next: item(2, 'Burnt Reynolds'),
    tail: null,
    intro: null,
    plan: null,
    startsIn: null,
    why: 'From the same album: gapless, no fade.',
  }
  show()
  expect(await screen.findByRole('region', { name: 'Next track' })).toHaveTextContent('From the same album: gapless, no fade.')
})

it('shows the player’s log, newest first, folded until it’s opened', async () => {
  log('Paused')
  log('Resumed')
  show()
  const section = screen.getByRole('region', { name: 'Player log' })
  expect(section).not.toHaveTextContent('Resumed')
  fireEvent.click(screen.getByRole('button', { name: 'Log' }))
  const lines = section.querySelectorAll('li')
  expect(lines[0]).toHaveTextContent('Resumed')
  expect(lines[1]).toHaveTextContent('Paused')
  log('Next clicked: skips at once')
  await waitFor(() => expect(section.querySelectorAll('li')[0]).toHaveTextContent('Next clicked'))
})

it('puts the DJs’ picks, and why, in the log beside the player’s', async () => {
  log('Paused')
  djLines = [{ at: Date.now() + 1000, text: 'The Roadie, after Radiohead · Airbag: Portishead · Glory Box (a sonic path of 6)' }]
  show()
  fireEvent.click(screen.getByRole('button', { name: 'Log' }))
  const section = screen.getByRole('region', { name: 'Player log' })
  await waitFor(() => expect(section.querySelectorAll('li')[0]).toHaveTextContent('The Roadie, after Radiohead · Airbag'))
})

it('shows what goes out, live, each channel with its peak', async () => {
  outs = [
    { peak: -3, rms: -14 },
    { peak: -0.5, rms: -12 },
  ]
  show()
  const left = await screen.findByRole('meter', { name: 'Output, left' })
  expect(left).toHaveAttribute('aria-valuetext', '−14.0 dB, peak −3.0 dB')
  expect(screen.getByRole('meter', { name: 'Output, right' })).toHaveAttribute('aria-valuenow', '-12')
  const output = screen.getByRole('region', { name: 'Output' })
  expect(output).toHaveTextContent('Peak −0.5 dB · RMS −12.0 dB')
})

it('has no live meter where what goes out can’t be heard', () => {
  show()
  expect(screen.queryByRole('region', { name: 'Output' })).toBeNull()
})

it('is dragged anywhere, and remembers where', () => {
  show()
  const panel = screen.getByRole('region', { name: 'Sound level' })
  // (Where it's drawn: in the corner until it's moved.)
  panel.getBoundingClientRect = () =>
    ({ left: parseFloat(panel.style.left) || 900, top: parseFloat(panel.style.top) || 500, width: 320, height: 240 }) as DOMRect
  const header = panel.querySelector('header')!
  fireEvent.pointerDown(header, { button: 0, clientX: 920, clientY: 510, pointerId: 1 })
  fireEvent.pointerMove(header, { clientX: 220, clientY: 110, pointerId: 1 })
  fireEvent.pointerUp(header, { pointerId: 1 })
  expect(panel.style.left).toBe('200px')
  expect(panel.style.top).toBe('100px')
  expect(JSON.parse(localStorage.getItem('sound-level-panel:spot')!)).toEqual({ x: 200, y: 100 })
  // Not off the window's edge.
  fireEvent.pointerDown(header, { button: 0, clientX: 210, clientY: 110, pointerId: 1 })
  fireEvent.pointerMove(header, { clientX: -500, clientY: -500, pointerId: 1 })
  fireEvent.pointerUp(header, { pointerId: 1 })
  expect(panel.style.left).toBe('8px')
  expect(panel.style.top).toBe('8px')
  // Double-click: back in the corner.
  fireEvent.doubleClick(header)
  expect(panel.style.left).toBe('')
  expect(localStorage.getItem('sound-level-panel:spot')).toBeNull()
})

it('is moved with the arrow keys too', () => {
  show()
  const panel = screen.getByRole('region', { name: 'Sound level' })
  panel.getBoundingClientRect = () => ({ left: 300, top: 200, width: 320, height: 240 }) as DOMRect
  const grip = screen.getByRole('button', { name: 'Move the sound level panel' })
  fireEvent.keyDown(grip, { key: 'ArrowLeft' })
  expect(panel.style.left).toBe('284px')
  fireEvent.keyDown(grip, { key: 'ArrowDown', shiftKey: true })
  expect(panel.style.top).toBe('264px')
  fireEvent.keyDown(grip, { key: 'Home' })
  expect(panel.style.left).toBe('')
})

it('starts where it was left', () => {
  localStorage.setItem('sound-level-panel:spot', JSON.stringify({ x: 40, y: 60 }))
  show()
  const panel = screen.getByRole('region', { name: 'Sound level' })
  expect(panel.style.left).toBe('40px')
})
