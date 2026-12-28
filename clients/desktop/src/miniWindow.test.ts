import { describe, expect, it } from 'vitest'
import { isOver, lookChange, miniAddress } from './miniWindow'

describe('the mini window', () => {
  it('opens only the page of your server, for an id', () => {
    expect(miniAddress('https://m.example', 'k3j9x0q2ab')).toBe('https://m.example/mini?with=k3j9x0q2ab')
    for (const id of ['', 'a&b=c', '../play', 'x'.repeat(40), 7, null]) expect(miniAddress('https://m.example', id)).toBeNull()
    expect(miniAddress(null, 'k3j9x0q2ab')).toBeNull()
  })
  it('takes only what it knows from its page', () => {
    expect(lookChange({ frame: true, x: 5 })).toEqual({ frame: true })
    expect(lookChange({ frame: 'yes', onTop: false })).toEqual({ onTop: false })
    expect(lookChange(null)).toEqual({})
  })
  it('knows when the pointer is over it', () => {
    const w = { x: 100, y: 50, width: 200, height: 200 }
    expect(isOver({ x: 100, y: 50 }, w)).toBe(true)
    expect(isOver({ x: 299, y: 249 }, w)).toBe(true)
    expect(isOver({ x: 300, y: 100 }, w)).toBe(false)
  })
})
