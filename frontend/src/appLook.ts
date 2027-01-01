import { useEffect } from 'react'
import { applyAppColours } from './accent'
import { useMe } from './api/hooks'
import { applyFonts } from './fonts'
import { usePlayingColour } from './player/coverColour'
import { applyPointers } from './pointers'
import { useStyle, useTheme } from './theme'
import { setOwnThemes } from './themes/styles'

/** The person's own look, put on the page: their theme, style, accent colour, and fonts (the
 * app's frame, and the mini window, which has no frame). */
export function useAppLook() {
  const me = useMe().data
  const [theme, setTheme, , themeName] = useTheme()
  // The user's accent colour, worked out for the current theme; or the main colour of the
  // cover playing ("Current track", as "Colours from what's playing" was before).
  const [styleId, setStyle] = useStyle()
  const chosenAccent = me?.preferences?.accent ?? null
  const fromTrack = chosenAccent === 'track' || (chosenAccent === null && me?.preferences?.cover_colours === true)
  const accent = fromTrack ? null : chosenAccent
  const cover = usePlayingColour(fromTrack)
  useEffect(() => {
    applyAppColours(accent, cover, theme)
    // (Play's pointers are drawn in them.)
    applyPointers()
    // (The style too: one may have an accent of its own.)
  }, [accent, cover, theme, styleId])
  // Fonts of their own choosing (Settings → You → Appearance).
  const fonts = me?.preferences?.fonts
  useEffect(() => applyFonts(fonts), [fonts])
  // A theme saved to the account wins over this browser's own choice.
  const savedTheme = me?.preferences?.theme ?? null
  useEffect(() => {
    if (savedTheme) setTheme(savedTheme)
  }, [savedTheme, setTheme])
  // The person's own themes (checked again as they arrive), then the style, kept with the theme.
  const savedThemes = me?.preferences?.themes
  useEffect(() => {
    if (savedThemes) setOwnThemes(savedThemes)
  }, [savedThemes])
  const savedStyle = me?.preferences?.style ?? null
  useEffect(() => {
    if (savedStyle) setStyle(savedStyle)
  }, [savedStyle, setStyle])
  return { theme, themeName, styleId }
}
