import { expect, it } from 'vitest'
import { pointer } from './pointers'

it('draws the badge in the accent colour, its mark in the colour on it', () => {
  const play = decodeURIComponent(pointer('play', 'rgb(242, 173, 69)', 'rgb(17, 17, 17)'))
  expect(play).toMatch(/^url\("data:image\/svg\+xml,<svg /)
  expect(play).toContain("<circle cx='22.5' cy='22.5' r='8.3' fill='rgb(242, 173, 69)'")
  expect(play).toContain("<path d='M20 18.4v8.2l6.8-4.1z' fill='rgb(17, 17, 17)'/>")
  expect(play).toMatch(/ 3 2, pointer$/)
  const open = decodeURIComponent(pointer('open', 'red', 'white'))
  expect(open).toContain("stroke='white'")
  expect(open).not.toContain('M20 18.4')
})
