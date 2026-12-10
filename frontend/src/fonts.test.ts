import { afterEach, expect, it } from 'vitest'
import { applyFonts, fontFaces } from './fonts'

afterEach(() => applyFonts(null))

it('loads a chosen font from this server, and keeps the app’s own behind it', () => {
  applyFonts({ heading: 'Playfair Display', text: null })
  const root = document.documentElement
  expect(root.style.getPropertyValue('--font-heading')).toBe(`"Humpback heading", 'Faculty Glyphic', var(--font-display)`)
  expect(root.style.getPropertyValue('--font-sans')).toBe('')
  expect(root.hasAttribute('data-own-heading')).toBe(true)
  expect(document.getElementById('own-fonts')?.textContent).toBe(
    '@font-face { font-family: "Humpback heading"; src: url("/api/artwork/fonts/file?family=Playfair%20Display"); font-display: swap; }',
  )
})

it('takes them away again without a choice', () => {
  applyFonts({ heading: 'Anton', display: 'Anton', text: 'Inter' })
  expect(fontFaces({ display: 'Anton' })).toContain('"Humpback display"')
  applyFonts({})
  const root = document.documentElement
  expect(root.style.getPropertyValue('--font-heading')).toBe('')
  expect(root.style.getPropertyValue('--font-display')).toBe('')
  expect(root.hasAttribute('data-own-heading')).toBe(false)
  expect(document.getElementById('own-fonts')).toBeNull()
})
