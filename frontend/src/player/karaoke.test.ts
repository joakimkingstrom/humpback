import { describe, expect, it } from 'vitest'
import { filled, karaokeAt, lineAt, singRowAt, singRows, timeline } from './karaoke'

const byLine = {
  kind: 'synced' as const,
  lines: [
    { time_ms: 11_000, text: 'The ferry leaves at seven', words: [] },
    { time_ms: 14_000, text: 'and the harbour holds its breath', words: [] },
    { time_ms: 18_000, text: '', words: [] }, // (the singing stops)
    { time_ms: 40_000, text: 'The gulls have learned your whistle', words: [] },
  ],
}
const byWord = {
  kind: 'word' as const,
  lines: [{ time_ms: 5000, text: 'Rain down on me', words: [{ time_ms: 5000, text: 'Rain ' }, { time_ms: 5500, text: 'down ' }, { time_ms: 6000, text: 'on ' }, { time_ms: 6400, text: 'me' }] }],
}

describe('karaoke', () => {
  it('times the lines, an empty one ending the singing', () => {
    const lines = timeline(byLine, 200)
    expect(lines.map((l) => l.text)).toEqual(['The ferry leaves at seven', 'and the harbour holds its breath', 'The gulls have learned your whistle'])
    expect(lines[0]).toMatchObject({ t: 11, e: 14 })
    expect(lines[1].e).toBeLessThanOrEqual(18)
    expect(timeline({ kind: 'plain', lines: [{ time_ms: null, text: 'x', words: [] }] })).toEqual([])
    expect(timeline(undefined)).toEqual([])
  })

  it('times the words, the last as long as the others', () => {
    const [line] = timeline(byWord, 200)
    expect(line.words.map((w) => [w.t, w.e, w.text])).toEqual([
      [5, 5.5, 'Rain'],
      [5.5, 6, 'down'],
      [6, 6.4, 'on'],
      [6.4, line.e, 'me'],
    ])
    expect(line.e).toBeCloseTo(6.4 + 1.4 / 3)
    expect(filled(5.25, 5, 5.5)).toBeCloseTo(0.5)
    expect(filled(4, 5, 5.5)).toBe(0)
  })

  it('shows two lines taking turns, counts in after a long gap, and calls the gap instrumental', () => {
    const lines = timeline(byLine, 200)
    expect(karaokeAt(lines, 2)).toMatchObject({ title: true, slots: [-1, -1] })
    expect(karaokeAt(lines, 9)).toMatchObject({ title: false, slots: [0, 1], dots: 2 })
    expect(karaokeAt(lines, 12)).toMatchObject({ slots: [0, 1], sung: 0 })
    expect(karaokeAt(lines, 15)).toMatchObject({ slots: [2, 1], sung: 1 }) // (the third waits on top)
    expect(karaokeAt(lines, 25)).toMatchObject({ slots: [-1, -1], instrumental: 15 })
    expect(karaokeAt(lines, 38.5)).toMatchObject({ slots: [2, -1], dots: 2, instrumental: null })
    expect(karaokeAt(lines, 199)).toMatchObject({ done: true })
    expect(lineAt(lines, 199)).toBe(-1)
  })

  it('sings along row by row, the dots standing in for a long gap', () => {
    const lines = timeline(byLine, 200)
    const rows = singRows(lines)
    expect(rows.map((r) => (r.gap ? '…' : r.line))).toEqual(['…', 0, 1, '…', 2])
    expect(singRowAt(rows, lines, 5)).toBe(0)
    expect(singRowAt(rows, lines, 12)).toBe(1)
    expect(singRowAt(rows, lines, 30)).toBe(3)
    expect(singRowAt(rows, lines, 41)).toBe(4)
  })
})
