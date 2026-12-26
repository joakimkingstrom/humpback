import { describe, expect, it } from 'vitest'
import type { LibraryArtist } from '../api/myLibrary'
import { choose, degreesText, isIn, letIn, pick, pickOf, ruleOf, setGenre, varied } from './rule'

const artist = (key: number, style: string | null = null): LibraryArtist => ({
  key,
  name: `Artist ${key}`,
  thumb: null,
  tracks: 1,
  genres: ['rock'],
  style,
  popularity: null,
  alike: 0,
})

describe('My library’s rule', () => {
  it('starts with only what’s chosen, going no further', () => {
    expect(ruleOf()).toMatchObject({ way: 'chosen', degrees: 0, chosen: { genres: [], artists: [], added: [] } })
  })

  it('keeps each way’s choices by hand apart', () => {
    const all = choose({ ...ruleOf(), way: 'everything' }, [1], 'left_out')
    const chosen = choose({ ...all, way: 'chosen' }, [1, 2], 'added')
    expect(chosen.everything.left_out).toEqual([1])
    expect(chosen.chosen.added).toEqual([1, 2])
    // One choice each: a new one takes the last one's place.
    expect(choose(chosen, [1], 'left_out_alike').chosen).toMatchObject({ added: [2], left_out_alike: [1] })
  })

  it('brings back an artist left out alone, and adds one others may have taken out', () => {
    const out = choose({ ...ruleOf(), way: 'everything' }, [1], 'left_out')
    expect(letIn(out, [1]).everything).toEqual({ added: [], left_out: [], left_out_alike: [] })
    const alike = choose(out, [2], 'left_out_alike')
    expect(letIn(alike, [3]).everything.added).toEqual([3])
  })

  it('picks artists in a genre, crosses them out, and forgets them with their genre', () => {
    let rule = pick(setGenre(ruleOf(), 'rock', true), 1, 'yes', 'rock')
    expect(pickOf(rule, 1)).toBe('yes')
    rule = pick(rule, 1, 'left_out', 'rock')
    expect(pickOf(rule, 1)).toBe('left_out')
    expect(rule.chosen.artists).toEqual([])
    rule = pick(rule, 2, 'yes', 'rock')
    expect(setGenre(rule, 'rock', false).chosen).toMatchObject({ genres: [], artists: [] })
  })

  it('has an artist in when they’re no further than it goes', () => {
    const rule = { ...ruleOf(), degrees: 1 }
    expect([0, 1, 2, null].map((degree) => isIn(rule, { key: 1, degree, why: 'near' }))).toEqual([true, true, false, false])
    expect([0, 1, 2].map((n) => degreesText(n))).toEqual(['Only what you chose', 'One degree away', 'Two degrees away'])
  })

  it('shows the best known of each style in turn', () => {
    const artists = [artist(1, 'Punk'), artist(2, 'Punk'), artist(3, 'Punk'), artist(4, 'Shoegaze')]
    expect(varied(artists, 3).map((a) => a.key)).toEqual([1, 4, 2])
  })
})
