import { describe, expect, it } from 'vitest'
import { GRID, SIDE, hexToRgb, isColour, points, readCover, seedOf, tone } from './backdrop'

type Rgb = [number, number, number]

/** A SIDE×SIDE cover: its top half one colour, its bottom half another. */
function halves(top: Rgb, bottom: Rgb): Uint8ClampedArray {
  const out = new Uint8ClampedArray(SIDE * SIDE * 4)
  for (let y = 0; y < SIDE; y++) {
    for (let x = 0; x < SIDE; x++) {
      const [r, g, b] = y < SIDE / 2 ? top : bottom
      out.set([r, g, b, 255], (y * SIDE + x) * 4)
    }
  }
  return out
}

const BLUE: Rgb = [30, 60, 200]
const RED: Rgb = [220, 40, 40]
const GREY: Rgb = [128, 128, 128]

describe('the glow behind Dark and Light', () => {
  it('counts only colours: not black, grey or white', () => {
    expect(isColour(BLUE)).toBe(true)
    expect(isColour(GREY)).toBe(false)
    expect(isColour([5, 5, 10])).toBe(false)
    expect(isColour([250, 250, 255])).toBe(false)
  })

  it('reads where a cover’s colours are, and its main ones', () => {
    const cover = readCover(halves(BLUE, RED))
    expect(cover.grid.slice(0, 2 * GRID).every((c) => c && c[2] > c[0])).toBe(true) // blue at the top
    expect(cover.grid.slice(2 * GRID).every((c) => c && c[0] > c[2])).toBe(true) // red at the bottom
    expect(cover.palette).toHaveLength(2)
    expect(readCover(halves(GREY, [0, 0, 0])).palette).toHaveLength(0)
  })

  it('tones a colour darker for Dark and paler for Light', () => {
    const dark = tone(BLUE, 'dark')
    const light = tone(BLUE, 'light')
    expect(Math.max(...dark)).toBeCloseTo(0.4 * 255, 0)
    expect(Math.min(...light)).toBeGreaterThan(160)
    expect(dark[2]).toBeGreaterThan(dark[0]) // still blue
  })

  it('places the colours as on the cover, or the theme’s own background without any', () => {
    const cover = readCover(halves(BLUE, RED))
    const at = points(cover, 'cover', 'dark', '#0b1c2c', 100, 'a')
    expect(at[0].rgb[2]).toBeGreaterThan(at[0].rgb[0])
    expect(at[GRID * GRID - 1].rgb[0]).toBeGreaterThan(at[GRID * GRID - 1].rgb[2])
    const plain = points(readCover(halves(GREY, GREY)), 'cover', 'dark', '#0b1c2c', 100, 'a')
    expect(plain.every((p) => p.rgb.join() === '11,28,44')).toBe(true)
  })

  it('fills the background with the scattered colours, some stronger than others', () => {
    const cover = readCover(halves(BLUE, RED))
    for (const [theme, base] of [
      ['dark', '#0b1c2c'],
      ['light', '#eaf4f4'],
    ] as const) {
      const all = points(cover, 'random', theme, base, 100, 'cover-1').map((p) => p.rgb)
      const plain = hexToRgb(base)
      // Each at least 60% of the way from the background to its colour: none is left plain.
      const ends = cover.palette.map((c) => tone(c, theme))
      for (const rgb of all) {
        const shares = ends.map((end) => (rgb[0] - plain[0]) / (end[0] - plain[0]))
        const fits = ends.some(
          (end, i) => rgb.every((v, k) => Math.abs(plain[k] + (end[k] - plain[k]) * shares[i] - v) < 0.01) && shares[i] >= 0.6,
        )
        expect(fits).toBe(true)
      }
      expect(new Set(all.map((rgb) => rgb.join())).size).toBeGreaterThan(8)
    }
    const none = points(cover, 'random', 'dark', '#0b1c2c', 0, 'cover-1')
    expect(none.every((p) => p.rgb.join() === '11,28,44')).toBe(true)
  })

  it('scatters them the same way each time for a cover, and differently for another', () => {
    const cover = readCover(halves(BLUE, RED))
    const one = points(cover, 'random', 'light', '#eaf4f4', 60, 'cover-1')
    expect(points(cover, 'random', 'light', '#eaf4f4', 60, 'cover-1')).toEqual(one)
    expect(points(cover, 'random', 'light', '#eaf4f4', 60, 'cover-2')).not.toEqual(one)
    expect(seedOf('a')).not.toBe(seedOf('b'))
  })
})
