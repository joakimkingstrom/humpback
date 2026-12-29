import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { pickAirPlay, useAirPlay } from '../player/airplay'
import { AIRPLAY, castTarget, castTo, hasAirPlay, lookForDevices, pickAppAirPlay, startCasting, stopCasting, useCast } from '../player/cast'
import { nativeBridge, type CastTarget } from '../player/native'
import { usePopover } from './popover'
import { Tooltip } from './Tooltip'
import { roundButton } from './looks'

const ICON = 'M2 16a5 5 0 0 1 5 5M2 12a9 9 0 0 1 9 9M2 8.5V6a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-6M2 20h.01'

/** What the one button does: Chromecast in Chrome and the desktop app (there from a list of our
 * own), AirPlay in Safari. */
function useCastOrAirPlay(soundOnly: boolean, list: () => void) {
  const picker = () => pickAirPlay(!soundOnly)
  const cast = useCast()
  const air = useAirPlay()
  const airToo = hasAirPlay()
  if (cast.lists)
    return {
      on: cast.connected,
      can: true,
      label: cast.connected ? `Playing on ${cast.device ?? 'the TV'}` : airToo ? 'Cast or AirPlay' : 'Cast',
      tip: cast.connected
        ? `Playing on ${cast.device ?? 'a TV'}: change or stop`
        : `Play on a TV or speaker (${airToo ? 'Chromecast or AirPlay' : 'Chromecast'})`,
      go: list,
    }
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
          : 'Play on an AirPlay speaker or TV'
        : 'No AirPlay speakers or TVs found on this network',
      go: picker,
    }
  if (cast.available)
    return {
      on: false,
      can: true,
      label: 'Cast',
      tip: 'Play on a TV (Chromecast)',
      go: () => void startCasting().catch(() => undefined),
    }
  return {
    on: false,
    can: false,
    label: 'Cast or AirPlay',
    tip: 'Casting works in Chrome and the desktop app (Chromecast), and in Safari (AirPlay)',
    go: () => undefined,
  }
}

/** Chromecast or AirPlay, one button: round in now playing (AirPlay the sound only there),
 * plain in the bar. */
export function CastButton({ round = false }: { round?: boolean }) {
  const [open, setOpen] = useState(false)
  const button = useRef<HTMLButtonElement>(null)
  const { lists } = useCast()
  const c = useCastOrAirPlay(round, () => setOpen((o) => !o))
  const look = round
    ? `${roundButton} ${c.on ? 'bg-accent/20 text-accent' : 'bg-surface/50 text-muted'}`
    : `flex size-9 items-center justify-center rounded-full transition-colors ${c.on ? 'text-accent hover:bg-surface-2' : 'text-muted hover:bg-surface-2 hover:text-text'}`
  return (
    <>
      <Tooltip content={c.tip}>
        <button
          ref={button}
          type="button"
          aria-label={c.label}
          aria-pressed={lists ? undefined : c.on}
          aria-expanded={lists ? open : undefined}
          aria-disabled={!c.can || undefined}
          onClick={() => c.can && c.go()}
          className={`${look} ${c.can ? '' : 'cursor-not-allowed opacity-40'}`}
        >
          <CastIcon />
        </button>
      </Tooltip>
      {open && <DeviceList anchor={button} onClose={() => setOpen(false)} />}
    </>
  )
}

function CastIcon({ className = 'size-[18px]' }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 24 24"
      className={className}
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden
    >
      <path d={ICON} />
    </svg>
  )
}

/** How long to look before saying there are none (it goes on looking). */
const NONE_AFTER = 5000

const FAILED = { silent: 'It didn’t answer. Try again.', unproven: 'It couldn’t prove it’s a Chromecast.' }

/** The desktop app's list of Chromecasts: found while it's open, the one in use ticked. */
function DeviceList({ anchor, onClose }: { anchor: React.RefObject<HTMLButtonElement | null>; onClose: () => void }) {
  const box = usePopover(anchor, onClose)
  const { connected, device } = useCast()
  const [found, setFound] = useState<CastTarget[]>([])
  const [none, setNone] = useState(false)
  // (What's asked for: being connected to, or didn't answer.)
  const [asked, setAsked] = useState<{ id: string; failed: false | 'silent' | 'unproven' } | null>(null)
  useEffect(() => {
    const stop = lookForDevices(setFound)
    const timer = window.setTimeout(() => setNone(true), NONE_AFTER)
    return () => {
      stop()
      window.clearTimeout(timer)
    }
  }, [])
  const [airFailed, setAirFailed] = useState(false)
  const using = connected ? castTarget() : null
  const air = using === AIRPLAY
  // (The one in use is listed before it's found again.)
  const devices =
    using && !air && !found.some((d) => d.id === using) ? [{ id: using, name: device ?? '', model: null, screen: true }, ...found] : found
  const choose = async (id: string) => {
    if (id === using) return onClose()
    setAsked({ id, failed: false })
    const worked = await castTo(id)
    if (worked === true) onClose()
    else setAsked({ id, failed: worked || 'silent' })
  }
  const connecting = asked !== null && !asked.failed
  return createPortal(
    <div
      ref={box}
      role="menu"
      aria-label={hasAirPlay() ? 'Cast or AirPlay' : 'Cast to'}
      style={{ position: 'fixed', left: 0, top: 0, visibility: 'hidden' }}
      className="z-50 max-h-[70vh] w-[300px] overflow-y-auto rounded-xl border border-border glass bg-surface p-2 text-text shadow-2xl"
    >
      <p className="px-2 pb-1 pt-1 text-xs font-semibold uppercase tracking-wide text-muted">
        {hasAirPlay() ? 'Cast or AirPlay' : 'Cast to'}
      </p>
      {hasAirPlay() && (
        <DeviceRow
          icon={<AirPlayIcon />}
          name={air ? (device ?? 'AirPlay') : 'AirPlay'}
          line={airFailed ? 'AirPlay couldn’t be opened.' : air ? 'AirPlay: choose another, or this Mac' : 'Choose a speaker or TV'}
          on={air}
          disabled={connecting}
          onClick={() => {
            const at = anchor.current?.getBoundingClientRect()
            if (at) void pickAppAirPlay(at).then((shown) => (shown ? onClose() : setAirFailed(true)))
          }}
        />
      )}
      {devices.map((d) => {
        const on = d.id === using
        const line = asked?.id === d.id ? (asked.failed ? FAILED[asked.failed] : 'Connecting…') : on ? 'Casting' : d.model
        return (
          <DeviceRow
            key={d.id}
            icon={<CastIcon className="size-5 shrink-0" />}
            name={d.name}
            line={line}
            on={on}
            disabled={connecting}
            onClick={() => void choose(d.id)}
          />
        )
      })}
      {!devices.length && (
        <p className="px-2 py-2 text-sm text-muted" role="status">
          {none
            ? `No Chromecasts found on this network.${
                nativeBridge()?.platform === 'darwin'
                  ? ' If yours should be here, check that Humpback is on in System Settings → Privacy & Security → Local Network.'
                  : ''
              }`
            : 'Looking for Chromecasts…'}
        </p>
      )}
      {connected && (
        <button
          type="button"
          role="menuitem"
          onClick={() => {
            stopCasting()
            onClose()
          }}
          className="mt-1 w-full rounded-lg px-2 py-2 text-left text-sm font-semibold hover:bg-surface-2"
        >
          {air ? 'Stop AirPlay' : 'Stop casting'}
        </button>
      )}
    </div>,
    document.body,
  )
}

function AirPlayIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      className="size-5 shrink-0"
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden
    >
      <path d="M5 17H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2h-1M12 15l5 6H7z" />
    </svg>
  )
}

/** One in the list: its name, a line about it, and a tick when it's in use. */
function DeviceRow({
  icon,
  name,
  line,
  on,
  disabled,
  onClick,
}: {
  icon: React.ReactNode
  name: string
  line: string | null
  on: boolean
  disabled: boolean
  onClick: () => void
}) {
  return (
    <button
      type="button"
      role="menuitemradio"
      aria-checked={on}
      disabled={disabled}
      onClick={onClick}
      className={`flex w-full min-w-0 items-center gap-3 rounded-lg px-2 py-2 text-left hover:bg-surface-2 ${on ? 'text-accent' : 'text-text'}`}
    >
      {icon}
      <span className="min-w-0 flex-1">
        <span className="block truncate text-sm font-semibold">{name}</span>
        {line && <span className="block truncate text-xs text-muted">{line}</span>}
      </span>
      {on && (
        <svg viewBox="0 0 24 24" className="size-4 shrink-0" fill="none" stroke="currentColor" strokeWidth={2.5} aria-hidden>
          <path d="M5 12l5 5L20 7" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      )}
    </button>
  )
}
