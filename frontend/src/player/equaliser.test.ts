import { beforeEach, expect, it, vi } from 'vitest'

beforeEach(() => {
  vi.resetModules()
  localStorage.clear()
})

const load = () => import('./equaliser')

it('starts flat and off', async () => {
  const eq = await load()
  expect(eq.currentEqualiser()).toEqual({ on: false, preamp: 0, gains: [0, 0, 0, 0, 0, 0, 0, 0, 0, 0] })
  expect(eq.BANDS).toHaveLength(10)
  expect(eq.PRESETS.every((p) => p.gains.length === eq.BANDS.length)).toBe(true)
})

it('is kept in this browser, and tells whoever watches of a change', async () => {
  const eq = await load()
  const heard = vi.fn()
  const stop = eq.watchEqualiser(heard)
  const set = { on: true, preamp: -3, gains: [6, 4.5, 2, 0, -1, -1, 0, 2, 4, 5] }
  eq.setEqualiser(set)
  expect(heard).toHaveBeenLastCalledWith(set)
  expect(eq.currentEqualiser()).toEqual(set)
  stop()
  eq.setEqualiser({ ...set, on: false })
  expect(heard).toHaveBeenCalledTimes(1)
  // The page loaded again: as it was left.
  vi.resetModules()
  expect((await load()).currentEqualiser()).toEqual({ ...set, on: false })
})

it('keeps to its range, in half decibels, whatever it is handed', async () => {
  const eq = await load()
  expect(eq.cleaned({ on: 'yes', preamp: 40, gains: [-99, 1.26, 'loud', null] })).toEqual({
    on: false,
    preamp: 12,
    gains: [-12, 1.5, 0, 0, 0, 0, 0, 0, 0, 0],
  })
  expect(eq.cleaned(null)).toEqual(eq.FLAT)
  localStorage.setItem('plekstender-equaliser', '{not json')
  vi.resetModules()
  expect((await load()).currentEqualiser()).toEqual(eq.FLAT)
})

it('knows a preset when it sees one, and how much is turned up', async () => {
  const eq = await load()
  expect(eq.presetOf(eq.FLAT.gains)).toBe('flat')
  expect(eq.presetOf(eq.PRESETS[1].gains)).toBe(eq.PRESETS[1].id)
  expect(eq.presetOf([1, 0, 0, 0, 0, 0, 0, 0, 0, 0])).toBeNull()
  expect(eq.boost({ on: true, preamp: -3, gains: [6, 0, 0, 0, 0, 0, 0, 0, 0, 0] })).toBe(3)
  expect(eq.boost({ on: true, preamp: -6, gains: [6, 0, 0, 0, 0, 0, 0, 0, 0, 0] })).toBe(0)
})
