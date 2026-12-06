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

it('keeps one per output where the output’s name is known, starting from the browser’s', async () => {
  const eq = await load()
  const browsers = { on: true, preamp: 0, gains: [3, 0, 0, 0, 0, 0, 0, 0, 0, 0] }
  eq.setEqualiser(browsers)
  const heard = vi.fn()
  eq.watchEqualiser(heard)

  // Headphones, new: the browser's to start from, and their own once set.
  eq.setOutput('AirPods Pro')
  expect(eq.currentOutput()).toBe('AirPods Pro')
  expect(eq.currentEqualiser()).toEqual(browsers)
  const theirs = { on: true, preamp: -2, gains: [0, 0, 0, 0, 0, 2, 4, 0, 0, 0] }
  eq.setEqualiser(theirs)

  // The speakers again: the browser's, untouched.
  eq.setOutput('MacBook Air Speakers (Built-in)')
  expect(eq.currentEqualiser()).toEqual(browsers)
  expect(heard).toHaveBeenLastCalledWith(browsers)

  // Back to the headphones, after a reload too.
  eq.setOutput('AirPods Pro')
  expect(eq.currentEqualiser()).toEqual(theirs)
  vi.resetModules()
  const again = await load()
  expect(again.currentEqualiser()).toEqual(browsers)
  again.setOutput('AirPods Pro')
  expect(again.currentEqualiser()).toEqual(theirs)

  // Not known any more: the browser's.
  again.setOutput(null)
  expect(again.currentOutput()).toBeNull()
  expect(again.currentEqualiser()).toEqual(browsers)
})

it('forgets the output set longest ago, past twenty', async () => {
  const eq = await load()
  for (let i = 0; i < 21; i++) {
    eq.setOutput(`Output ${i}`)
    eq.setEqualiser({ on: true, preamp: i % 12, gains: [] })
  }
  const kept = JSON.parse(localStorage.getItem('plekstender-equaliser-outputs')!)
  expect(Object.keys(kept)).toHaveLength(20)
  expect(kept['Output 0']).toBeUndefined()
  expect(kept['Output 20'].preamp).toBe(8)
})

it('takes no harm from odd outputs kept', async () => {
  localStorage.setItem('plekstender-equaliser-outputs', '["x"]')
  const eq = await load()
  eq.setOutput('Speakers')
  expect(eq.currentEqualiser()).toEqual(eq.FLAT)
})
