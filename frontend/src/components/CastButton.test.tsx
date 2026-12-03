import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

let cast = { available: false, connected: false, device: null as string | null, own: false }
let air = { supported: false, available: false, connected: false }
const startCasting = vi.fn(async () => undefined)
const pickAirPlay = vi.fn()
vi.mock('../player/cast', () => ({ useCast: () => cast, startCasting: () => startCasting(), stopCasting: vi.fn() }))
vi.mock('../player/airplay', () => ({ useAirPlay: () => air, pickAirPlay: () => pickAirPlay() }))
const { CastButton } = await import('./CastButton')

beforeEach(() => {
  cast = { available: false, connected: false, device: null, own: false }
  air = { supported: false, available: false, connected: false }
  startCasting.mockClear()
  pickAirPlay.mockClear()
})
afterEach(cleanup)

it('is there in every browser, unusable where neither works', () => {
  render(<CastButton />)
  const b = screen.getByRole('button', { name: 'Cast or AirPlay' })
  expect(b).toHaveAttribute('aria-disabled', 'true')
  fireEvent.click(b)
  expect(startCasting).not.toHaveBeenCalled()
})

it('casts in Chrome', () => {
  cast = { ...cast, available: true }
  render(<CastButton />)
  fireEvent.click(screen.getByRole('button', { name: 'Cast' }))
  expect(startCasting).toHaveBeenCalled()
})

it("opens Safari's AirPlay picker, once there's somewhere to play", () => {
  air = { supported: true, available: false, connected: false }
  const { rerender } = render(<CastButton round />)
  expect(screen.getByRole('button', { name: 'AirPlay' })).toHaveAttribute('aria-disabled', 'true')
  air = { supported: true, available: true, connected: false }
  rerender(<CastButton round />)
  fireEvent.click(screen.getByRole('button', { name: 'AirPlay' }))
  expect(pickAirPlay).toHaveBeenCalled()
  air = { supported: true, available: true, connected: true }
  rerender(<CastButton round />)
  expect(screen.getByRole('button', { name: 'AirPlay' })).toHaveAttribute('aria-pressed', 'true')
})
