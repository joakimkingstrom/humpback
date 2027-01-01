import { act, renderHook } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import { useStyle } from './theme'
import newsprint from './themes/examples/good/newsprint.json'
import { setOwnThemes } from './themes/styles'

afterEach(() => {
  act(() => {
    setOwnThemes([])
    useStyleChoose('soft')
  })
  localStorage.clear()
})

let useStyleChoose: (id: string) => void = () => {}
const sheet = () => document.getElementById('humpback-style')?.textContent ?? ''

function render() {
  const hook = renderHook(() => useStyle())
  useStyleChoose = hook.result.current[1]
  return hook
}

describe('the style', () => {
  it('is Soft unless another is chosen, with nothing on the page', () => {
    const { result } = render()
    expect(result.current[0]).toBe('soft')
    expect(document.documentElement.dataset.style).toBeUndefined()
    expect(document.getElementById('humpback-style')).toBeNull()
  })

  it('goes on the page as it’s chosen, and is kept in this browser', () => {
    const { result } = render()
    act(() => result.current[1]('pop'))
    expect(result.current[0]).toBe('pop')
    expect(document.documentElement.dataset.style).toBe('pop')
    expect(document.documentElement.dataset.styled).toBe('')
    expect(sheet()).toContain(':root[data-styled] .pop-card')
    expect(localStorage.getItem('style')).toBe('pop')
    act(() => result.current[1]('soft'))
    expect(document.documentElement.dataset.style).toBeUndefined()
    expect(document.getElementById('humpback-style')).toBeNull()
  })

  it('ignores a style it doesn’t know (one since removed, say)', () => {
    localStorage.setItem('style', 'neon')
    const { result } = render()
    expect(result.current[0]).toBe('soft')
    act(() => result.current[1]('neon'))
    expect(localStorage.getItem('style')).toBe('neon')
    expect(document.documentElement.dataset.style).toBeUndefined()
  })

  it('has a name and a tip for each of the app’s own, Soft first', () => {
    const { result } = render()
    const options = result.current[2]
    expect(options.map((o) => o.id)).toEqual(['soft', 'pop', 'chart', 'receiver'])
    for (const s of options) expect(s.label && s.tip).toBeTruthy()
  })

  it('offers the person’s own themes, checked, and keeps the chosen one for the next load', () => {
    const { result } = render()
    act(() => setOwnThemes([newsprint, { ...newsprint, id: 'pop' }, { format: 1, id: 'bad', name: 'Bad', corners: 'round' }]))
    // (Not one with the app's own id, nor one that doesn't pass.)
    expect(result.current[2].map((o) => [o.id, o.own])).toEqual([
      ['soft', false],
      ['pop', false],
      ['chart', false],
      ['receiver', false],
      ['newsprint', true],
    ])
    act(() => result.current[1]('newsprint'))
    expect(document.documentElement.dataset.style).toBe('newsprint')
    expect(JSON.parse(localStorage.getItem('style-theme')!).id).toBe('newsprint')
    // Removed: it shows as Soft, and its look goes.
    act(() => setOwnThemes([]))
    expect(result.current[0]).toBe('soft')
    expect(document.documentElement.dataset.style).toBeUndefined()
  })
})
