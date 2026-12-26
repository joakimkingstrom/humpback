/** The accent colour, brighter: mixed with a white that has no hue or strength of its own, so
 * the accent's are kept. (Here, not in the stylesheet: the build would write that white as
 * #fff, which has none of either, and the line would come out pale.) */
const COLOUR = 'color-mix(in hsl, var(--color-accent) var(--accent-share), hsl(none none 100%))'

/** The line through the middle of now playing's curve, over the plain curve and the sound
 * curve's bars alike: half a pixel thick, in the accent colour, and pressed
 * in: a shadow along its top edge, and light along the lower one. In an SVG of its own, as
 * the curve's is stretched to fit. */
export function CurveLine() {
  return (
    <svg data-testid="curve-line" className="pointer-events-none absolute inset-0 h-full w-full" opacity={0.84} aria-hidden>
      <rect width="100%" height={0.5} y="50%" transform="translate(0 -0.75)" fill="#000" fillOpacity={0.275} />
      <rect width="100%" height={0.5} y="50%" transform="translate(0 -0.25)" className="curve-line" style={{ fill: COLOUR }} />
      <rect width="100%" height={0.5} y="50%" transform="translate(0 0.25)" fill="#fff" fillOpacity={0.3} />
    </svg>
  )
}
