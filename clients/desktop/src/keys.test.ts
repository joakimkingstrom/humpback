import { describe, expect, it } from 'vitest'
import { keyLabel, recordKey, sameKeys, type KeyPress } from './keys'

const press = (code: string, mods: Partial<KeyPress> = {}, key = code.replace(/^Key|^Digit/, '')): KeyPress => ({
  code,
  key,
  meta: false,
  control: false,
  alt: false,
  shift: false,
  ...mods,
})

describe('keys', () => {
  it('turn a key press into an accelerator', () => {
    expect(recordKey(press('KeyP', { meta: true, alt: true }), true)).toEqual({ accelerator: 'Alt+Command+P' })
    expect(recordKey(press('ArrowRight', { control: true, shift: true }), false)).toEqual({ accelerator: 'Control+Shift+Right' })
    expect(recordKey(press('Digit3', { meta: true }), false)).toEqual({ accelerator: 'Super+3' })
    expect(recordKey(press('Numpad7', { alt: true }), false)).toEqual({ accelerator: 'Alt+num7' })
    expect(recordKey(press('F13'), true)).toEqual({ accelerator: 'F13' })
  })

  it('by where the key is, whatever the layout puts there', () => {
    // (Option+P on a Mac types π.)
    expect(recordKey(press('KeyP', { alt: true }, 'π'), true)).toEqual({ accelerator: 'Alt+P' })
  })

  it('wait while only modifiers are held, and cancel on Escape', () => {
    expect(recordKey(press('MetaLeft', { meta: true }, 'Meta'), true)).toEqual({ waiting: true })
    expect(recordKey(press('Escape', {}, 'Escape'), true)).toEqual({ cancel: true })
    expect(recordKey(press('Escape', { control: true }, 'Escape'), true)).toEqual({ accelerator: 'Control+Escape' })
  })

  it('won’t take a key on its own from every app', () => {
    expect(recordKey(press('KeyP'), true)).toEqual({ problem: 'Hold ⌘, ⌥ or ⌃ with the key.' })
    expect(recordKey(press('KeyP', { shift: true }), false)).toEqual({ problem: 'Hold Ctrl or Alt with the key.' })
    expect(recordKey(press('IntlRo', { control: true }, 'ろ'), false)).toHaveProperty('problem')
  })

  it('know the same keys however they’re written', () => {
    expect(sameKeys('CommandOrControl+Alt+P', 'Alt+Command+P', true)).toBe(true)
    expect(sameKeys('CommandOrControl+Alt+P', 'Control+Alt+P', false)).toBe(true)
    expect(sameKeys('CommandOrControl+Alt+P', 'Control+Alt+P', true)).toBe(false)
    expect(sameKeys('Cmd+Option+p', 'Command+Alt+P', true)).toBe(true)
    expect(sameKeys('Control++', 'Ctrl+Plus', false)).toBe(true)
  })

  it('show them as the system does', () => {
    expect(keyLabel('CommandOrControl+Alt+Right', true)).toBe('⌥⌘→')
    expect(keyLabel('Shift+Control+Alt+Command+P', true)).toBe('⌃⌥⇧⌘P')
    expect(keyLabel('CommandOrControl+Alt+Right', false)).toBe('Ctrl+Alt+→')
    expect(keyLabel('Super+num5', false)).toBe('Super+Num 5')
    expect(keyLabel('F13', false)).toBe('F13')
  })
})
