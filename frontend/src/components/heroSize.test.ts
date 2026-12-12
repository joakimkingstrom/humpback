import { expect, it } from 'vitest'
import { heroBase, heroPosition, heroSizeOf, heroStart, heroSteps } from './heroSize'

it('is as tall as the page’s header was, by the window', () => {
  expect(heroBase(500)).toBe(192)
  expect(heroBase(1000)).toBe(300)
  expect(heroBase(2000)).toBe(336)
})

it('offers the sizes the picture allows', () => {
  // A 16:9 picture 1000 wide is 563 tall: more than half as tall again as the usual 300.
  expect(heroSteps(1000, 300, { w: 1600, h: 900 })).toEqual([300, 450, 563])
  // A 2:1 one is 500 tall: only a little more than 450, so two steps.
  expect(heroSteps(1000, 300, { w: 2000, h: 1000 })).toEqual([300, 450, 500])
  expect(heroSteps(1000, 300, { w: 2200, h: 1000 })).toEqual([300, 455])
  // A square one: the usual, half as tall again, and the whole.
  expect(heroSteps(1000, 300, { w: 1000, h: 1000 })).toEqual([300, 450, 1000])
  expect(heroSizeOf([300, 450, 1000], 1)).toBe('large')
  expect(heroSizeOf([300, 455], 1)).toBe('whole')
  expect(heroSizeOf([300, 455], 0)).toBe('standard')
  // A wide one: only today's.
  expect(heroSteps(1000, 300, { w: 3000, h: 900 })).toEqual([300])
})

it('starts at the size chosen, or the nearest the picture allows', () => {
  expect(heroStart([300, 450, 1000], 'large')).toBe(1)
  expect(heroStart([300, 563], 'large')).toBe(1)
  expect(heroStart([300, 563], 'whole')).toBe(1)
  expect(heroStart([300], 'whole')).toBe(0)
  expect(heroStart([300, 450, 1000], 'standard')).toBe(0)
})

it('shows the part chosen, and grows from it both ways until an edge', () => {
  // A picture 1,000 tall in a header 300 tall: 700 to spare.
  expect(heroPosition(1000, 300, null)).toBe(30) // (nothing chosen: nearer the top, as ever)
  // The middle of what shows is half way down: 350 to 650.
  expect(heroPosition(1000, 300, 0.5)).toBeCloseTo((350 / 700) * 100)
  // Half as tall again, from the same spot: 275 to 725, equally up and down.
  expect(heroPosition(1000, 450, 0.5)).toBeCloseTo((275 / 550) * 100)
  // Near the top: 50 to 350 at the usual size; taller, it reaches the top edge and grows downwards only.
  expect(heroPosition(1000, 300, 0.2)).toBeCloseTo((50 / 700) * 100)
  expect(heroPosition(1000, 450, 0.2)).toBe(0)
  expect(heroPosition(1000, 300, 1)).toBe(100)
  // No taller than the header: nothing to choose.
  expect(heroPosition(300, 300, 0.9)).toBe(50)
})
