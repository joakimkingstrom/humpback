import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode, type RefObject } from 'react'
import { createPortal } from 'react-dom'
import { radioKeys, updateStation, useRadioStations, type StationSpec } from '../api/radio'
import { sameDials, sameOwnDials, turnedOwnDials, useDials, useOwnDials, useTunerHidden } from '../dials'
import { setGuestDj, tuneStation, usePlayer } from '../player/engine'
import { useActiveLibrary } from '../api/library'
import { useAnalysed } from '../api/sonic'
import { DJ_ABOUT, DJ_NAMES, GUEST_DJ_ABOUT, GUEST_DJ_NAMES, GUEST_DJS, guestDjOf, NO_ANALYSIS_ABOUT, stationDjs } from '../player/stations'
import { DjLogo, RadioLogo } from './DjLogo'
import { Dial } from './DjDials'
import { HowMuch, instrumentOf } from './InstrumentPick'
import { Tooltip } from './Tooltip'
import { Button } from './ui'

type Dials = StationSpec['dials']

/**
 * The DJ button (the bar and now playing). While one of your stations plays: its DJ, any of
 * them, and the station's dials, changed while it plays (the tracks it picked further ahead go and new ones come,
 * leaning the new way; "Save to the station" keeps them). While anything else plays: the DJ on
 * it (one of GUEST_DJS, or none). The DJ's logo on the button, a station's DJ's too (a station
 * with no DJ: a radio; the energy arc, and nothing on what's playing: the dial).
 */
export function DjButton({ big = false }: { big?: boolean }) {
  const player = usePlayer()
  const [open, setOpen] = useState(false)
  const button = useRef<HTMLButtonElement>(null)
  const st = player.station
  const analysed = useAnalysed(player.libraryId)
  if (player.libraryId === null) return null
  // (A station's DJ, or the one on what's playing; the Roadie's logo whichever plays it. Without
  // the sound analysis, none plays: the button's plain, its choice kept.)
  const logo = !analysed ? null : st ? guestDjOf(st.spec.dj) : player.guestDj
  const radio = st !== null && (!analysed || st.spec.dj === 'none')
  const tip = !analysed
    ? 'DJ: none until the sound analysis is available'
    : st
      ? `DJ: ${DJ_NAMES[st.spec.dj]} · change it or turn the dials`
      : `DJ: ${player.guestDj ? GUEST_DJ_NAMES[player.guestDj] : 'none'}`
  return (
    <>
      <Tooltip content={tip}>
        <button
          ref={button}
          type="button"
          aria-label={st ? 'The station’s DJ and dials' : 'DJ'}
          aria-expanded={open}
          onClick={() => setOpen((o) => !o)}
          className={`relative flex items-center justify-center rounded-full transition-colors hover:bg-surface-2 ${open || logo || radio ? 'text-accent' : 'text-muted hover:text-text'} ${big ? 'size-11' : 'size-9'}`}
        >
          {logo ? (
            <DjLogo dj={logo} className={big ? 'size-7 text-text' : 'size-6 text-text'} />
          ) : radio ? (
            <RadioLogo className={big ? 'size-5 text-text' : 'size-[18px] text-text'} />
          ) : (
            <DialIcon className={big ? 'size-5' : 'size-[18px]'} />
          )}
        </button>
      </Tooltip>
      {open && st && <Tuner key={st.startedAt} libraryId={player.libraryId} anchor={button} onClose={() => setOpen(false)} />}
      {open && !st && <DjMenu anchor={button} onClose={() => setOpen(false)} />}
    </>
  )
}

/** A popover's box: beside its button (above it on the bar), on screen and no taller than the
 * room there (it scrolls past that); closed by a click away or Escape. Placed again whenever
 * its size changes: the first time it opens, the dials and the station come in after it's
 * shown, and it would grow off the screen. */
function usePopover(anchor: RefObject<HTMLButtonElement | null>, onClose: () => void) {
  const box = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    const el = box.current
    if (!el) return
    const place = () => {
      const at = anchor.current?.getBoundingClientRect()
      if (!at) return
      const above = at.top > window.innerHeight / 2
      el.style.maxHeight = `${Math.max(120, above ? at.top - 18 : window.innerHeight - at.bottom - 18)}px`
      const { width, height } = el.getBoundingClientRect()
      el.style.left = `${Math.max(8, Math.min(at.left + at.width / 2 - width / 2, window.innerWidth - width - 8))}px`
      el.style.top = `${above ? at.top - height - 10 : at.bottom + 10}px`
      el.style.visibility = 'visible'
    }
    place()
    const watch = typeof ResizeObserver === 'function' ? new ResizeObserver(place) : null
    watch?.observe(el)
    window.addEventListener('resize', place)
    return () => {
      watch?.disconnect()
      window.removeEventListener('resize', place)
    }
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

/** The dial: nothing on what's playing, or the energy arc (which has no logo). */
function DialIcon({ className }: { className: string }) {
  return (
    <svg viewBox="0 0 24 24" className={className} fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" aria-hidden>
      <circle cx="12" cy="12" r="9" />
      <circle cx="12" cy="12" r="3" />
      <path d="M12 3v3" />
    </svg>
  )
}

/** A station's DJ's logo: a guest DJ's own, a radio for none, the dial for the energy arc. */
function StationDjLogo({ dj, className }: { dj: StationSpec['dj']; className: string }) {
  const guest = guestDjOf(dj)
  if (guest) return <DjLogo dj={guest} className={className} />
  if (dj === 'none') return <RadioLogo className={className} />
  return (
    <span className={`flex shrink-0 items-center justify-center text-muted ${className}`}>
      <DialIcon className="size-5" />
    </span>
  )
}

type DjChoice = { key: string; logo: ReactNode; name: string; about: string }

/** The DJs to choose from, each with its logo and what it does (the one on now marked). */
function DjList({
  intro,
  choices,
  current,
  disabled,
  onPick,
}: {
  intro: string
  choices: DjChoice[]
  current: string
  disabled: boolean
  onPick: (key: string) => void
}) {
  return (
    <>
      <p className="px-2.5 pb-1 pt-1 text-xs text-muted">{intro}</p>
      {choices.map((c) => {
        const on = c.key === current
        return (
          <button
            key={c.key}
            type="button"
            role="menuitemradio"
            aria-checked={on}
            disabled={disabled}
            onClick={() => onPick(c.key)}
            className={`flex w-full items-center gap-3 rounded-lg px-2.5 py-1.5 text-left [--dj-bg:var(--color-surface)] enabled:hover:bg-surface-2 enabled:hover:[--dj-bg:var(--color-surface-2)] disabled:cursor-not-allowed disabled:opacity-50 ${on ? 'bg-surface-2 [--dj-bg:var(--color-surface-2)]' : ''}`}
          >
            {c.logo}
            <span className="min-w-0 flex-1">
              <span className={`block text-sm font-medium ${on ? 'text-accent' : ''}`}>{c.name}</span>
              <span className="block text-xs text-muted">{c.about}</span>
            </span>
          </button>
        )
      })}
    </>
  )
}

/** The DJ on what's playing: none, or one of GUEST_DJS (the Plus One only while friends'
 * libraries are shown). */
function DjMenu({ anchor, onClose }: { anchor: RefObject<HTMLButtonElement | null>; onClose: () => void }) {
  const player = usePlayer()
  const box = usePopover(anchor, onClose)
  const friends = useActiveLibrary().active?.shared === 'all'
  // (Without the sound analysis the DJs can't be chosen; the one chosen stays, for later.)
  const analysed = useAnalysed(player.libraryId)
  const choices: DjChoice[] = [
    {
      key: 'none',
      logo: (
        <span className="flex size-8 shrink-0 items-center justify-center text-muted" aria-hidden>
          –
        </span>
      ),
      name: 'No DJ',
      about: 'Just what you put on, as it is.',
    },
    ...GUEST_DJS.filter((dj) => dj !== 'friends' || friends || player.guestDj === dj).map((dj) => ({
      key: dj,
      logo: <DjLogo dj={dj} className="size-8" />,
      name: GUEST_DJ_NAMES[dj],
      about: GUEST_DJ_ABOUT[dj],
    })),
  ]
  return createPortal(
    <div
      ref={box}
      role="menu"
      aria-label="DJ"
      style={{ position: 'fixed', left: 0, top: 0, visibility: 'hidden' }}
      className="z-50 max-h-[70vh] w-[360px] overflow-y-auto rounded-xl border border-border glass bg-surface p-2 text-text shadow-2xl"
    >
      <DjList
        intro={analysed ? 'Plays along with what’s playing: its tracks go in after yours as they start.' : NO_ANALYSIS_ABOUT}
        choices={choices}
        current={player.guestDj ?? 'none'}
        disabled={!analysed}
        onPick={(key) => {
          void setGuestDj(guestDjOf(key))
          onClose()
        }}
      />
    </div>,
    document.body,
  )
}

function Tuner({ libraryId, anchor, onClose }: { libraryId: number; anchor: RefObject<HTMLButtonElement | null>; onClose: () => void }) {
  const player = usePlayer()
  const st = player.station!
  const qc = useQueryClient()
  const saved = useRadioStations(libraryId).data?.find((s) => s.id === st.id)
  const [dials, setDials] = useState<Dials>(st.spec.dials)
  const [own, setOwn] = useState<Record<string, number>>(st.spec.own_dials ?? {})
  const [instrument, setInstrument] = useState(() => instrumentOf(st.spec.instrument))
  const [saving, setSaving] = useState(false)
  // Choosing the DJ: the panel shows them all (as the DJ menu does), then the dials again.
  const [picking, setPicking] = useState(false)
  // Dials left off the DJ button still show here when turned (as they were on opening, so one
  // turned back doesn't go from under the pointer).
  const [turned] = useState(
    () =>
      new Set(
        [...Object.entries(st.spec.dials).filter(([, v]) => v), ...Object.entries(st.spec.own_dials ?? {}).filter(([, v]) => v)].map(
          ([k]) => k,
        ),
      ),
  )
  const box = usePopover(anchor, onClose)
  const friends = useActiveLibrary().active?.shared === 'all'
  // Without the sound analysis: the DJ and the sound dials greyed out (the station plays
  // without them; what they're set to is kept).
  const analysed = useAnalysed(libraryId)

  // Turned: the station follows once the dial stops moving.
  useEffect(() => {
    const same = sameDials(dials, st.spec.dials) && sameOwnDials(own, st.spec.own_dials)
    if (same && (st.spec.instrument?.much ?? 1) === (instrument?.much ?? 1)) return
    const t = setTimeout(() => void tuneStation({ dials, own_dials: turnedOwnDials(own), instrument }), 500)
    return () => clearTimeout(t)
  }, [dials, own, instrument, st.spec.dials, st.spec.own_dials, st.spec.instrument])

  const sameMuch = (saved?.instrument?.much ?? 1) === (instrument?.much ?? 1)
  const changed = saved && !(sameDials(saved.dials, dials) && sameOwnDials(saved.own_dials, own) && sameMuch && saved.dj === st.spec.dj)
  const hidden = useTunerHidden(libraryId)
  const shown = useDials(libraryId, dials).dials.filter((x) => !hidden.includes(x.name) || turned.has(x.name))
  const ownDials = useOwnDials(libraryId).filter((x) => !hidden.includes(x.slug) || turned.has(x.slug))
  if (picking)
    return createPortal(
      <div
        ref={box}
        role="menu"
        aria-label="The station’s DJ"
        style={{ position: 'fixed', left: 0, top: 0, visibility: 'hidden' }}
        className="z-50 w-[360px] overflow-y-auto rounded-xl border border-border glass bg-surface p-2 text-text shadow-2xl"
      >
        <DjList
          intro={`The DJ on ${st.name}: the tracks ahead change (the next one stays).`}
          choices={stationDjs(friends, st.spec.dj).map((dj) => ({
            key: dj,
            logo: <StationDjLogo dj={dj} className="size-8" />,
            name: DJ_NAMES[dj],
            about: DJ_ABOUT[dj],
          }))}
          current={st.spec.dj}
          disabled={!analysed}
          onPick={(dj) => {
            if (dj !== st.spec.dj) void tuneStation({ dj: dj as StationSpec['dj'] })
            setPicking(false)
          }}
        />
      </div>,
      document.body,
    )
  return createPortal(
    <div
      ref={box}
      role="dialog"
      aria-label="The station’s DJ and dials"
      style={{ position: 'fixed', left: 0, top: 0, visibility: 'hidden' }}
      className="z-50 w-[360px] space-y-4 overflow-y-auto rounded-xl border border-border glass bg-surface p-4 text-text shadow-2xl"
    >
      <div>
        <h4 className="font-semibold">{st.name}</h4>
        <p className="text-xs text-muted">Change the DJ or turn a dial, and the tracks ahead change (the next one stays).</p>
      </div>
      {!analysed && <p className="rounded-lg bg-surface-2 px-3 py-2 text-xs text-muted">{NO_ANALYSIS_ABOUT}</p>}
      <div className="flex items-center gap-3">
        <Tooltip content="Change the DJ">
          <button
            type="button"
            aria-label={`DJ: ${DJ_NAMES[st.spec.dj]}. Change the DJ`}
            aria-haspopup="menu"
            disabled={!analysed}
            onClick={() => setPicking(true)}
            className="flex size-12 shrink-0 items-center justify-center rounded-xl border border-border bg-surface-2 text-text [--dj-bg:var(--color-surface-2)] enabled:hover:border-accent disabled:cursor-not-allowed disabled:opacity-50"
          >
            <StationDjLogo dj={st.spec.dj} className="size-8" />
          </button>
        </Tooltip>
        <div className="min-w-0">
          <p className="text-sm font-medium">{DJ_NAMES[st.spec.dj]}</p>
          <p className="text-xs text-muted">{DJ_ABOUT[st.spec.dj]}</p>
        </div>
      </div>
      {shown.map((x) => (
        <Dial
          key={x.name}
          label={x.label}
          positions={x.positions}
          value={dials[x.name] ?? 0}
          disabled={(st.spec.dj === 'arc' && analysed && x.name === 'energy') || (!analysed && x.name === 'heavy')}
          onChange={(v) => setDials({ ...dials, [x.name]: v })}
        />
      ))}
      {ownDials.map((x) => (
        <Dial
          key={x.slug}
          label={x.label}
          positions={x.positions}
          value={own[x.slug] ?? 0}
          disabled={!analysed}
          onChange={(v) => setOwn({ ...own, [x.slug]: v })}
        />
      ))}
      {st.spec.dj === 'arc' && analysed && <p className="text-xs text-muted">The energy arc turns the Energy dial.</p>}
      {instrument && (
        <fieldset disabled={!analysed} className="space-y-1 disabled:opacity-50">
          <p className="text-sm font-medium">How much {instrument.name}</p>
          <HowMuch value={instrument} onChange={setInstrument} />
        </fieldset>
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
                if (saved.dj !== st.spec.dj) void tuneStation({ dj: saved.dj })
              }}
            >
              Back to the station’s
            </Button>
          )}
          <Button
            size="sm"
            disabled={!changed}
            busy={saving}
            onClick={async () => {
              setSaving(true)
              try {
                await updateStation(libraryId, saved.id, { ...saved, dj: st.spec.dj, dials, own_dials: turnedOwnDials(own), instrument })
                await qc.invalidateQueries({ queryKey: radioKeys.stations(libraryId) })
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
