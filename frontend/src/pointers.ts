/**
 * Play's pointers that say what a click does: the arrow with a badge, an arrow out where it
 * opens a page and a triangle where it plays. The badge is in the accent colour (and its mark
 * in the colour on it), so they're made here, as data: URLs, whenever the colours change, and
 * handed to index.css as --pointer-open and --pointer-play.
 */

const ARROW = "<path d='M3 2v17l4.4-3.9 3 6.4 2.6-1.2-2.9-6.3H16z' fill='white' stroke='#111' stroke-width='1.5' stroke-linejoin='round'/>"
const MARKS = {
  open: (on: string) => `<path d='M18.8 22.5h7M23 19.1l3.4 3.4-3.4 3.4' fill='none' stroke='${on}' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'/>`,
  play: (on: string) => `<path d='M20 18.4v8.2l6.8-4.1z' fill='${on}'/>`,
}

/** One pointer: the arrow, and a badge (bigger than the arrow's tip, to be seen at a glance). */
export function pointer(kind: 'open' | 'play', accent: string, on: string): string {
  const svg = `<svg xmlns='http://www.w3.org/2000/svg' width='32' height='32' viewBox='0 0 32 32'>${ARROW}<circle cx='22.5' cy='22.5' r='8.3' fill='${accent}' stroke='white' stroke-width='1.5'/>${MARKS[kind](on)}</svg>`
  return `url("data:image/svg+xml,${encodeURIComponent(svg)}") 3 2, pointer`
}

/** A CSS colour as the page has it now (rgb(), whatever it was written as). */
function resolved(variable: string): string {
  const probe = document.createElement('span')
  probe.style.color = `var(${variable})`
  probe.style.display = 'none'
  document.body.append(probe)
  const colour = getComputedStyle(probe).color
  probe.remove()
  return colour
}

/** Make the pointers in the colours the page has now. */
export function applyPointers() {
  const accent = resolved('--color-accent')
  const on = resolved('--color-on-accent')
  const root = document.documentElement.style
  root.setProperty('--pointer-open', pointer('open', accent, on))
  root.setProperty('--pointer-play', pointer('play', accent, on))
}
