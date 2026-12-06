import { describe, expect, it } from 'vitest'
import { STANDARD, shownWidgets } from './home'

const known = ['played', 'mixes', 'radios', 'repeat', 'artists', 'albums', 'rediscover', 'added']

describe('shownWidgets', () => {
  it('shows the standard set when nothing is saved', () => {
    expect(shownWidgets(null, known)).toEqual(STANDARD)
    expect(shownWidgets(undefined, known)).toEqual(STANDARD)
  })
  it('keeps the saved order, and an empty home stays empty', () => {
    expect(shownWidgets(['albums', 'played'], known)).toEqual(['albums', 'played'])
    expect(shownWidgets([], known)).toEqual([])
  })
  it('drops widgets that no longer exist, and repeats', () => {
    expect(shownWidgets(['gone', 'radios', 'radios', 'added'], known)).toEqual(['radios', 'added'])
  })
  it('shows a widget since split as the ones it became, in its place', () => {
    const today = ['todayreleases', 'todaypeople', 'todaynumberones', 'todaymore']
    expect(shownWidgets(['played', 'today', 'added'], [...known, ...today])).toEqual(['played', ...today, 'added'])
    // (One of them added since: not twice.)
    expect(shownWidgets(['todaymore', 'today'], [...known, ...today])).toEqual([
      'todaymore',
      'todayreleases',
      'todaypeople',
      'todaynumberones',
    ])
  })
})
