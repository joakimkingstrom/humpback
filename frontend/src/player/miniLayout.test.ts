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
    expect(wideLayout(640, 300)).toMatchObject({ cover: 264, width: 314, stars: true, extras: true })
    expect(wideLayout(480, 210)).toMatchObject({ stars: false, extras: false, from: false, pills: false })
  })

  it('on its side, says where it plays from, and shows the pills, as soon as there’s room', () => {
    expect(wideLayout(640, 250)).toMatchObject({ from: false, pills: false })
    expect(wideLayout(640, 285)).toMatchObject({ from: true, pills: false })
    expect(wideLayout(640, 300)).toMatchObject({ from: true, pills: true, together: false })
    expect(wideLayout(720, 340)).toMatchObject({ from: true, pills: true, together: true, coverNote: false })
    // A cover's own line goes before the others; higher still, both.
    expect(wideLayout(720, 310, true)).toMatchObject({ pills: false, coverNote: true })
    expect(wideLayout(760, 380, true)).toMatchObject({ pills: true, coverNote: true })
  })

  it('on its side, keeps the rows close together, and inside the window', () => {
    for (let h = 240; h < 480; h += 10) {
      const { gap, cover, width } = wideLayout(890, h, true)
      expect(gap).toBeGreaterThanOrEqual(0)
      expect(gap).toBeLessThanOrEqual(16)
      expect(cover + width).toBeLessThan(890)
    }
  })
})
