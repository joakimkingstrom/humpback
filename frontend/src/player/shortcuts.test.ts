import { expect, it } from 'vitest'
import { comboOf, keysOf, shortcutFor, showKeys, startsOne } from './shortcuts'

const press = (key: string, mods: Partial<{ shiftKey: boolean; ctrlKey: boolean; altKey: boolean; metaKey: boolean }> = {}) => ({
  key,
  shiftKey: false,
  ctrlKey: false,
  altKey: false,
  metaKey: false,
  ...mods,
})

it('writes key presses down as they are, and shows them plainly', () => {
  expect(comboOf(press(' '))).toBe('Space')
  expect(comboOf(press('n'))).toBe('N')
  expect(comboOf(press('N', { shiftKey: true }))).toBe('Shift+N')
  expect(comboOf(press('ArrowRight', { shiftKey: true }))).toBe('Shift+ArrowRight')
  expect(comboOf(press('+', { shiftKey: true }))).toBe('+') // (the shift is part of the +)
  expect(comboOf(press('Shift', { shiftKey: true }))).toBeNull()
  expect(showKeys('Shift+ArrowRight')).toBe('Shift + →')
  expect(showKeys('G H')).toBe('G then H')
  expect(showKeys('+')).toBe('+')
  expect(showKeys('Ctrl++')).toBe('Ctrl + +')
})

it("finds a shortcut by its keys, one's own changes first", () => {
  const keys = keysOf({ next: 'Shift+N' })
  expect(shortcutFor(keys, 'Shift+N')).toBe('next')
  expect(shortcutFor(keys, 'N')).toBeNull()
  expect(shortcutFor(keys, 'G A')).toBe('albums')
  expect(startsOne(keys, 'G')).toBe(true)
  expect(startsOne(keys, 'N')).toBe(false)
})
