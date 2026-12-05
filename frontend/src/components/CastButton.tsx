import { pickAirPlay, useAirPlay } from '../player/airplay'
import { startCasting, stopCasting, useCast } from '../player/cast'
import { Tooltip } from './Tooltip'

const ICON = 'M2 16a5 5 0 0 1 5 5M2 12a9 9 0 0 1 9 9M2 8.5V6a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-6M2 20h.01'

/** What the one button does: Chromecast in Chrome, AirPlay in Safari. */
function useCastOrAirPlay(soundOnly: boolean) {
  const picker = () => pickAirPlay(!soundOnly)
  const cast = useCast()
  const air = useAirPlay()
  if (cast.connected)
    return {
      on: true,
      can: true,
      label: `Stop casting to ${cast.device ?? 'the TV'}`,
      tip: `Casting to ${cast.device ?? 'a TV'}: stop`,
      go: stopCasting,
    }
  if (air.connected) return { on: true, can: true, label: 'AirPlay', tip: 'Playing on AirPlay: change or stop', go: picker }
  if (air.supported)
    return {
      on: false,
      can: air.available,
      label: 'AirPlay',
      tip: air.available
        ? soundOnly
          ? 'Play the sound on an AirPlay speaker or TV'
          : 'Play it on an AirPlay speaker or TV'
        : 'No AirPlay speakers or TVs found on this network',
      go: picker,
    }
  if (cast.available)
    return {
      on: false,
      can: true,
      label: 'Cast',
      tip: 'Play it on a TV (Chromecast)',
      go: () => void startCasting().catch(() => undefined),
    }
  return {
    on: false,
    can: false,
    label: 'Cast or AirPlay',
    tip: 'Casting works in Chrome (Chromecast) and Safari (AirPlay)',
    go: () => undefined,
  }
}

/** Chromecast or AirPlay, one button: round in now playing (AirPlay the sound only there),
 * plain in the bar. */
export function CastButton({ round = false }: { round?: boolean }) {
  const c = useCastOrAirPlay(round)
  const look = round
    ? `size-10 backdrop-blur ${c.on ? 'bg-accent/20 text-accent' : 'bg-surface/50 text-muted hover:bg-surface/80 hover:text-text'}`
    : `size-9 transition-colors ${c.on ? 'text-accent hover:bg-surface-2' : 'text-muted hover:bg-surface-2 hover:text-text'}`
  return (
    <Tooltip content={c.tip}>
      <button
        type="button"
        aria-label={c.label}
        aria-pressed={c.on}
        aria-disabled={!c.can || undefined}
        onClick={() => c.can && c.go()}
        className={`flex items-center justify-center rounded-full ${look} ${c.can ? '' : 'cursor-not-allowed opacity-40'}`}
      >
        <svg
          viewBox="0 0 24 24"
          className="size-[18px]"
          fill="none"
          stroke="currentColor"
          strokeWidth={2}
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden
        >
          <path d={ICON} />
        </svg>
      </button>
    </Tooltip>
  )
}
