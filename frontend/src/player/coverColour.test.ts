import { expect, it } from 'vitest'
import { mainColour } from './coverColour'

const pixels = (colours: [number, number, number][]) => new Uint8ClampedArray(colours.flatMap(([r, g, b]) => [r, g, b, 255]))

it('finds a cover’s main colour: the hue most of it has, not its greys', () => {
  const cover = pixels([...Array(60).fill([30, 60, 200]), ...Array(30).fill([220, 40, 40]), ...Array(200).fill([128, 128, 128])])
  expect(mainColour(cover)).toBe('#1e3cc8')
  expect(mainColour(pixels(Array(100).fill([120, 120, 120])))).toBeNull() // (a grey cover)
})
