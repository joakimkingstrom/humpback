import { expect, it } from 'vitest'
import { playPointer } from './pointers'

it('is just a play icon in the accent colour, clicking at its middle', () => {
  const play = decodeURIComponent(playPointer('rgb(242, 173, 69)', 'rgb(17, 17, 17)'))
  expect(play).toMatch(/^url\("data:image\/svg\+xml,<svg /)
  expect(play).toContain("<circle cx='15' cy='15' r='12.5' fill='rgb(242, 173, 69)'")
  expect(play).toContain("fill='rgb(17, 17, 17)'/>")
  expect(play).not.toContain('M3 2v17') // (no arrow)
  expect(play).toMatch(/ 15 15, pointer$/)
})
