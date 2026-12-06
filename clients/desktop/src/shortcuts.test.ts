import { describe, expect, it } from 'vitest'
import { assign, commandFor, DEFAULT_SHORTCUTS, toRegister } from './shortcuts'

describe('shortcuts', () => {
  it('ask Play for a command each', () => {
    expect(commandFor('play-pause')).toEqual({ kind: 'play-pause' })
    expect(commandFor('moar')).toEqual({ kind: 'moar' })
    expect(commandFor('rate-4')).toEqual({ kind: 'rate', stars: 4 })
  })
  it('register the ones set, a key once', () => {
    expect(toRegister(DEFAULT_SHORTCUTS)).toHaveLength(9)
    const some = { ...DEFAULT_SHORTCUTS, moar: null, next: 'CommandOrControl+Alt+P', previous: '  ' }
    const keys = toRegister(some)
    expect(keys.find(([, a]) => a === 'moar')).toBeUndefined()
    expect(keys.find(([, a]) => a === 'previous')).toBeUndefined()
    // (play-pause came first with that key: it keeps it.)
    expect(keys.filter(([k]) => k === 'CommandOrControl+Alt+P')).toEqual([['CommandOrControl+Alt+P', 'play-pause']])
  })

  it('know the same keys written two ways', () => {
    const twice = { ...DEFAULT_SHORTCUTS, moar: 'Alt+Command+P' }
    expect(toRegister(twice, true).find(([, a]) => a === 'moar')).toBeUndefined()
    expect(toRegister(twice, false).find(([, a]) => a === 'moar')).toBeDefined()
  })

  it('move keys from the action that had them', () => {
    const { shortcuts, moved } = assign(DEFAULT_SHORTCUTS, 'moar', 'Command+Alt+P', true)
    expect(shortcuts.moar).toBe('Command+Alt+P')
    expect(shortcuts['play-pause']).toBeNull()
    expect(moved).toBe('play-pause')
    expect(assign(DEFAULT_SHORTCUTS, 'next', null, true)).toEqual({ shortcuts: { ...DEFAULT_SHORTCUTS, next: null }, moved: null })
  })
})
