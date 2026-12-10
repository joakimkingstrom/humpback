import loaderUrl from '../assets/loader-swim.svg'
import {
  BRAND,
  FIN_FOOT,
  FIN_LIGHT_PATH,
  FIN_PATH,
  LOCKUP_BOX,
  LOCKUP_MARK_AT,
  MARK_BOX,
  WAVE_BACK_PATH,
  WAVE_FRONT_PATH,
  WAVE_MIDDLE_PATH,
  WORD_PATH,
} from '../brand'

/** The mark's shapes, back to front; the flipper is its own group so it can wave. */
function Shapes() {
  return (
    <>
      <g className="mark-fin" style={{ transformOrigin: FIN_FOOT }}>
        <path fill={BRAND.krill} d={FIN_PATH} />
        <path fill={BRAND.krillLight} d={FIN_LIGHT_PATH} />
      </g>
      <path fill={BRAND.sonarDeepest} d={WAVE_BACK_PATH} />
      <path fill={BRAND.sonarDeep} d={WAVE_MIDDLE_PATH} />
      <path fill={BRAND.sonar} d={WAVE_FRONT_PATH} />
    </>
  )
}

/**
 * The Humpback mark (branding/humpback): a flipper rising out of three waves, in its own
 * colours on any background. (Loading has its own, moving: `Loader`.)
 */
export function Mark({ className = 'size-6' }: { className?: string }) {
  return (
    <svg viewBox={MARK_BOX} className={className} aria-hidden>
      <Shapes />
    </svg>
  )
}

/**
 * The loading animation (branding/humpback/loaders, the swim loader): the flipper swims off,
 * turns round, swims back past where it began and settles there, over six seconds. It's a
 * picture with its animation inside, so it stands still by itself with reduced motion. Whoever
 * shows it says that something's loading (it has no name of its own).
 */
export function Loader({ className = 'size-7' }: { className?: string }) {
  return <img src={loaderUrl} alt="" draggable={false} className={className} />
}

/** Mark and word together, as the brand sets them; the word takes the text colour. As tall
 * as `size` says (a text size: the lockup is 1.9 times it). */
export function Wordmark({ size = 'text-lg' }: { size?: string }) {
  return (
    <span className={`inline-flex ${size}`}>
      <svg viewBox={LOCKUP_BOX} className="h-[1.9em] w-auto" role="img" aria-label="Humpback">
        <g transform={LOCKUP_MARK_AT}>
          <Shapes />
        </g>
        <path className="mark-word" fill="currentColor" d={WORD_PATH} />
      </svg>
    </span>
  )
}

// Fetched with the app, so the first thing that loads has it to show.
if (typeof Image !== 'undefined') new Image().src = loaderUrl
