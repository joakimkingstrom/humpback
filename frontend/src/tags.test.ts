import { describe, expect, it } from 'vitest'
import { sameValue, showValue, showFieldValue } from './tags'

describe('tag edits', () => {
  it('compares and shows values', () => {
    expect(sameValue(['Rock', 'Alternative'], ['Alternative', 'Rock'])).toBe(true)
    expect(showValue(null)).toBe('(none)')
  })
})

describe('showFieldValue', () => {
  it('shows ratings as stars', () => {
    expect(showFieldValue('rating', '100')).toBe('5 ★')
    expect(showFieldValue('rating', '90')).toBe('4½ ★')
    expect(showFieldValue('rating', '10')).toBe('½ ★')
    expect(showFieldValue('rating', null)).toBe('(none)')
    expect(showFieldValue('title', 'Airbag')).toBe('Airbag')
  })
})
