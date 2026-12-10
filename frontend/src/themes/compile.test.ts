import { describe, expect, it } from 'vitest'
import { themeCss } from './compile'
import { checkTheme, type ThemeDefinition } from './definition'
import newsprint from './examples/good/newsprint.json'
import pop from './pop.json'

/** A rule's selectors (split on the commas outside brackets). */
function selectors(line: string): string[] {
  const out = ['']
  let depth = 0
  for (const ch of line.slice(0, -1)) {
    depth += ch === '(' ? 1 : ch === ')' ? -1 : 0
    if (ch === ',' && depth === 0) out.push('')
    else out[out.length - 1] += ch
  }
  return out.map((s) => s.trim())
}
const theme = (t: object) => checkTheme(t).theme as ThemeDefinition

describe('a theme’s CSS', () => {
  it('is Pop’s, from pop.json', () => {
    const css = themeCss(theme(pop))
    expect(css).toContain('--radius-md: 4px;')
    expect(css).toContain(
      ':root[data-styled] .pop-card {\nborder-width: 2px;\nborder-color: var(--color-text);\nbox-shadow: 5px 5px 0 var(--color-text);\n}',
    )
    expect(css).toContain(':root[data-styled] .pop-btn:active')
    expect(css).toContain('prefers-reduced-motion')
    // (Every rule hangs on the mark a theme sets.)
    for (const line of css.split('\n').filter((l) => l.endsWith('{') && !l.startsWith('@media')))
      expect(
        selectors(line).every((s) => s.startsWith(':root[data-styled]')),
        line,
      ).toBe(true)
  })

  it('is nothing for a theme of only names: the rest stays Soft', () => {
    expect(themeCss(theme({ format: 1, id: 'blank', name: 'Blank' }))).toBe('')
  })

  it('never has the file’s words in it', () => {
    const css = themeCss(theme({ ...newsprint, name: '}</style><script>x</script>', description: 'url(evil)', author: '@import' }))
    for (const word of ['script', 'evil', '@import', '</style>']) expect(css).not.toContain(word)
  })

  it('keeps numbers in bounds whatever it’s given', () => {
    const css = themeCss({ ...theme(pop), corners: 1e9, lines: { width: -5 as number, colour: 'text' } } as ThemeDefinition)
    expect(css).toContain('--radius-md: 24px;')
    expect(css).toContain('border-width: 1px;')
  })

  it('has the colours for light and dark apart', () => {
    const css = themeCss(theme(newsprint))
    expect(css).toMatch(/:root\[data-styled\]:not\(\[data-theme='light'\]\) \{\n--color-bg: #/)
    expect(css).toMatch(/:root\[data-styled\]\[data-theme='light'\] \{\n--color-bg: #/)
  })
})
