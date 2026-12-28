import { describe, expect, it } from 'vitest'
import { miniLayout, tallLayout, wideLayout } from './miniLayout'

describe('the mini window by its size', () => {
  it('goes from just the cover to the whole Now playing screen', () => {
    expect(miniLayout(200, 200)).toBe('small')
    expect(miniLayout(640, 190)).toBe('small')
    expect(miniLayout(340, 624)).toBe('tall')
    expect(miniLayout(400, 400)).toBe('tall')
    expect(miniLayout(640, 300)).toBe('wide')
    expect(miniLayout(1100, 680)).toBe('large')
    // (Wide, but too low for the whole screen.)
    expect(miniLayout(1100, 400)).toBe('wide')
  })

  it('upright, gives up the rating and then the small buttons before the cover', () => {
    expect(tallLayout(340, 624)).toEqual({ cover: 299, stars: true, extras: true })
    expect(tallLayout(340, 480)).toMatchObject({ stars: false, extras: true })
    expect(tallLayout(300, 400)).toMatchObject({ stars: false, extras: false })
    for (const [w, h] of [
      [260, 230],
      [340, 624],
      [600, 1200],
    ] as const) {
      expect(tallLayout(w, h).cover).toBeLessThanOrEqual(w - 40)
      expect(tallLayout(w, h).cover).toBeGreaterThanOrEqual(80)
    }
  })

  it('on its side, keeps room beside the cover', () => {
    expect(wideLayout(640, 300)).toEqual({ cover: 264, stars: true, extras: true })
    expect(wideLayout(480, 210)).toMatchObject({ stars: false, extras: false })
  })
})
