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
  lines: [
    {
      time_ms: 5000,
      text: 'Rain down on me',
      words: [
        { time_ms: 5000, text: 'Rain ' },
        { time_ms: 5500, text: 'down ' },
        { time_ms: 6000, text: 'on ' },
        { time_ms: 6400, text: 'me' },
      ],
    },
  ],
}

describe('karaoke', () => {
  it('times the lines, an empty one ending the singing', () => {
    const lines = timeline(byLine, 200)
    expect(lines.map((l) => l.text)).toEqual([
      'The ferry leaves at seven',
      'and the harbour holds its breath',
      'The gulls have learned your whistle',
    ])
    // (A line timed only by its start: about as long as it takes to sing, 0.11 s a letter, not
    // up to the next one.)
    expect(lines[0]).toMatchObject({ t: 11, e: 11 + 25 * 0.11 })
    expect(lines[1].e).toBeLessThanOrEqual(18)
    expect(timeline({ kind: 'plain', lines: [{ time_ms: null, text: 'x', words: [] }] })).toEqual([])
    expect(timeline(undefined)).toEqual([])
  })

  it('times the words: each for as long as it takes to sing, up to the next', () => {
    const [line] = timeline(byWord, 200)
    const words = line.words.map((w) => [w.t, w.e, w.text])
    expect(words.map(([t, , text]) => [t, text])).toEqual([
      [5, 'Rain'],
      [5.5, 'down'],
      [6, 'on'],
      [6.4, 'me'],
    ])
    // Rain and down run into the next; on and me (short) are sung sooner than that.
    expect(words[0][1]).toBe(5.5)
    expect(words[1][1]).toBe(6)
    expect(words[2][1]).toBeCloseTo(6 + 2 * 0.17)
    expect(words[3][1]).toBeCloseTo(6.4 + 2 * 0.17)
    expect(line.e).toBeCloseTo(6.4 + 1.4 / 3)
  })

  it("doesn't stretch a word across a pause, and uses the file's word ends", () => {
    const [paused] = timeline(
      {
        kind: 'word',
        lines: [
          {
            time_ms: 1000,
            text: 'Hold on tight',
            words: [
              { time_ms: 1000, text: 'Hold ' },
              { time_ms: 1400, text: 'on ' },
              { time_ms: 3000, text: 'tight' },
            ],
          },
        ],
      },
      200,
    )
    // "on" is sung, then a pause: it's filled by 1.74 s, not crawling till tight at 3 s.
    expect(paused.words[1].e).toBeCloseTo(1.4 + 2 * 0.17)
    const [said] = timeline(
      {
        kind: 'word',
        lines: [
          {
            time_ms: 1000,
            text: 'Hold on',
            words: [
              { time_ms: 1000, text: 'Hold ', end_ms: 1900 },
              { time_ms: 2000, text: 'on', end_ms: 2900 },
            ],
          },
        ],
      },
      200,
    )
    expect(said.words.map((w) => w.e)).toEqual([1.9, 2.9])
    expect(said.e).toBe(2.9)
    // An end that's just the next word's start (as many files write them) says nothing:
    // the word's own length is used.
    const [joined] = timeline(
      {
        kind: 'word',
        lines: [
          {
            time_ms: 1000,
            text: 'Hold on',
            words: [
              { time_ms: 1000, text: 'Hold ', end_ms: 3000 },
              { time_ms: 3000, text: 'on', end_ms: 3300 },
            ],
          },
        ],
      },
      200,
    )
    expect(joined.words[0].e).toBeCloseTo(1 + 4 * 0.17)
    expect(joined.words[1].e).toBe(3.3)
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
