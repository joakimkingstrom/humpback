import { helpOf } from '../test/help'
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { FLAT, PRESETS, currentEqualiser, setEqualiser, setOutput } from '../player/equaliser'
import { EqualiserCard } from './EqualiserCard'

beforeEach(() => {
  vi.stubGlobal('AudioContext', class {})
  setEqualiser(FLAT)
})
afterEach(() => {
  cleanup()
  setOutput(null)
  vi.unstubAllGlobals()
})

it('is off until it is switched on, with its bands dimmed', () => {
  render(<EqualiserCard />)
  const on = screen.getByRole('switch', { name: 'Equaliser' })
  expect(on).toHaveAttribute('aria-checked', 'false')
  expect(screen.getAllByRole('slider')).toHaveLength(11) // (the preamp and ten bands)
  expect(screen.getByRole('slider', { name: '1 kilohertz' })).toBeDisabled()
  fireEvent.click(on)
  expect(currentEqualiser().on).toBe(true)
  expect(screen.getByRole('slider', { name: '1 kilohertz' })).toBeEnabled()
})

it('moves a band, names what is set, and goes back to flat', () => {
  setEqualiser({ ...FLAT, on: true })
  render(<EqualiserCard />)
  expect(screen.getByRole('button', { name: 'Back to flat' })).toBeDisabled()
  fireEvent.change(screen.getByRole('slider', { name: '62 hertz' }), { target: { value: '4.5' } })
  fireEvent.change(screen.getByRole('slider', { name: 'Preamp' }), { target: { value: '-3' } })
  expect(currentEqualiser()).toEqual({ on: true, preamp: -3, gains: [0, 4.5, 0, 0, 0, 0, 0, 0, 0, 0] })
  expect(screen.getByRole('slider', { name: '62 hertz' })).toHaveAttribute('aria-valuetext', '+4.5 dB')
  expect(screen.getByText('Your own')).toBeInTheDocument() // (no preset's curve)
  expect(screen.getByText(/a limiter catches the peaks/)).toBeInTheDocument()
  // A double click puts one band back; the button, all of it.
  fireEvent.doubleClick(screen.getByRole('slider', { name: '62 hertz' }))
  expect(currentEqualiser().gains[1]).toBe(0)
  fireEvent.click(screen.getByRole('button', { name: 'Back to flat' }))
  expect(currentEqualiser()).toEqual({ ...FLAT, on: true })
})

it('starts from a preset', () => {
  setEqualiser({ ...FLAT, on: true })
  render(<EqualiserCard />)
  fireEvent.click(screen.getByRole('button', { name: /Start from/ }))
  // By the music, and by what it plays through, each under its heading.
  expect(screen.getByText('Music')).toBeInTheDocument()
  expect(screen.getByText('Speakers and headphones')).toBeInTheDocument()
  fireEvent.click(screen.getByRole('option', { name: 'Rock' }))
  expect(currentEqualiser().gains).toEqual(PRESETS.find((p) => p.id === 'rock')!.gains)
  fireEvent.click(screen.getByRole('button', { name: /Start from/ }))
  fireEvent.click(screen.getByRole('option', { name: 'Laptop speakers' }))
  expect(currentEqualiser().gains).toEqual(PRESETS.find((p) => p.id === 'laptop')!.gains)
})

it('keeps its presets apart and within reach of the bands', () => {
  expect(new Set(PRESETS.map((p) => p.id)).size).toBe(PRESETS.length)
  expect(new Set(PRESETS.map((p) => p.gains.join())).size).toBe(PRESETS.length) // (else two read as one)
  for (const p of PRESETS) {
    expect(p.gains).toHaveLength(10)
    for (const g of p.gains) expect(Math.abs(g)).toBeLessThanOrEqual(7)
  }
})

it("says so where the browser can't (Safari)", () => {
  vi.stubGlobal('WebKitPlaybackTargetAvailabilityEvent', class {})
  setEqualiser({ ...FLAT, on: true })
  render(<EqualiserCard />)
  expect(screen.getByRole('switch', { name: 'Equaliser' })).toBeDisabled()
  expect(screen.getByRole('switch', { name: 'Equaliser' })).toHaveAttribute('aria-checked', 'false')
  expect(screen.getByText(/Safari plays without the equaliser/)).toBeInTheDocument()
})

it('says whose it is where the output is known', async () => {
  render(<EqualiserCard />)
  expect(await helpOf('Equaliser', 1)).toMatch(/saved in this browser/)
  act(() => setOutput('AirPods Pro'))
  expect(screen.getByText('AirPods Pro')).toBeInTheDocument()
  expect(await helpOf('Equaliser', 1)).toMatch(/Each output has its own settings/)
})
