import { act, renderHook } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import { useStoredChoice } from './storedChoice'

const SORTS = ['title', 'plays', 'added'] as const

describe('useStoredChoice', () => {
  afterEach(() => localStorage.clear())

  it('starts on the fallback, and remembers a choice for next time', () => {
    const first = renderHook(() => useStoredChoice('some-sort', SORTS, 'title'))
    expect(first.result.current[0]).toBe('title')
    act(() => first.result.current[1]('plays'))
    expect(first.result.current[0]).toBe('plays')
    const again = renderHook(() => useStoredChoice('some-sort', SORTS, 'title'))
    expect(again.result.current[0]).toBe('plays')
  })

  it("ignores a stored value that isn't an option any more", () => {
    localStorage.setItem('some-sort', 'popularity')
    const { result } = renderHook(() => useStoredChoice('some-sort', SORTS, 'title'))
    expect(result.current[0]).toBe('title')
  })
})
