import type { ThemeDefinition } from './definition'

/**
 * A theme's CSS, written from its settings. Only numbers (clamped again here, whatever the
 * checks said) and the app's own colour names ever reach the CSS: no text from the file does,
 * so a theme can't add a rule, a URL or a script of its own.
 *
 * The rules hang on marks in the app's markup (`pop-card`, `pop-btn`, `pop-seg`, …) and on
 * Tailwind's tokens, all under `:root[data-styled]`, which is set while a theme other than
 * Soft is on. A setting left out writes nothing: that part stays Soft.
 */

const R = ':root[data-styled]'

const COLOUR: Record<string, string> = {
  text: 'var(--color-text)',
  muted: 'var(--color-muted)',
  border: 'var(--color-border)',
  accent: 'var(--color-accent)',
}
const HEX = /^#[0-9a-fA-F]{6}$/

/** A whole number of pixels within bounds (anything else: the lower bound). */
function px(n: unknown, min: number, max: number): number {
  return typeof n === 'number' && Number.isFinite(n) ? Math.round(Math.min(max, Math.max(min, n))) : min
}
const colour = (c: unknown) => COLOUR[c as string] ?? COLOUR.text
const hex = (c: unknown) => (typeof c === 'string' && HEX.test(c) ? c.toLowerCase() : null)

export function themeCss(t: ThemeDefinition): string {
  const css: string[] = []
  const rule = (selector: string, body: string) => css.push(`${selector.replaceAll('&', R)} {\n${body}\n}`)

  // Corners: the cards' size, the rest of Tailwind's scale following it.
  if (t.corners != null) {
    const c = px(t.corners, 0, 24)
    const step = (d: number) => `${Math.max(0, c + d)}px`
    rule(
      '&',
      [
        `--radius-xs: ${step(-2)};`,
        `--radius-sm: ${step(-1)};`,
        `--radius-md: ${step(0)};`,
        `--radius-lg: ${step(0)};`,
        `--radius-xl: ${step(1)};`,
        `--radius-2xl: ${step(2)};`,
        `--radius-3xl: ${step(2)};`,
      ].join('\n'),
    )
  }
  const small = t.corners != null ? Math.max(0, px(t.corners, 0, 24) - 1) : 3

  // Lines: the frame round the page, the cards, what floats, Now playing's parts.
  const lines = t.lines ? { w: px(t.lines.width, 1, 4), c: colour(t.lines.colour) } : null
  // Shadows: solid, down and to the right.
  const shadow = t.shadows ? { o: px(t.shadows.offset, 1, 12), c: colour(t.shadows.colour) } : null
  const solid = (n: number, c = shadow?.c ?? COLOUR.text) => `${n}px ${n}px 0 ${c}`
  const nudge = shadow ? Math.max(2, Math.round(shadow.o * 0.6)) : 3
  if (lines) {
    const { w, c } = lines
    rule('& .pop-header', `border-bottom: ${w}px solid ${c};`)
    rule('& .pop-bar', `border-top: ${w}px solid ${c};`)
    // (The progress line runs along the top of the bar: there, the line is the frame.)
    rule('& .np-track', `stroke: ${c};`)
    rule("& .side-panel[class*='border-border']", `border-color: ${c};`)
    rule('& .side-panel.border-r', `border-right-width: ${w}px;`)
    rule('& .side-panel.border-l', `border-left-width: ${w}px;`)
    rule('& .pop-card', `border-width: ${w}px;\nborder-color: ${c};${shadow ? `\nbox-shadow: ${solid(shadow.o)};` : ''}`)
    rule(
      "& :is([role='menu'], [role='listbox'], [role='dialog'], [role='tooltip']).border, & :is(.shadow-lg, .shadow-xl, .shadow-2xl).border",
      `border-width: ${w}px;\nborder-color: ${c};`,
    )
    rule('& .pop-on', `box-shadow: inset 0 0 0 ${w}px ${c}${shadow ? `, ${solid(nudge)}` : ''};`)
    // A row of tabs: the line under it is the frame's, and the tab you're on is boxed (as the
    // header's page is) rather than underlined. (Room below and to the right for its shadow:
    // the rows scroll sideways, which would cut it off.)
    rule('& .pop-tabs.border-b', `border-bottom: ${w}px solid ${c};`)
    rule('& .pop-tabs', 'gap: 0.25rem;')
    rule(
      '& .pop-tabs .border-b-2',
      `border-bottom-width: 0;\npadding-block: 0.375rem;\nmargin: 0 ${nudge}px 0.5rem 0;\nborder-radius: var(--radius-lg);`,
    )
    rule('& .pop-tabs .border-b-2.px-1', 'padding-inline: 0.75rem;')
    rule(
      '& .pop-tabs .border-b-2.border-accent',
      `background: var(--color-surface);\nbox-shadow: inset 0 0 0 ${w}px ${c}${shadow ? `, ${solid(nudge)}` : ''};`,
    )
    rule('& .pop-room', `padding: 0 ${nudge}px ${nudge}px 0;`)
    // (The sidebar's sections: the line between them the frame's, the heading and its arrow firmer.)
    rule('& .pop-divide::before', `border-top: ${w}px solid ${c};`)
    rule('& .pop-divide button[aria-expanded]', 'color: var(--color-text);')
    rule('& .pop-divide svg', 'stroke-width: 2.6;')
    rule('& .pop-field', `border: ${w}px solid ${c};\ntransition: box-shadow 150ms ease;`)
    rule('& :is(.pop-field:focus, label.pop-field:focus-within)', `outline: none;${shadow ? `\nbox-shadow: ${solid(nudge)};` : ''}`)
    rule('& .pop-row:hover, & .pop-row[data-playing]', `background: var(--color-surface);\nbox-shadow: inset 0 0 0 ${w}px ${c};`)
    rule('& .pop-row[data-playing]', `box-shadow: inset 0 0 0 ${w}px ${c}${shadow ? `, ${solid(nudge, COLOUR.accent)}` : ''};`)
    if (shadow) {
      // (In the sidebar the row sits in a box that clips it while it's swiped: the box has the shadow.)
      rule('& .pop-swipe:has(> .pop-row[data-playing])', `box-shadow: ${solid(nudge, COLOUR.accent)};`)
      rule('& .pop-swipe > .pop-row[data-playing]', `box-shadow: inset 0 0 0 ${w}px ${c};`)
    }
    rule('& .pop-cover', `border: ${w + 1}px solid ${c};${shadow ? `\nbox-shadow: ${solid(shadow.o * 2 + 2)};` : ''}`)
    // (The back of a sleeve that turns over: its shadow turns with it.)
    if (shadow) rule('& .pop-cover.pop-back', `box-shadow: -${shadow.o * 2 + 2}px ${shadow.o * 2 + 2}px 0 ${shadow.c};`)
    rule('& .pop-round', `border: ${w}px solid currentColor;`)
    rule('& .pop-track', `height: 0.5rem;\nborder: ${w}px solid ${c};\nbackground: transparent;`)
    rule('& .pop-tab', `border: ${w}px solid ${c};\nborder-right: 0;${shadow ? `\nbox-shadow: -${nudge}px ${nudge}px 0 ${shadow.c};` : ''}`)
  }
  if (shadow) {
    const soft = `color-mix(in srgb, ${shadow.c} 85%, transparent)`
    rule('& .shadow-lg', `--tw-shadow: ${shadow.o - 1}px ${shadow.o - 1}px 0 var(--tw-shadow-color, ${soft});`)
    rule('& :is(.shadow-xl, .shadow-2xl)', `--tw-shadow: ${shadow.o + 2}px ${shadow.o + 2}px 0 var(--tw-shadow-color, ${soft});`)
  }

  // Outlines: the smaller things, framed thin and without a shadow.
  if (t.outlines) {
    const w = px(t.outlines.width, 1, 3)
    const c = colour(t.outlines.colour)
    // (Small shadows become the outline: solid shadows are for what's big or floats.)
    rule('& :is(.shadow-sm, .shadow, .shadow-md)', `--tw-shadow: 0 0 0 ${w}px var(--tw-shadow-color, ${c});`)
    rule(
      "& :is(input:not([type='checkbox'], [type='radio'], [type='range'], [type='color'], .pop-field), textarea).border, & .pop-outline, & :is(button, a, label).rounded-full.border:not(.pop-btn)",
      `border-width: ${w}px;\nborder-color: ${c};`,
    )
    rule('& .pop-outline', 'border-style: solid;')
    // (Something without a border of its own is outlined inside it, so it keeps its size and
    // still lines up with the dropdowns and fields beside it.)
    rule('& .pop-outline:not(.border)', `border-width: 0;\nbox-shadow: inset 0 0 0 ${w}px ${c};`)
    rule('& :is(button, a).bg-accent:is(.rounded-full, .rounded-lg, .rounded-md):not(.pop-btn, .pop-outline)', `border: ${w}px solid ${c};`)
    rule('& .pop-thumb', `border-radius: ${small}px;\nbox-shadow: 0 0 0 ${w}px ${c};`)
    // (The picture takes the outline's corners: no gaps between the two.)
    rule('& .pop-thumb > *', 'border-radius: inherit;')
    // (A round picture's outline follows it round.)
    rule('& .pop-thumb:has(> .rounded-full)', 'border-radius: 9999px;')
    rule("& input[type='checkbox']:not(:checked)", `border: ${w + 0.5}px solid ${c};\nborder-radius: ${small}px;`)
    rule("& input[type='checkbox']:checked", `border-radius: ${small}px;\nbox-shadow: 0 0 0 ${w}px ${c};`)
    rule("& input[type='radio']", `border: ${w + 0.5}px solid ${c};`)
    // (A small picture, a bar: outlined round the outside, so what's inside can't cover it.)
    // (:is takes its most specific part, so this wins over a picture's own outline, which comes later.)
    rule('& :is(.pop-thin, .pop-art.pop-thin)', `outline: ${w}px solid ${c};\noutline-offset: 0;`)
    // (Tiles to choose from, fonts and colours: framed thin, the chosen one framed twice as
    // thick, with a little shadow.)
    rule('& .pop-pick', `border: ${w}px solid ${c};`)
    rule("& .pop-pick:not([aria-pressed='true'], [aria-checked='true'], :has(input:checked))", 'box-shadow: none;')
    rule(
      "& .pop-pick:is([aria-pressed='true'], [aria-checked='true'], :has(input:checked))",
      `box-shadow: 0 0 0 ${w}px ${c}${shadow ? `, ${solid(nudge)}` : ''};`,
    )
    // (A chart's bars and slices, and a ring's edges.)
    rule('& .pop-shape', `stroke: ${c};\nstroke-width: ${w}px;`)
  }

  // Pills: squared off (a pill has words in it; a round button is an icon, a size-* square).
  if (t.pills === 'square') {
    rule(
      "& :is(button, a, label, span).rounded-full:not([class*='size-'], .pop-btn, .pop-mode, .pop-mode-knob):is(.border, .bg-accent, [class*='bg-accent/'], [role='tab'], .pop-outline)",
      `border-radius: ${small}px;`,
    )
    // (The header's library switch: a main button's frame, a pill's corners.)
    rule('& .pop-pill', `border-radius: ${small}px;`)
  }

  // The main buttons (play, MOAR!, the mode switch).
  if (t.buttons) {
    const w = lines?.w ?? 2
    const c = lines?.c ?? COLOUR.text
    if (t.buttons === 'solid') {
      rule(
        '& .pop-btn',
        `border: ${w}px solid ${c};\nbox-shadow: ${solid(nudge, c)};\ntransition: transform 120ms ease, box-shadow 120ms ease;`,
      )
      rule('& .pop-btn:hover', `scale: none;\ntransform: translate(-1px, -1px);\nbox-shadow: ${solid(nudge + 1, c)};`)
      rule('& .pop-btn:active', `transform: translate(2px, 2px);\nbox-shadow: ${solid(1, c)};`)
    } else rule('& .pop-btn', `border: ${w}px solid ${c};`)
  }

  // Segment toggles: one frame, square segments, the chosen one filled (not a box in a box).
  if (t.toggles === 'filled') {
    const w = t.outlines ? px(t.outlines.width, 1, 3) : 1
    const c = t.outlines ? colour(t.outlines.colour) : COLOUR.text
    rule(
      '& .pop-seg',
      `gap: 0;\npadding: 0;\noverflow: hidden;\nborder: ${w}px solid ${c};\nborder-radius: ${small}px;\nbackground: transparent;`,
    )
    rule('& .pop-seg button', 'border-radius: 0;\nbox-shadow: none;')
    // (Without the box's inner padding the buttons grow by as much, so the toggles stay as tall
    // as the dropdowns beside them.)
    rule("& .pop-seg[data-size='md'] button", 'padding-block: 0.5rem;')
    rule("& .pop-seg[data-size='sm'] button", 'padding-block: 0.375rem;')
    rule("& .pop-seg button:not([aria-pressed='true']):hover", 'background: color-mix(in srgb, var(--color-text) 8%, transparent);')
    rule("& .pop-seg:not([data-slide]) button[aria-pressed='true']", 'background: var(--color-text);\ncolor: var(--color-bg);')
    // (Toggles with the sliding accent pill keep it, square in the square frame.)
    rule('& .pop-seg[data-slide] .seg-pill', 'border-radius: 0;')
    // (The theme toggle's tab below one side: framed the same, over the frame's bottom edge.)
    rule(
      '& .pop-seg-tab',
      `border-width: 0 ${w}px ${w}px;\nborder-color: ${c};\nborder-radius: 0 0 ${small}px ${small}px;\nbackground: var(--color-surface);`,
    )
    // Switches: square, framed on or off, the knob framed too (as much smaller as the frame is
    // wide, so it keeps its 2px from the edge).
    rule('& .pop-switch', `border: ${w}px solid ${c};\nborder-radius: ${small}px;`)
    rule("& .pop-switch[aria-checked='false']", 'background: var(--color-surface-2);')
    rule(
      '& .pop-switch > span',
      `width: calc(1.25rem - ${2 * w}px);\nheight: calc(1.25rem - ${2 * w}px);\nborder-radius: ${Math.max(1, small - 1)}px;\nbox-shadow: 0 0 0 ${w}px ${c};`,
    )
    // (The header's mode switch, with its words: the same, its knob as wide as a word.)
    rule('& .pop-mode', `border: ${w}px solid ${c};\nborder-radius: ${small}px;`)
    rule('& .pop-mode-knob', `border-radius: ${Math.max(1, small - 1)}px;\nbox-shadow: 0 0 0 ${w}px ${c};`)
  }

  // Pictures: covers and artist pictures outlined (not the stage's or the crate's sleeves).
  if (t.pictures) {
    const p = px(t.pictures, 0, 4)
    const c = lines?.c ?? COLOUR.text
    rule('& .pop-art', `outline: ${p}px solid ${c};\noutline-offset: -1px;`)
    // (A tile with a picture or a shade laid over it would hide the part drawn inside its edge:
    // its outline is drawn outside it.)
    rule('& .pop-art:not(img, .pop-thin)', 'outline-offset: 0;')
    rule(
      '& .tile-lift > li :is(img, .aspect-square)',
      `outline: ${p}px solid ${c};\ntransition: box-shadow 180ms ease, outline-color 180ms ease;`,
    )
  }

  // Lift: hovered tiles and clickable cards move up and to the left, their shadow behind.
  if (t.lift) {
    const l = px(t.lift, 0, 8)
    rule('& .tile-lift > li:hover', `transform: translate(-${l}px, -${l}px);`)
    if (shadow) rule('& .tile-lift > li:hover :is(img, .aspect-square)', `box-shadow: ${solid(shadow.o + 2)};`)
    rule('& a.pop-card', 'transition: transform 180ms ease, box-shadow 180ms ease;')
    rule(
      '& a.pop-card:hover',
      `transform: translate(-${Math.max(0, l - 1)}px, -${Math.max(0, l - 1)}px);${shadow ? `\nbox-shadow: ${solid(shadow.o + 3)};` : ''}`,
    )
  }
  if (t.lift || t.buttons === 'solid')
    css.push(
      `@media (prefers-reduced-motion: reduce) {\n${R} :is(.tile-lift > li:hover, a.pop-card:hover, .pop-btn:hover, .pop-btn:active) {\ntransform: none;\n}\n}`,
    )

  // Headings.
  if (t.headings) {
    const weight = px(t.headings.weight, 400, 900)
    const tracking =
      typeof t.headings.tracking === 'number' && Number.isFinite(t.headings.tracking)
        ? Math.min(0.08, Math.max(-0.08, t.headings.tracking))
        : 0
    rule('& :is(h1, h2)', `font-weight: ${weight - (weight % 100)};\nletter-spacing: ${tracking.toFixed(3)}em;`)
  }

  // Colours: the theme's own for dark, light or both (the accent stays the person's).
  for (const [mode, selector] of [
    ['dark', `${R}:not([data-theme='light'])`],
    ['light', `${R}[data-theme='light']`],
  ] as const) {
    const p = t.colours?.[mode]
    if (!p) continue
    const pairs = [
      ['bg', p.bg],
      ['surface', p.surface],
      ['surface-2', p.surface_2],
      ['border', p.border],
      ['text', p.text],
      ['muted', p.muted],
    ] as const
    const body = pairs.flatMap(([name, value]) => (hex(value) ? [`--color-${name}: ${hex(value)};`] : [])).join('\n')
    if (body) css.push(`${selector} {\n${body}\n}`)
  }

  return css.join('\n')
}
