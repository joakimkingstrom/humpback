import { expect, it } from 'vitest'
import { log, logText, named, playerLog, secs } from './devLog'

it('keeps the latest 200 lines, and gives them as text with their times', () => {
  for (let k = 0; k < 205; k++) log(`Line ${k}`)
  const lines = playerLog()
  expect(lines).toHaveLength(200)
  expect(lines[0].text).toBe('Line 5')
  expect(logText(lines.slice(-1))).toMatch(/^\d\d:\d\d:\d\d {2}Line 204$/)
})

it('names tracks big to small, and seconds to one decimal', () => {
  expect(named({ artist: 'Paramore', title: 'Pool' })).toBe('Paramore · Pool')
  expect(named(null)).toBe('a track')
  expect(secs(4.25)).toBe('4.3 s')
})
