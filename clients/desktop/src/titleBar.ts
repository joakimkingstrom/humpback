/**
 * The window's title bar: the app draws its own, in the colours of the page in it. Play draws
 * it as its header, with the window's buttons in it (once it says it `handles` the title bar);
 * any other page (a sign-in page, an older server's Play, the app's own screens) gets a plain
 * strip at the top to drag the window by, as tall as a usual title bar.
 */

/** Play's header, which is the title bar when Play draws it. */
export const PLAY_BAR = 56

/** A usual title bar's height: macOS's, and Windows' and Linux's. */
export function plainBar(platform: NodeJS.Platform): number {
  return platform === 'darwin' ? 28 : 32
}

/** Where macOS's window buttons go in Play's header: centred in it (null: where they usually are). */
export function trafficLights(play: boolean): { x: number; y: number } | null {
  return play ? { x: 20, y: (PLAY_BAR - 16) / 2 } : null
}

/** The room the window's buttons take in Play's header: at the left on macOS, at the right
 * elsewhere (three buttons, 46 pixels each). */
export function buttonsRoom(platform: NodeJS.Platform): { left: number; right: number } {
  return platform === 'darwin' ? { left: 84, right: 0 } : { left: 0, right: 138 }
}

export type BarColours = { background: string; text: string }

/** The app's own colours, until a page says what its are. */
export const APP_COLOURS: BarColours = { background: '#0b1c2c', text: '#eaf4f4' }

const COLOUR = /^(#[0-9a-f]{3}|#[0-9a-f]{6}|rgba?\(\s*\d{1,3}\s*,\s*\d{1,3}\s*,\s*\d{1,3}\s*(,\s*([\d.]+)\s*)?\))$/i

/** A colour as a page sends it: plain ones only (#rgb, #rrggbb, rgb() and rgba()), and nothing
 * see-through (null: not one). */
function solidColour(sent: unknown): string | null {
  if (typeof sent !== 'string') return null
  const m = COLOUR.exec(sent.trim())
  return m && (m[3] === undefined || Number(m[3]) >= 1) ? sent.trim() : null
}

/** A page's colours, as it sends them (null: not colours). */
export function barColoursFrom(sent: unknown): BarColours | null {
  if (!sent || typeof sent !== 'object') return null
  const { background, text } = sent as Record<string, unknown>
  const [b, t] = [solidColour(background), solidColour(text)]
  return b && t ? { background: b, text: t } : null
}

/** The window buttons' strip on Windows and Linux: as tall as the bar, in the page's colours. */
export function overlay(play: boolean, colours: BarColours, platform: NodeJS.Platform) {
  return { color: colours.background, symbolColor: colours.text, height: play ? PLAY_BAR : plainBar(platform) }
}
