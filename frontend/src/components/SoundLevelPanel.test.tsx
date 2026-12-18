import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import type { DeckLevel } from '../player/engine'
import { wholeLevel } from '../player/soundLevel'
import { SoundLevelPanel } from './SoundLevelPanel'

let on: boolean
let dev: boolean
let decks: DeckLevel[]
const mutate = vi.fn()

vi.mock('../player/engine', () => ({
  usePlayer: () => ({ libraryId: 1 }),
  setMetering: vi.fn(),
  deckLevels: () => decks,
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
  decks = []
  mutate.mockReset()
  vi.stubGlobal(
    'fetch',
    vi.fn(
      async () =>
        new Response(JSON.stringify({ levels: [-10, -10, -10, -10], start_ramp: [], end_ramp: [] }), {
          headers: { 'content-type': 'application/json' },
        }),
    ),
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

it('is switched off by its close button', () => {
  show()
  expect(screen.getByText('Nothing’s playing here.')).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Hide the sound level' }))
  expect(mutate).toHaveBeenCalledWith({ player: expect.objectContaining({ sound_level_panel: false }) })
})
