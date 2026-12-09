import { expect, test } from 'vitest'
import { carryOver } from './renamed'

test('what the browser kept under the old name moves to the new one, once', () => {
  localStorage.clear()
  localStorage.setItem('plekstender-play-mode', 'play')
  localStorage.setItem('plekstender-player-id', 'old')
  localStorage.setItem('humpback-player-id', 'new')
  localStorage.setItem('something-else', '1')
  carryOver(localStorage)
  expect(localStorage.getItem('humpback-play-mode')).toBe('play')
  expect(localStorage.getItem('humpback-player-id')).toBe('new') // what's already there wins
  expect(localStorage.getItem('plekstender-play-mode')).toBeNull()
  expect(localStorage.getItem('plekstender-player-id')).toBeNull()
  expect(localStorage.getItem('something-else')).toBe('1')
})
