import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

let cast = { available: false, connected: false, device: null as string | null, own: false, lists: false }
let air = { supported: false, available: false, connected: false }
const startCasting = vi.fn(async () => undefined)
const pickAirPlay = vi.fn()
const stopCasting = vi.fn()
const castTo = vi.fn<(id: string) => Promise<boolean | 'unproven'>>()
let find: (devices: object[]) => void = () => undefined
const stopLooking = vi.fn()
let using: string | null = null
let mac = false
const pickAppAirPlay = vi.fn(async () => true)
vi.mock('../player/cast', () => ({
  useCast: () => cast,
  startCasting: () => startCasting(),
  stopCasting: () => stopCasting(),
  castTo: (id: string) => castTo(id),
  AIRPLAY: 'airplay',
  hasAirPlay: () => mac,
  pickAppAirPlay: () => pickAppAirPlay(),
  castTarget: () => using,
  lookForDevices: (f: typeof find) => {
    find = f
    return stopLooking
  },
}))
vi.mock('../player/airplay', () => ({ useAirPlay: () => air, pickAirPlay: () => pickAirPlay() }))
const { CastButton } = await import('./CastButton')

beforeEach(() => {
  cast = { available: false, connected: false, device: null, own: false, lists: false }
  castTo.mockReset()
  stopCasting.mockClear()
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

const TV = { id: 'tv', name: 'Living room', model: 'Chromecast', screen: true }

it('lists the Chromecasts in the desktop app, and casts to the one chosen', async () => {
  cast = { ...cast, available: true, lists: true }
  castTo.mockResolvedValueOnce(false).mockResolvedValueOnce(true)
  render(<CastButton />)
  fireEvent.click(screen.getByRole('button', { name: 'Cast' }))
  expect(screen.getByText('Looking for Chromecasts…')).toBeInTheDocument()
  act(() => find([TV]))
  const row = screen.getByRole('menuitemradio', { name: /Living room/ })
  fireEvent.click(row)
  expect(row).toHaveTextContent('Connecting…')
  expect(await screen.findByText('It didn’t answer. Try again.')).toBeInTheDocument()
  fireEvent.click(row)
  await vi.waitFor(() => expect(screen.queryByRole('menu')).toBeNull())
  expect(castTo).toHaveBeenCalledWith('tv')
  expect(stopLooking).toHaveBeenCalled()
  expect(startCasting).not.toHaveBeenCalled()
})

it('says so when one can’t prove it’s a Chromecast', async () => {
  cast = { ...cast, available: true, lists: true }
  castTo.mockResolvedValueOnce('unproven')
  render(<CastButton />)
  fireEvent.click(screen.getByRole('button', { name: 'Cast' }))
  act(() => find([TV]))
  fireEvent.click(screen.getByRole('menuitemradio', { name: /Living room/ }))
  expect(await screen.findByText('It couldn’t prove it’s a Chromecast.')).toBeInTheDocument()
})

it('ticks the one in use there, found again or not, and stops', () => {
  cast = { ...cast, available: true, lists: true, connected: true, device: 'Living room' }
  using = 'tv'
  render(<CastButton />)
  fireEvent.click(screen.getByRole('button', { name: 'Playing on Living room' }))
  expect(screen.getByRole('menuitemradio', { name: /Living room/ })).toHaveAttribute('aria-checked', 'true')
  act(() => find([TV]))
  expect(screen.getAllByRole('menuitemradio')).toHaveLength(1)
  fireEvent.click(screen.getByRole('menuitem', { name: 'Stop casting' }))
  expect(stopCasting).toHaveBeenCalled()
  using = null
})

it('opens Apple’s AirPlay picker from the list on a Mac, and names the speaker', async () => {
  mac = true
  cast = { ...cast, available: true, lists: true }
  const { rerender } = render(<CastButton />)
  fireEvent.click(screen.getByRole('button', { name: 'Cast or AirPlay' }))
  fireEvent.click(screen.getByRole('menuitemradio', { name: /AirPlay/ }))
  await vi.waitFor(() => expect(screen.queryByRole('menu')).toBeNull())
  expect(pickAppAirPlay).toHaveBeenCalled()
  cast = { ...cast, connected: true, device: 'Kitchen' }
  using = 'airplay'
  rerender(<CastButton />)
  fireEvent.click(screen.getByRole('button', { name: 'Playing on Kitchen' }))
  expect(screen.getAllByRole('menuitemradio')).toHaveLength(1)
  expect(screen.getByRole('menuitemradio', { name: /Kitchen/ })).toHaveAttribute('aria-checked', 'true')
  expect(screen.getByRole('menuitem', { name: 'Stop AirPlay' })).toBeInTheDocument()
  using = null
  mac = false
})
