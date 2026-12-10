import { PlexOnly } from './PlexOnly'
import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useLayoutEffect, useRef, useState, type RefObject } from 'react'
import { createPortal } from 'react-dom'
import { radioKeys, updateStation, useRadioStations, type GuestDj, type StationSpec } from '../api/radio'
import { sameDials, sameOwnDials, turnedOwnDials, useDials, useOwnDials } from '../dials'
import { setGuestDj, tuneStation, usePlayer } from '../player/engine'
import { DJ_ABOUT, DJ_NAMES, GUEST_BRIDGE_ABOUT, GUEST_DJS, PLEX_DJS } from '../player/stations'
import { Dial } from './DjDials'
import { HowMuch, instrumentOf } from './InstrumentPick'
import { Tooltip } from './Tooltip'
import { Button } from './ui'

type Dials = StationSpec['dials']

/**
 * The DJ button (the bar and now playing). While one of your stations plays: the station's
 * dials, turned while it plays (the tracks it picked further ahead go and new ones come,
 * leaning the new way; "Save to the station" keeps them). While anything else plays: the DJ on
 * it (Humpback's bridge, or one of the Plex DJs), as Plexamp has them.
 */
export function DjButton({ big = false }: { big?: boolean }) {
  const player = usePlayer()
  const [open, setOpen] = useState(false)
  const button = useRef<HTMLButtonElement>(null)
  const st = player.station
  if (player.serverId === null) return null
  const on = Boolean(st || player.guestDj)
  const tip = st ? `DJ: ${DJ_NAMES[st.spec.dj]} · turn the dials` : `DJ: ${player.guestDj ? DJ_NAMES[player.guestDj] : 'none'}`
  return (
    <>
      <Tooltip content={tip}>
        <button
          ref={button}
          type="button"
          aria-label={st ? "The station's dials" : 'DJ'}
          aria-expanded={open}
          onClick={() => setOpen((o) => !o)}
          className={`relative flex items-center justify-center rounded-full transition-colors hover:bg-surface-2 ${open || (on && !st) ? 'text-accent' : 'text-muted hover:text-text'} ${big ? 'size-11' : 'size-9'}`}
        >
          <svg
            viewBox="0 0 24 24"
            className={big ? 'size-5' : 'size-[18px]'}
            fill="none"
            stroke="currentColor"
            strokeWidth={2}
            strokeLinecap="round"
            aria-hidden
          >
            <circle cx="12" cy="12" r="9" />
            <circle cx="12" cy="12" r="3" />
            <path d="M12 3v3" />
          </svg>
        </button>
      </Tooltip>
      {open && st && <Tuner key={st.startedAt} serverId={player.serverId} anchor={button} onClose={() => setOpen(false)} />}
      {open && !st && <DjMenu anchor={button} onClose={() => setOpen(false)} />}
    </>
  )
}

/** A popover's box: beside its button (above it on the bar), on screen; closed by a click away
 * or Escape. */
function usePopover(anchor: RefObject<HTMLButtonElement | null>, onClose: () => void) {
  const box = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    const el = box.current
    const at = anchor.current?.getBoundingClientRect()
    if (!el || !at) return
    const { width, height } = el.getBoundingClientRect()
    el.style.left = `${Math.max(8, Math.min(at.left + at.width / 2 - width / 2, window.innerWidth - width - 8))}px`
    el.style.top = `${at.top > window.innerHeight / 2 ? at.top - height - 10 : at.bottom + 10}px`
    el.style.visibility = 'visible'
  }, [box, anchor])
  useEffect(() => {
    const away = (e: PointerEvent) => !box.current?.contains(e.target as Node) && !anchor.current?.contains(e.target as Node) && onClose()
    const key = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return
      e.stopPropagation()
      onClose()
    }
    document.addEventListener('pointerdown', away)
    document.addEventListener('keydown', key, true)
    return () => {
      document.removeEventListener('pointerdown', away)
      document.removeEventListener('keydown', key, true)
    }
  }, [box, anchor, onClose])
  return box
}

/** The DJ on what's playing: none, Humpback's bridge, or one of the Plex DJs. */
function DjMenu({ anchor, onClose }: { anchor: RefObject<HTMLButtonElement | null>; onClose: () => void }) {
  const player = usePlayer()
  const box = usePopover(anchor, onClose)
  const item = (dj: GuestDj | null) => {
    const on = player.guestDj === dj
    return (
      <button
        key={dj ?? 'none'}
        type="button"
        role="menuitemradio"
        aria-checked={on}
        onClick={() => {
          void setGuestDj(dj)
          onClose()
        }}
        className={`flex w-full items-start gap-2.5 rounded-lg px-2.5 py-1.5 text-left hover:bg-surface-2 ${on ? 'text-accent' : ''}`}
      >
        <span className={`mt-1.5 size-2 shrink-0 rounded-full ${on ? 'bg-accent' : 'bg-border'}`} aria-hidden />
        <span className="min-w-0">
          <span className="block text-sm font-medium">{dj ? DJ_NAMES[dj] : 'No DJ'}</span>
          <span className="block text-xs text-muted">
            {dj === 'bridge' ? GUEST_BRIDGE_ABOUT : dj ? DJ_ABOUT[dj] : 'Just what you put on, as it is.'}
          </span>
        </span>
      </button>
    )
  }
  return createPortal(
    <div
      ref={box}
      role="menu"
      aria-label="DJ"
      style={{ position: 'fixed', left: 0, top: 0, visibility: 'hidden' }}
      className="z-50 max-h-[70vh] w-[340px] overflow-y-auto rounded-xl border border-border bg-surface p-2 text-text shadow-2xl"
    >
      <p className="px-2.5 pb-1 pt-1 text-xs text-muted">Plays along with what’s playing: its tracks go in after yours as they start.</p>
      {item(null)}
      <p className="px-2.5 pb-0.5 pt-2.5 text-[11px] font-semibold uppercase tracking-wider text-muted">Humpback’s DJs</p>
      {GUEST_DJS.filter((dj) => !PLEX_DJS.includes(dj)).map(item)}
      <PlexOnly>
        <p className="px-2.5 pb-0.5 pt-2.5 text-[11px] font-semibold uppercase tracking-wider text-muted">Plex DJs</p>
        {PLEX_DJS.map(item)}
      </PlexOnly>
    </div>,
    document.body,
  )
}

function Tuner({ serverId, anchor, onClose }: { serverId: number; anchor: RefObject<HTMLButtonElement | null>; onClose: () => void }) {
  const player = usePlayer()
  const st = player.station!
  const qc = useQueryClient()
  const saved = useRadioStations(serverId).data?.find((s) => s.id === st.id)
  const [dials, setDials] = useState<Dials>(st.spec.dials)
  const [own, setOwn] = useState<Record<string, number>>(st.spec.own_dials ?? {})
  const [instrument, setInstrument] = useState(() => instrumentOf(st.spec.instrument))
  const [saving, setSaving] = useState(false)
  const box = usePopover(anchor, onClose)

  // Turned: the station follows once the dial stops moving.
  useEffect(() => {
    const same = sameDials(dials, st.spec.dials) && sameOwnDials(own, st.spec.own_dials)
    if (same && (st.spec.instrument?.much ?? 1) === (instrument?.much ?? 1)) return
    const t = setTimeout(() => void tuneStation({ dials, own_dials: turnedOwnDials(own), instrument }), 500)
    return () => clearTimeout(t)
  }, [dials, own, instrument, st.spec.dials, st.spec.own_dials, st.spec.instrument])

  const sameMuch = (saved?.instrument?.much ?? 1) === (instrument?.much ?? 1)
  const changed = saved && !(sameDials(saved.dials, dials) && sameOwnDials(saved.own_dials, own) && sameMuch)
  const shown = useDials(serverId, dials).dials
  const ownDials = useOwnDials(serverId)
  return createPortal(
    <div
      ref={box}
      role="dialog"
      aria-label="The station's dials"
      style={{ position: 'fixed', left: 0, top: 0, visibility: 'hidden' }}
      className="z-50 w-[360px] space-y-4 rounded-xl border border-border bg-surface p-4 text-text shadow-2xl"
    >
      <div>
        <h4 className="font-semibold">{st.name}</h4>
        <p className="text-xs text-muted">DJ: {DJ_NAMES[st.spec.dj]}. Turn a dial and the tracks ahead change (the next one stays).</p>
      </div>
      {shown.map((x) => (
        <Dial
          key={x.name}
          label={x.label}
          positions={x.positions}
          value={dials[x.name] ?? 0}
          disabled={st.spec.dj === 'arc' && x.name === 'energy'}
          onChange={(v) => setDials({ ...dials, [x.name]: v })}
        />
      ))}
      {ownDials.map((x) => (
        <Dial
          key={x.slug}
          label={x.label}
          positions={x.positions}
          value={own[x.slug] ?? 0}
          disabled={false}
          onChange={(v) => setOwn({ ...own, [x.slug]: v })}
        />
      ))}
      {st.spec.dj === 'arc' && <p className="text-xs text-muted">The energy arc turns the Energy dial.</p>}
      {instrument && (
        <div className="space-y-1">
          <p className="text-sm font-medium">How much {instrument.name}</p>
          <HowMuch value={instrument} onChange={setInstrument} />
        </div>
      )}
      {saved && (
        <div className="flex items-center justify-end gap-2">
          {changed && (
            <Button
              variant="ghost"
              size="sm"
              onClick={() => {
                setDials(saved.dials)
                setOwn(saved.own_dials ?? {})
                setInstrument(instrumentOf(saved.instrument))
              }}
            >
              Back to the station's
            </Button>
          )}
          <Button
            size="sm"
            disabled={!changed}
            busy={saving}
            onClick={async () => {
              setSaving(true)
              try {
                await updateStation(serverId, saved.id, { ...saved, dials, own_dials: turnedOwnDials(own), instrument })
                await qc.invalidateQueries({ queryKey: radioKeys.stations(serverId) })
              } finally {
                setSaving(false)
              }
            }}
          >
            Save to the station
          </Button>
        </div>
      )}
    </div>,
    document.body,
  )
}
