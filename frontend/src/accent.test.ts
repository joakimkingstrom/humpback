import { describe, expect, it } from 'vitest'
import {
  accentTokens,
  applyAccent,
  applyAppColours,
  contrast,
  COVER_LIMITS,
  coverAccent,
  PRESETS,
  rgbToHex,
  toLch,
  type Theme,
} from './accent'

describe('accent colours', () => {
  it('keeps every preset at 3:1 or more against the surface in both themes', () => {
    for (const [, hex] of PRESETS) {
      expect(contrast(accentTokens(hex, 'dark')['--color-chart'], '#11263a')).toBeGreaterThanOrEqual(3)
      expect(contrast(accentTokens(hex, 'light')['--color-chart'], '#ffffff')).toBeGreaterThanOrEqual(3)
    }
  })

  it('fixes colours that would vanish against the background', () => {
    const navyOnDark = accentTokens('#101030', 'dark')['--color-accent']
    expect(contrast(navyOnDark, '#11263a')).toBeGreaterThanOrEqual(3)
    const paleOnLight = accentTokens('#fff3a0', 'light')['--color-accent']
    expect(contrast(paleOnLight, '#ffffff')).toBeGreaterThanOrEqual(3)
  })

  it('picks readable text on the accent', () => {
    expect(accentTokens('#ffc53d', 'dark')['--color-on-accent']).toBe('#0b1c2c')
    expect(accentTokens('#3e63dd', 'light')['--color-on-accent']).toBe('#ffffff')
  })

  it('sets and clears the CSS variables', () => {
    const root = document.createElement('div')
    applyAccent('#3e63dd', 'light', root)
    expect(root.style.getPropertyValue('--color-accent')).toBeTruthy()
    applyAccent(null, 'light', root)
    expect(root.style.getPropertyValue('--color-accent')).toBe('')
  })

  describe("a cover's accent", () => {
    // Covers of every hue, from deep to pale, greyish to neon.
    const covers: string[] = []
    for (let r = 0; r <= 255; r += 51)
      for (let g = 0; g <= 255; g += 51) for (let b = 0; b <= 255; b += 51) covers.push(rgbToHex([r, g, b]))
    const SURFACES: Record<Theme, string[]> = { dark: ['#11263a', '#121212'], light: ['#ffffff', '#fdfdfb'] }

    it("keeps within the theme's lightness, and no more colourful than it allows", () => {
      for (const theme of ['dark', 'light'] as const) {
        const { lightness, chroma } = COVER_LIMITS[theme]
        for (const cover of covers) {
          const [l, c] = toLch(coverAccent(cover, theme))
          expect(l).toBeGreaterThanOrEqual(lightness[0] - 0.01)
          expect(l).toBeLessThanOrEqual(lightness[1] + 0.01)
          expect(c).toBeLessThanOrEqual(chroma + 0.01)
        }
      }
    })

    it('reads at 3:1 or more on the surfaces of every theme (Dark, Black, Light, White)', () => {
      for (const theme of ['dark', 'light'] as const)
        for (const cover of covers)
          for (const surface of SURFACES[theme])
            expect(contrast(accentTokens(coverAccent(cover, theme), theme)['--color-accent'], surface)).toBeGreaterThanOrEqual(3)
    })

    it('keeps its hue: a neon cover gives its colour, not its glare', () => {
      for (const [neon, theme] of [
        ['#ff00ff', 'dark'],
        ['#7cff00', 'dark'],
        ['#ff0000', 'light'],
        ['#0040ff', 'light'],
      ] as const) {
        const [, c, hue] = toLch(coverAccent(neon, theme))
        const [, c0, hue0] = toLch(neon)
        expect(c).toBeLessThan(c0)
        expect(Math.abs(Math.atan2(Math.sin(hue - hue0), Math.cos(hue - hue0)))).toBeLessThan(0.05)
      }
    })

    it('leaves a calm colour as it is', () => {
      expect(coverAccent('#4fd1c5', 'dark')).toBe('#4fd1c5')
      expect(coverAccent('#278681', 'light')).toBe('#278681')
    })

    it("is what the app's colours use, while a colour of one's own is left alone", () => {
      const root = document.createElement('div')
      applyAppColours(null, '#ff00ff', 'dark', root)
      expect(root.style.getPropertyValue('--color-accent')).toBe(coverAccent('#ff00ff', 'dark'))
      applyAppColours('#ff00ff', null, 'dark', root)
      expect(root.style.getPropertyValue('--color-accent')).toBe('#ff00ff')
    })
  })
})
