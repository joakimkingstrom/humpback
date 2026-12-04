import { expect, it } from 'vitest'
import { heroBase, heroStart, heroSteps } from './heroSize'

it('is as tall as the page’s header was, by the window', () => {
  expect(heroBase(500)).toBe(192)
  expect(heroBase(1000)).toBe(300)
  expect(heroBase(2000)).toBe(336)
})

it('offers the sizes the picture allows', () => {
  // A 16:9 picture 1000 wide is 563 tall: more than today's 300, less than double.
  expect(heroSteps(1000, 300, { w: 1600, h: 900 })).toEqual([300, 563])
  // A square one: today's, double, and the whole.
  expect(heroSteps(1000, 300, { w: 1000, h: 1000 })).toEqual([300, 600, 1000])
  // A wide one: only today's.
  expect(heroSteps(1000, 300, { w: 3000, h: 900 })).toEqual([300])
})

it('starts at the size chosen, or the nearest the picture allows', () => {
  expect(heroStart([300, 600, 1000], 'large')).toBe(1)
  expect(heroStart([300, 563], 'large')).toBe(1)
  expect(heroStart([300, 563], 'whole')).toBe(1)
  expect(heroStart([300], 'whole')).toBe(0)
  expect(heroStart([300, 600, 1000], 'standard')).toBe(0)
})
