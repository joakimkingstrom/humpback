import { describe, expect, it } from 'vitest'
import { fill, fits, room, side, sideSplit, where } from './mixtape'

const four = 240

describe('mix tapes', () => {
  it('fills side A first (45 minutes), then side B', () => {
    expect(sideSplit(Array(14).fill(four))).toBe(11)
    expect(fits('tape', Array(20).fill(four))).toBe(true)
    expect(fits('tape', Array(10).fill(600))).toBe(false) // (4 a side, two left over)
    expect(fits('tape', Array(40).fill(60))).toBe(true) // (only the time counts, not how many)
    expect(room('tape', Array(14).fill(four))).toBe(45 * 60 - 3 * four)
  })

  it('holds 74 minutes on a CD', () => {
    expect(fits('cd', Array(18).fill(four))).toBe(true)
    expect(fits('cd', Array(19).fill(four))).toBe(false)
    expect(room('cd', Array(18).fill(four))).toBe(74 * 60 - 18 * four)
  })

  it('puts on as many of a playlist as fit, in its order', () => {
    const songs = Array.from({ length: 30 }, (_, i) => ({ i, s: four }))
    expect(fill(songs, 'cd', (x) => x.s)).toHaveLength(18)
    expect(fill(songs, 'tape', (x) => x.s)).toHaveLength(22) // (11 a side)
  })

  it('knows where on a side the tape is', () => {
    const seconds = [600, 1200, 1200, 300] // side A: the first two (30 minutes); side B: the rest
    expect(side(seconds, 'B')).toEqual([
      { n: 2, start: 0, length: 1200 },
      { n: 3, start: 1200, length: 300 },
    ])
    expect(where(seconds, 'A', 700)).toEqual({ n: 1, at: 100 })
    expect(where(seconds, 'A', 1900)).toBeNull() // (blank tape to the end of the side)
    expect(where(seconds, 'B', 1250)).toEqual({ n: 3, at: 50 })
  })
})
