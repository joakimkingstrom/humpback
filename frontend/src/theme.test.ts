import { act, renderHook } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import { STYLES, useStyle } from './theme'

afterEach(() => {
  localStorage.removeItem('style')
  delete document.documentElement.dataset.style
})

describe('the style', () => {
  it('is Soft unless another is chosen, with no mark on the page', () => {
    const { result } = renderHook(() => useStyle())
    expect(result.current[0]).toBe('soft')
    expect(document.documentElement.dataset.style).toBeUndefined()
  })

  it('goes on the page as it’s chosen, and is kept in this browser', () => {
    const { result } = renderHook(() => useStyle())
    act(() => result.current[1]('pop'))
    expect(result.current[0]).toBe('pop')
    expect(document.documentElement.dataset.style).toBe('pop')
    expect(localStorage.getItem('style')).toBe('pop')
    act(() => result.current[1]('soft'))
    expect(document.documentElement.dataset.style).toBeUndefined()
  })

  it('ignores a style it doesn’t know (one from a newer version, say)', () => {
    localStorage.setItem('style', 'neon')
    const { result } = renderHook(() => useStyle())
    expect(result.current[0]).toBe('soft')
    act(() => result.current[1]('neon' as never))
    expect(localStorage.getItem('style')).toBe('neon')
    expect(document.documentElement.dataset.style).toBeUndefined()
  })

  it('has a name and a tip for each one, Soft first', () => {
    expect(STYLES[0].id).toBe('soft')
    for (const s of STYLES) expect(s.label && s.tip).toBeTruthy()
  })
})
