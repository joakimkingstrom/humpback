import { expect, it } from 'vitest'
import { coverTokens } from '../accent'
import { mainColour } from './coverColour'

const channels = (hex: string) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16))
const pixels = (colours: [number, number, number][]) => new Uint8ClampedArray(colours.flatMap(([r, g, b]) => [r, g, b, 255]))

it('finds a cover’s main colour: the hue most of it has, not its greys', () => {
  const cover = pixels([...Array(60).fill([30, 60, 200]), ...Array(30).fill([220, 40, 40]), ...Array(200).fill([128, 128, 128])])
  expect(mainColour(cover)).toBe('#1e3cc8')
  expect(mainColour(pixels(Array(100).fill([120, 120, 120])))).toBeNull() // (a grey cover)
})

it('makes the app’s colours from it: a readable accent, and a tint of the surfaces', () => {
  const dark = coverTokens('#3e63dd', 'dark')
  expect(dark['--color-accent']).toMatch(/^#[0-9a-f]{6}$/)
  expect(dark['--color-bg']).not.toBe('#17181c') // tinted
  expect(channels(dark['--color-bg']).every((c) => c < 0x40)).toBe(true) // still dark
  const light = coverTokens('#3e63dd', 'light')
  expect(channels(light['--color-surface']).every((c) => c > 0xe0)).toBe(true) // still light
})
