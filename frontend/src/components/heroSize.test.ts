import { expect, it } from 'vitest'
import { heroBase, heroSizeOf, heroStart, heroSteps } from './heroSize'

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
