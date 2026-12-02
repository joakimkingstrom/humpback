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
