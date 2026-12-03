import { afterEach, expect, it, vi } from 'vitest'

afterEach(() => vi.unstubAllGlobals())

it('knows when AirPlay is there and on, and plays on one deck while it is', async () => {
  vi.stubGlobal('WebKitPlaybackTargetAvailabilityEvent', class {})
  const engine = await import('./engine')
  const oneDeck = vi.spyOn(engine, 'setOneDeck')
  const airplay = await import('./airplay')
  airplay.watchAirPlay()
  const [a] = engine.deckElements()
  expect(a.getAttribute('x-webkit-airplay')).toBe('allow')
  const seen: boolean[] = []
  const found = Object.assign(new Event('webkitplaybacktargetavailabilitychanged'), { availability: 'available' })
  a.dispatchEvent(found)
  Object.defineProperty(a, 'webkitCurrentPlaybackTargetIsWireless', { value: true, configurable: true })
  a.dispatchEvent(new Event('webkitcurrentplaybacktargetiswirelesschanged'))
  seen.push(oneDeck.mock.calls.at(-1)?.[0] ?? false)
  Object.defineProperty(a, 'webkitCurrentPlaybackTargetIsWireless', { value: false, configurable: true })
  a.dispatchEvent(new Event('webkitcurrentplaybacktargetiswirelesschanged'))
  seen.push(oneDeck.mock.calls.at(-1)?.[0] ?? true)
  expect(seen).toEqual([true, false])
})

it('plays the sound only when asked (now playing), and stops trying the screen once a TV drops it as it starts', async () => {
  vi.resetModules()
  vi.stubGlobal('WebKitPlaybackTargetAvailabilityEvent', class {})
  const engine = await import('./engine')
  const screen = vi.spyOn(engine, 'setAirPlayScreen').mockResolvedValue()
  const airplay = await import('./airplay')
  airplay.watchAirPlay()
  const [a] = engine.deckElements()
  const wireless = (on: boolean) => {
    Object.defineProperty(a, 'webkitCurrentPlaybackTargetIsWireless', { value: on, configurable: true })
    a.dispatchEvent(new Event('webkitcurrentplaybacktargetiswirelesschanged'))
  }
  // Now playing's button: the sound only.
  airplay.pickAirPlay(false)
  wireless(true)
  expect(screen).toHaveBeenLastCalledWith(false)
  wireless(false)
  // The bar's: the screen; dropped as it starts, so the sound only from then on.
  airplay.pickAirPlay(true)
  wireless(true)
  expect(screen).toHaveBeenLastCalledWith(true)
  wireless(false)
  wireless(true)
  expect(screen).toHaveBeenLastCalledWith(false)
})
