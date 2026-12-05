/**
 * Play's pointer where a click plays: just a play icon (no arrow), a round badge in the
 * accent colour with a triangle in the colour on it, clicking at its middle. It's made here,
 * as a data: URL, whenever the colours change, and handed to index.css as --pointer-play.
 * (Where a click opens a page, it's the browser's own hand.)
 */

/** The play pointer, in these colours. */
export function playPointer(accent: string, on: string): string {
  const svg = `<svg xmlns='http://www.w3.org/2000/svg' width='30' height='30' viewBox='0 0 30 30'><circle cx='15' cy='15' r='12.5' fill='${accent}' stroke='white' stroke-width='1.6'/><path d='M12 9.6v10.8l9-5.4z' fill='${on}'/></svg>`
  return `url("data:image/svg+xml,${encodeURIComponent(svg)}") 15 15, pointer`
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

/** Make the play pointer in the colours the page has now. */
export function applyPointers() {
  document.documentElement.style.setProperty('--pointer-play', playPointer(resolved('--color-accent'), resolved('--color-on-accent')))
}
