import { describe, expect, it } from 'vitest'
import source from '../../public/cast/karaoke.js?raw'
import { filled, karaokeAt, singRowAt, singRows, timeline, type Line } from './karaoke'

// The TV's copy of karaoke's timing (public/cast/karaoke.js: the receiver has no build step)
// must show what the computer shows.
type Receiver = {
  filled: typeof filled
  karaokeAt: typeof karaokeAt
  singRows: typeof singRows
  singRowAt: typeof singRowAt
}
const scope: { humpbackKaraoke?: Receiver } = {}
new Function('globalThis', source)(scope)
const tv = scope.humpbackKaraoke!

const lines: Line[] = timeline(
  {
    kind: 'word',
    lines: [
      {
        time_ms: 9_000,
        text: 'Rain down on me',
        words: [
          { time_ms: 9_000, text: 'Rain ' },
          { time_ms: 9_500, text: 'down ' },
          { time_ms: 10_000, text: 'on ' },
          { time_ms: 10_400, text: 'me' },
        ],
      },
      { time_ms: 12_000, text: 'and the harbour holds its breath', words: [] },
      { time_ms: 15_000, text: '', words: [] },
      { time_ms: 40_000, text: 'The gulls have learned your whistle', words: [] },
      { time_ms: 44_000, text: 'and so have I', words: [] },
    ],
  },
  200,
)

describe("the TV's karaoke", () => {
  it('is timed as the computer times it', () => {
    const rows = singRows(lines)
    expect(tv.singRows(lines)).toEqual(rows)
    for (let t = 0; t < 60; t += 0.25) {
      expect(tv.karaokeAt(lines, t)).toEqual(karaokeAt(lines, t))
      expect(tv.singRowAt(rows, lines, t)).toBe(singRowAt(rows, lines, t))
      expect(tv.filled(t, 9, 9.5)).toBe(filled(t, 9, 9.5))
    }
    expect(tv.karaokeAt([], 3)).toEqual(karaokeAt([], 3))
  })
})
