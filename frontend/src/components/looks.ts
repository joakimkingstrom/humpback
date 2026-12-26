/** The shared looks of the controls: a button's, a field's, a pill's, so a style reaches them
 * all wherever they're made. The components (Button, Chip) are in ui.tsx. */

export type Variant = 'primary' | 'secondary' | 'ghost' | 'danger'

const variants: Record<Variant, string> = {
  primary: 'pop-outline bg-accent text-on-accent hover:bg-accent-strong',
  secondary: 'pop-outline bg-surface-2 text-text hover:bg-border',
  ghost: 'text-muted hover:text-text hover:bg-surface-2',
  danger: 'text-danger hover:bg-danger/10',
}

// Padding, text size and gap for each size of button. Set them with `size`, not in
// className: two classes for the same property don't reliably override each other.
const sizes = {
  xs: 'gap-1 px-2 py-1 text-xs',
  sm: 'gap-1.5 px-3 py-1.5 text-xs',
  md: 'gap-2 px-4 py-2 text-sm',
  lg: 'gap-2 px-4 py-3 text-sm',
  none: 'gap-2', // className sets them
}

/** A button's look, for a link that does a button's job (a download, a sign-in elsewhere). */
export type ButtonSize = keyof typeof sizes

export function buttonClass(variant: Variant = 'secondary', size: ButtonSize = 'md', round = false): string {
  return `inline-flex items-center justify-center ${round ? 'rounded-full' : 'rounded-lg'} font-semibold transition-colors ${sizes[size]} ${variants[variant]}`
}

/** The glass of what frames the page: the header, the sidebar beside it, and the side panels'
 * strips (About and lyrics' tabs, the queue's title and Save this session), see-through, with
 * the glow and the page blurred under them. (On a layer of its own, index.css, so the popovers
 * that open from them blur the page too.) */
export const frameGlass = 'frame-glass'

/** The bar at the top of a side panel (About and lyrics' tabs, the queue's title): the header's
 * glass, and one height, so the two line up side by side. */
export const panelBar = `flex h-15 shrink-0 items-center gap-1 ${frameGlass}`

/** The glass of the play bar along the foot, with what scrolls under it blurred. (On a layer of
 * its own, as frameGlass is.) */
export const barGlass = 'bar-glass'

/** A round icon button over a picture (now playing's controls), frosted: add its colours
 * (bg-surface/50 text-muted when it's off). */
export const roundButton =
  'pop-round flex size-10 shrink-0 items-center justify-center rounded-full backdrop-blur hover:bg-surface/80 hover:text-text'

/** A small icon button in a bar (the header's: back, search, the theme, sign out): quiet until
 * it's hovered, faded when there's nothing to do. */
export const iconButton = 'rounded-lg p-1.5 text-muted hover:bg-surface-2 hover:text-text disabled:pointer-events-none disabled:opacity-35'

/** The header's own buttons (Home, Library, Mixes, Settings, and the library switch beside
 * them): quiet until hovered, filled when it's where you are. */
export const navClass = ({ isActive }: { isActive: boolean }) =>
  `relative z-[1] rounded-lg px-3 py-2 text-sm font-medium transition-colors ${isActive ? 'marked-on text-text' : 'text-muted hover:text-text'}`
/** The background behind the header's page you're on: one, sliding from page to page. */
export const NAV_ON = 'pop-on rounded-lg bg-surface-2'

/** An outlined pill in the header: the way back to Explore, and Play's library switch (`on`:
 * its menu open). Without `inline-flex`, for the one that's hidden on a phone. */
export const navOutlinePill = (on = false) =>
  `pop-btn pop-pill items-center gap-1.5 h-8.5 rounded-full border border-border px-3 text-sm font-medium ${on ? 'bg-surface-2 text-text' : 'text-muted hover:text-text'}`

/** The header's mode switch, an on/off switch with words: Explore off, Play on (the accent
 * behind it). Its track (`on`: Play), the knob sliding under the mode you're in, and each
 * word. Without `grid`, for the one that's hidden on a phone. */
// (Framed as the other toggles are (Segmented), the chosen side on the accent pill.)
export const modeTrack = () =>
  'pop-mode seg-morph relative grid-cols-2 items-center h-8.5 rounded-lg border border-border bg-surface-2 p-0.5'
export const modeKnob = (on: boolean) =>
  `pop-mode-knob seg-pill pointer-events-none absolute inset-y-0.5 left-0.5 w-[calc(50%-0.125rem)] rounded-md bg-accent shadow-sm transition-transform duration-300 ease-out motion-reduce:transition-none ${on ? 'translate-x-full' : 'translate-x-0'}`
export const modeWord = (here: boolean) =>
  `relative flex h-full items-center justify-center px-3 text-sm font-medium transition-colors duration-300 motion-reduce:transition-none ${here ? 'text-on-accent' : 'text-muted hover:text-text'}`

/** A menu of the header's (Library, Mixes, the library switch): its panel, and each item. */
export const navMenuPanel = 'flex min-w-40 flex-col gap-1 rounded-xl border border-border bg-surface p-1 shadow-2xl'
export const navMenuItem = (on: boolean) =>
  `block rounded-lg px-3 py-2 text-left text-sm font-medium ${on ? 'bg-surface-2 text-text' : 'text-muted hover:bg-surface-2 hover:text-text'}`

const PILL_TONES = {
  filled: 'border border-transparent bg-surface-2 hover:bg-border',
  muted: 'border border-transparent bg-surface-2 text-muted hover:text-text',
  plain: 'border border-border text-muted hover:text-text',
  accent: 'border border-transparent bg-accent/15 text-accent hover:bg-accent/25',
}
// (Every tone has a border, seen or not, so pills in a row are one size whatever their tones.)

/** A pill that goes somewhere (a similar artist, a country): filled, quieter (plain), filled
 * but faded (muted: an artist not in the library) or in the accent colour; md for a row of
 * them on their own. */
export function pillClass(tone: keyof typeof PILL_TONES = 'filled', size: 'sm' | 'md' = 'sm'): string {
  return `pop-outline rounded-full ${size === 'md' ? 'px-3 py-1 text-sm' : 'px-2.5 py-1 text-xs'} ${PILL_TONES[tone]}`
}

/** A text field's frame: the same everywhere, so the styles reach them all. */
export const fieldFrame = 'pop-field rounded-lg border border-border bg-surface-2'
/** A text field's look, at the usual size (add its width). */
export const fieldClass = `${fieldFrame} px-3 py-2 text-sm`

/** A number in a tile on a card (Your listening, the library's counts, lyrics found): tinted,
 * outlined in Pop. Add its padding. */
export const statTile = 'pop-outline rounded-xl bg-surface-2/60'

/** A page of settings cards, two across on a wide window: each card as tall as what's in it,
 * never stretched to the height of the one beside it. */
export const cardGrid = 'grid items-start gap-4 lg:grid-cols-2'

/** One of a few choices shown side by side, a name over a line about it (where your scrobbles
 * come from): picked, it's in the accent colour. */
export function choiceTile(picked: boolean): string {
  return `pop-outline rounded-xl border p-3 text-left text-sm transition-colors ${
    picked ? 'border-accent bg-accent/10' : 'border-border hover:bg-surface-2'
  }`
}

/** The info panels (Info… of an album, a track or an artist): a tab, and a round icon button
 * (close, back). */
export const infoTab = (on: boolean) =>
  `relative -mb-px border-b-2 px-0.5 pb-2.5 pt-2 font-semibold ${on ? 'border-accent text-text' : 'border-transparent text-muted hover:text-text'} aria-disabled:cursor-not-allowed aria-disabled:opacity-45 aria-disabled:hover:text-muted`
export const infoRoundIcon = 'flex size-8 items-center justify-center rounded-full text-muted hover:bg-surface-2 hover:text-text'
/** A name in an info panel that opens what it names. */
export const infoLink = 'rounded-sm text-left underline decoration-border underline-offset-2 hover:decoration-accent'

/** The underline under the tab you're on (the classes the tab itself had: so the styles that
 * box it instead box the marker). */
export const TAB_ON = 'border-b-2 border-accent'
