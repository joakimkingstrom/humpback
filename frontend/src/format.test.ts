import { describe, expect, it } from 'vitest'
import { describeCover, formatDuration, formatList, formatRelative, formatShare, formatYearsActive } from './format'

describe('format', () => {
  it('formats track durations', () => {
    expect(formatDuration(383_000)).toBe('6:23')
    expect(formatDuration(61_000)).toBe('1:01')
    expect(formatDuration(null)).toBe('')
  })

  it('formats the years an artist has been active', () => {
    expect(formatYearsActive([{ start: 1968, end: 1975 }])).toBe('1968–75')
    expect(formatYearsActive([{ start: 1981, end: null }])).toBe('1981–')
    expect(
      formatYearsActive([
        { start: 1970, end: 1980 },
        { start: 1990, end: null },
      ]),
    ).toBe('1970–80, 1990–')
    expect(formatYearsActive([{ start: 1999, end: 2003 }])).toBe('1999–2003')
    expect(formatYearsActive([{ start: 2000, end: 2005 }])).toBe('2000–05')
    expect(formatYearsActive([{ start: 2007, end: 2007 }])).toBe('2007')
    expect(formatYearsActive([])).toBe('')
  })

  it('formats relative times', () => {
    const now = Date.parse('2026-11-18T12:00:00Z')
    expect(formatRelative('2026-11-18T11:58:00Z', now)).toMatch(/2 minutes ago/)
    expect(formatRelative('2026-11-18T11:59:59Z', now)).toBe('just now')
    expect(formatRelative('2026-11-17T12:00:00Z', now)).toMatch(/yesterday|1 day ago/)
  })

  it('formats shares without rounding to 0% or 100%', () => {
    expect([formatShare(0, 10), formatShare(1, 5000), formatShare(9, 1234), formatShare(1, 3), formatShare(999, 1000), formatShare(5, 5)]).toEqual([
      '0%', '<0.1%', '0.7%', '33%', '99%', '100%',
    ]) // prettier-ignore
  })
})

describe('formatList', () => {
  it('joins with "and", and an Oxford comma for three or more', () => {
    expect(formatList(['Roads'])).toBe('Roads')
    expect(formatList(['Roads', 'Glory Box'])).toBe('Roads and Glory Box')
    expect(formatList(['Roads', 'Glory Box', 'Sour Times'])).toBe('Roads, Glory Box, and Sour Times')
  })
})

describe('describeCover', () => {
  it('names the original artist, else the song it covers', () => {
    expect(describeCover({ artist: 'Radiohead', title: 'Creep' })).toBe('A cover: the original by Radiohead · Creep')
    expect(describeCover({ artist: 'Radiohead', title: null })).toBe('A cover: the original by Radiohead')
    expect(describeCover({ artist: null, title: 'Creep' })).toBe('A cover of ‘Creep’')
    expect(describeCover({ artist: null, title: null })).toBe('A cover')
  })
})
