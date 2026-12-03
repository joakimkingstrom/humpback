import { expect, it } from 'vitest'
import { sessionKind, sessionStamp } from './sessions'

it('says what a saved session was', () => {
  expect(sessionKind({ source: { kind: 'station', station: '/library/sections/3/stations/1', shuffle: false } })).toBe('A radio')
  expect(sessionKind({ source: { kind: 'album', key: 200, shuffle: false } })).toBe('An album')
  expect(sessionKind({ source: null })).toBe('Tracks')
})

it('stamps it with the day, then the time', () => {
  const stamp = sessionStamp('2026-12-01T20:17:00')
  expect(stamp).toMatch(/1/)
  expect(stamp).toMatch(/·/)
  expect(stamp.indexOf('·')).toBeLessThan(stamp.search(/\d{1,2}:\d{2}/) + 1)
})
