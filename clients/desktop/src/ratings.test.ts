import { describe, expect, it } from 'vitest'
import { choices, isCurrent, rateCommand, scaleOf, shortcutRating } from './ratings'

const half = { scale: 'half', like: 6 } as const
const whole = { scale: 'whole', like: 6 } as const
const thumbs = { scale: 'thumbs', like: 8 } as const

describe('ratings as the person rates', () => {
  it('goes by whole stars when Play doesn’t say', () => {
    const now = { key: '1', title: 'T', artist: null, album: null, cover: null, playing: true, rating: null }
    expect(scaleOf(now)).toEqual(whole)
    expect(scaleOf({ ...now, scale: 'thumbs', like: 10 })).toEqual({ scale: 'thumbs', like: 10 })
  })

  it('offers halves, whole stars, or Dislike and Like', () => {
    expect(choices(half).map((c) => c.label)).toEqual(['½', '★', '★½', '★★', '★★½', '★★★', '★★★½', '★★★★', '★★★★½', '★★★★★'])
    expect(choices(whole).map((c) => c.rating)).toEqual([2, 4, 6, 8, 10])
    expect(choices(thumbs)).toEqual([
      { rating: 2, label: 'Dislike' },
      { rating: 8, label: 'Like' },
    ])
  })

  it('ticks the rating the track has (with likes, its side)', () => {
    expect(isCurrent(7, 7, half)).toBe(true)
    expect(isCurrent(8, 7, whole)).toBe(false)
    expect(isCurrent(8, 10, thumbs)).toBe(true)
    expect(isCurrent(2, 4, thumbs)).toBe(true)
    expect(isCurrent(2, null, thumbs)).toBe(false)
  })

  it('gives whole stars from the shortcuts; with likes, 1 dislikes, 2 likes, the rest nothing', () => {
    expect([1, 2, 3, 4, 5].map((n) => shortcutRating(n, half))).toEqual([2, 4, 6, 8, 10])
    expect([1, 2, 3, 4, 5].map((n) => shortcutRating(n, thumbs))).toEqual([2, 8, null, null, null])
  })

  it('asks Play for the rating, with its whole stars for an older Play', () => {
    expect(rateCommand(7, 3)).toEqual({ kind: 'rate', stars: 4, rating: 7, id: 3 })
    expect(rateCommand(1)).toEqual({ kind: 'rate', stars: 1, rating: 1 })
  })
})
