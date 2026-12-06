import { describe, expect, it } from 'vitest'
import { checkTheme, contrast, MAX_THEME_BYTES, readTheme } from './definition'
import pop from './pop.json'

// (The same files the server's tests check: the two have to agree.)
const good = import.meta.glob<string>('./examples/good/*.json', { query: '?raw', import: 'default', eager: true })
const bad = import.meta.glob<string>('./examples/bad/*.json', { query: '?raw', import: 'default', eager: true })

describe('a theme file', () => {
  it('passes when it’s right', () => {
    expect(checkTheme(pop).theme?.id).toBe('pop')
    expect(Object.keys(good).length).toBeGreaterThanOrEqual(2)
    for (const [name, text] of Object.entries(good)) expect(readTheme(text).problems, name).toBeUndefined()
  })

  it('is turned down, with the reasons in words, when it isn’t', () => {
    expect(Object.keys(bad).length).toBeGreaterThanOrEqual(10)
    for (const [name, text] of Object.entries(bad)) {
      const { problems } = readTheme(text)
      expect(problems?.length, name).toBeGreaterThan(0)
      for (const p of problems!) expect(p).toMatch(/^[A-Za-z_.]/)
    }
  })

  it('says what’s wrong', () => {
    expect(checkTheme({ ...pop, corners: 99 }).problems).toEqual(['corners should be from 0 to 24'])
    expect(checkTheme({ ...pop, lines: { width: 2, colour: 'red' } }).problems?.[0]).toMatch(/^lines.colour should be one of/)
    expect(checkTheme({ ...pop, script: 'alert(1)' }).problems).toEqual(["script isn't part of a theme"])
    expect(checkTheme({ ...pop, headings: { weight: 750 } }).problems).toEqual(['headings.weight goes in steps of 100'])
    expect(checkTheme([]).problems).toEqual(['The theme should be an object ({ … })'])
  })

  it('isn’t read when it’s too big or isn’t JSON', () => {
    expect(readTheme(' '.repeat(MAX_THEME_BYTES + 1)).problems?.[0]).toMatch(/at most 16 KB/)
    expect(readTheme('{ corners: 4 }').problems?.[0]).toMatch(/should be JSON/)
  })

  it('has colours that can be read', () => {
    const dark = { bg: '#000000', surface: '#111111', surface_2: '#222222', border: '#333333', text: '#ffffff', muted: '#999999' }
    expect(checkTheme({ ...pop, colours: { dark } }).theme).toBeTruthy()
    expect(checkTheme({ ...pop, colours: { dark: { ...dark, text: '#333333' } } }).problems?.[0]).toMatch(/text on bg is too hard to read/)
    expect(contrast('#000000', '#ffffff')).toBeCloseTo(21)
  })
})
