/** Turns the wheel's events into albums to move: one swipe is one album, however long it goes
 * on, and swipes in quick succession build up speed.
 *
 * A trackpad doesn't send "a swipe", but a stream of events: the finger's own, then a long
 * tail of momentum events falling off to nothing. A swipe (with its tail) is told from the
 * next one by a pause in the events, or the events growing again after they'd been falling (a
 * new flick during the old one's tail), or a change of direction. A mouse wheel sends one
 * event a notch, each its own swipe. */

/** The numbers are the ones chosen in docs/mockups/album-browser.html ("Tune the look"). */
export const WHEEL = {
  /** A pause this long (ms) between events ends a swipe. */
  quiet: 70,
  /** A swipe starting within this long (ms) of the last one's end carries on its run. */
  chain: 200,
  /** Events growing by this much again after falling are a new swipe: this times the last
   * event's size, plus `growMin` (pixels). */
  growRatio: 1.5,
  growMin: 9,
  /** Albums each swipe in a run moves on top of the first: 0 is always one, 1 one more each. */
  accel: 0.5,
  /** The most albums one swipe moves. */
  maxSteps: 8,
} as const

export type WheelConfig = { -readonly [K in keyof typeof WHEEL]: number }

export type WheelInput = {
  /** The distance along the way it's moving (its sign is the direction). */
  delta: number
  /** `WheelEvent.deltaMode`: 0 pixels, 1 lines, 2 pages. */
  mode: number
  /** When, in ms. */
  time: number
}

const LINE = 40
const PAGE = 800

/** A mouse wheel's notch (100, 200… pixels in Chrome and Safari; lines in Firefox) isn't part
 * of a stream of events falling away (a trackpad's round number in its tail isn't one). */
function isNotch(pixels: number, mode: number, falling: boolean): boolean {
  return mode !== 0 || (!falling && pixels >= 100 && pixels % 100 === 0)
}

/** Feed it each wheel event; it answers with the albums to move now (negative: back; 0: none,
 * the event belongs to a swipe already counted). */
export function wheelGesture(config: WheelConfig = { ...WHEEL }): (input: WheelInput) => number {
  let lastTime = Number.NEGATIVE_INFINITY
  let lastSize = 0
  let lastSign = 0
  let falling = false
  let run = 0
  return ({ delta, mode, time }) => {
    const sign = Math.sign(delta)
    if (!sign) return 0
    const size = Math.abs(delta) * (mode === 1 ? LINE : mode === 2 ? PAGE : 1)
    const gap = time - lastTime
    const starts =
      gap > config.quiet ||
      sign !== lastSign ||
      isNotch(size, mode, falling && size < lastSize) ||
      (falling && size > lastSize * config.growRatio + config.growMin)
    if (starts) {
      // A run goes on while the swipes come close together, the same way.
      run = sign === lastSign && gap <= config.chain ? run + 1 : 1
      falling = false
    } else if (size < lastSize) falling = true
    lastTime = time
    lastSize = size
    lastSign = sign
    if (!starts) return 0
    return sign * Math.min(config.maxSteps, 1 + Math.floor((run - 1) * config.accel))
  }
}
