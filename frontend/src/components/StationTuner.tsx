import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useLayoutEffect, useRef, useState, type RefObject } from 'react'
import { createPortal } from 'react-dom'
import { radioKeys, updateStation, useRadioStations, type StationSpec } from '../api/radio'
import { DIALS } from '../dials'
import { tuneStation, usePlayer } from '../player/engine'
import { DJ_NAMES } from '../player/stations'
import { Dial } from './DjDials'
import { Tooltip } from './Tooltip'

type Dials = StationSpec['dials']

/**
 * The DJ button (the bar and now playing, while one of your stations plays): the station's
 * dials, turned while it plays. The songs it picked further ahead go and new ones come,
 * leaning the new way; "Save to the station" keeps them.
 */
export function DjButton({ big = false }: { big?: boolean }) {
  const player = usePlayer()
  const [open, setOpen] = useState(false)
  const button = useRef<HTMLButtonElement>(null)
  const st = player.station
  if (!st || player.serverId === null) return null
  const tip = `DJ: ${DJ_NAMES[st.spec.dj]} · turn the dials`
  return (
    <>
      <Tooltip content={tip}>
        <button
          ref={button}
          type="button"
          aria-label="The station's dials"
          aria-expanded={open}
          onClick={() => setOpen((o) => !o)}
          className={`relative flex items-center justify-center rounded-full transition-colors hover:bg-surface-2 ${open ? 'text-accent' : 'text-muted hover:text-text'} ${big ? 'size-11' : 'size-9'}`}
        >
          <svg viewBox="0 0 24 24" className={big ? 'size-5' : 'size-[18px]'} fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" aria-hidden>
            <circle cx="12" cy="12" r="9" />
            <circle cx="12" cy="12" r="3" />
            <path d="M12 3v3" />
          </svg>
        </button>
      </Tooltip>
      {open && <Tuner key={st.startedAt} serverId={player.serverId} anchor={button} onClose={() => setOpen(false)} />}
    </>
  )
}

function Tuner({ serverId, anchor, onClose }: { serverId: number; anchor: RefObject<HTMLButtonElement | null>; onClose: () => void }) {
  const player = usePlayer()
  const st = player.station!
  const qc = useQueryClient()
  const saved = useRadioStations(serverId).data?.find((s) => s.id === st.id)
  const [dials, setDials] = useState<Dials>(st.spec.dials)
  const [saving, setSaving] = useState(false)
  const box = useRef<HTMLDivElement>(null)

  // Turned: the station follows once the dial stops moving.
  useEffect(() => {
    const now = st.spec.dials
    if (dials.energy === now.energy && dials.popularity === now.popularity && dials.rating === now.rating) return
    const t = setTimeout(() => void tuneStation(dials), 500)
    return () => clearTimeout(t)
  }, [dials, st.spec.dials])

  useLayoutEffect(() => {
    const el = box.current
    const at = anchor.current?.getBoundingClientRect()
    if (!el || !at) return
    const { width, height } = el.getBoundingClientRect()
    el.style.left = `${Math.max(8, Math.min(at.left + at.width / 2 - width / 2, window.innerWidth - width - 8))}px`
    el.style.top = `${at.top > window.innerHeight / 2 ? at.top - height - 10 : at.bottom + 10}px`
    el.style.visibility = 'visible'
  }, [anchor])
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
  }, [anchor, onClose])

  const changed = saved && (saved.dials.energy !== dials.energy || saved.dials.popularity !== dials.popularity || saved.dials.rating !== dials.rating)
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
        <p className="text-xs text-muted">
          DJ: {DJ_NAMES[st.spec.dj]}. Turn a dial and the songs ahead change (the next one stays).
        </p>
      </div>
      {DIALS.map((x) => (
        <Dial
          key={x.name}
          label={x.label}
          positions={x.positions}
          value={dials[x.name]}
          disabled={st.spec.dj === 'arc' && x.name === 'energy'}
          onChange={(v) => setDials({ ...dials, [x.name]: v })}
        />
      ))}
      {st.spec.dj === 'arc' && <p className="text-xs text-muted">The energy arc turns the Energy dial.</p>}
      {saved && (
        <div className="flex items-center justify-end gap-2">
          {changed && (
            <button type="button" onClick={() => setDials(saved.dials)} className="rounded-lg px-3 py-1.5 text-sm text-muted hover:bg-surface-2 hover:text-text">
              Back to the station's
            </button>
          )}
          <button
            type="button"
            disabled={!changed || saving}
            onClick={async () => {
              setSaving(true)
              try {
                await updateStation(serverId, saved.id, { ...saved, dials })
                await qc.invalidateQueries({ queryKey: radioKeys.stations(serverId) })
              } finally {
                setSaving(false)
              }
            }}
            className="rounded-lg bg-surface-2 px-3 py-1.5 text-sm font-semibold hover:bg-border disabled:cursor-not-allowed disabled:opacity-50"
          >
            Save to the station
          </button>
        </div>
      )}
    </div>,
    document.body,
  )
}
