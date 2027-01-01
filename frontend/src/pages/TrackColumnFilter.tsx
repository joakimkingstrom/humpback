import { useModalFocus } from '../focus'
import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import {
  rangeFilter,
  useTrackValues,
  valuesEntries,
  valuesFilter,
  withoutColumn,
  type FilterColumn,
  type TrackFilters,
  type ValuesFilter,
} from '../api/tracks'
import { Button, CheckBox, Spinner } from '../components/ui'
import { fieldFrame } from '../components/looks'
import { formatCount } from '../format'

/**
 * A column's own menu on the Tracks page, as a spreadsheet has it (its header's filter
 * button, or a right-click on the header): sort by it, and filter by it. A column of values
 * lists them, each with a box: untick one to leave its tracks out, or untick "Select all" and
 * tick only those wanted. The tempo goes by a range. Nothing changes until Filter.
 */
export function ColumnFilter({
  libraryId,
  label,
  column,
  filters,
  at,
  sortable,
  onSort,
  onApply,
  onClose,
}: {
  libraryId: number
  /** The column's name, as its header has it. */
  label: string
  /** Its filter (none: it can only be sorted by). */
  column: FilterColumn | null
  filters: TrackFilters
  /** Where its header is. */
  at: DOMRect
  sortable: boolean
  onSort: (desc: boolean) => void
  /** The column's filter, as the address has it (none: no filter). */
  onApply: (entries: string[]) => void
  onClose: () => void
}) {
  const box = useRef<HTMLDivElement>(null)
  useModalFocus(box)
  useEffect(() => {
    const away = (e: PointerEvent) => !box.current?.contains(e.target as Node) && onClose()
    const esc = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    document.addEventListener('pointerdown', away)
    document.addEventListener('keydown', esc)
    return () => {
      document.removeEventListener('pointerdown', away)
      document.removeEventListener('keydown', esc)
    }
  }, [onClose])
  // (Under the header, kept inside the window.)
  const [place, setPlace] = useState({ left: at.left, top: at.bottom + 4 })
  useLayoutEffect(() => {
    const el = box.current
    if (!el) return
    const left = Math.max(8, Math.min(at.left, window.innerWidth - el.offsetWidth - 8))
    const top = Math.max(8, Math.min(at.bottom + 4, window.innerHeight - el.offsetHeight - 8))
    setPlace({ left, top })
  }, [at])
  const cf = filters.cf ?? []
  const active = column !== null && cf.length !== withoutColumn(cf, column).length
  return createPortal(
    <div
      ref={box}
      role="dialog"
      aria-label={`${label}: sort and filter`}
      tabIndex={-1}
      className="focus-in-box fixed z-50 w-72 rounded-xl border border-border glass bg-surface p-2 text-sm text-text shadow-2xl"
      style={place}
    >
      {sortable && (
        <div className={column ? 'mb-2 border-b border-border pb-2' : ''}>
          {(
            [
              [false, 'Sort ascending'],
              [true, 'Sort descending'],
            ] as const
          ).map(([desc, name]) => (
            <button
              key={name}
              type="button"
              onClick={() => {
                onSort(desc)
                onClose()
              }}
              className="flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left font-medium text-muted hover:bg-surface-2 hover:text-text"
            >
              <svg
                viewBox="0 0 24 24"
                className={`size-3.5 ${desc ? '' : 'rotate-180'}`}
                fill="none"
                stroke="currentColor"
                strokeWidth={2.5}
                strokeLinecap="round"
                strokeLinejoin="round"
                aria-hidden
              >
                <path d="m6 9 6 6 6-6" />
              </svg>
              {name}
            </button>
          ))}
        </div>
      )}
      {column === 'tempo' ? (
        <TempoRange filters={filters} active={active} onApply={onApply} onClose={onClose} />
      ) : column ? (
        <Values libraryId={libraryId} column={column} filters={filters} active={active} onApply={onApply} onClose={onClose} />
      ) : null}
    </div>,
    document.body,
  )
}

/** The filter's buttons: Clear filter (when there's one), Cancel, and Filter. */
function Actions({
  active,
  ready,
  onClear,
  onApply,
  onClose,
}: {
  active: boolean
  ready: boolean
  onClear: () => void
  onApply: () => void
  onClose: () => void
}) {
  return (
    <div className="mt-2 flex items-center gap-2 border-t border-border pt-2">
      {active && (
        <button type="button" onClick={onClear} className="px-1 text-xs text-accent hover:underline">
          Clear filter
        </button>
      )}
      <span className="flex-1" />
      <Button size="sm" variant="ghost" onClick={onClose}>
        Cancel
      </Button>
      <Button size="sm" variant="primary" disabled={!ready} onClick={onApply}>
        Filter
      </Button>
    </div>
  )
}

function Values({
  libraryId,
  column,
  filters,
  active,
  onApply,
  onClose,
}: {
  libraryId: number
  column: Exclude<FilterColumn, 'tempo'>
  filters: TrackFilters
  active: boolean
  onApply: (entries: string[]) => void
  onClose: () => void
}) {
  const cf = filters.cf ?? []
  // Ticked: in "not", all but those listed; in "only", only those listed.
  const [chosen, setChosen] = useState<ValuesFilter>(() => valuesFilter(cf, column) ?? { mode: 'not', values: [] })
  const [typed, setTyped] = useState('')
  const [find, setFind] = useState('')
  useEffect(() => {
    const t = window.setTimeout(() => setFind(typed.trim()), 250)
    return () => window.clearTimeout(t)
  }, [typed])
  // (The values every other filter lets through: its own left out, as in a spreadsheet.)
  const found = useTrackValues(libraryId, column, { ...filters, cf: withoutColumn(cf, column) }, find)
  const values = found.data?.values ?? []
  const ticked = (v: string) => (chosen.mode === 'only' ? chosen.values.includes(v) : !chosen.values.includes(v))
  const toggle = (v: string) =>
    setChosen((c) => ({ ...c, values: c.values.includes(v) ? c.values.filter((x) => x !== v) : [...c.values, v] }))
  const all = chosen.mode === 'not' && chosen.values.length === 0
  const none = chosen.mode === 'only' && chosen.values.length === 0
  return (
    <div>
      <input
        type="search"
        value={typed}
        onChange={(e) => setTyped(e.target.value)}
        placeholder="Search"
        aria-label="Search the values"
        className={`w-full ${fieldFrame} px-2.5 py-1.5 text-sm`}
        autoFocus
      />
      <ul aria-label="Values" className="mt-2 max-h-64 overflow-y-auto">
        <li>
          <button
            type="button"
            role="checkbox"
            aria-checked={all ? true : none ? false : 'mixed'}
            onClick={() => setChosen({ mode: all ? 'only' : 'not', values: [] })}
            className="flex w-full items-center gap-2 rounded-md px-1.5 py-1 text-left font-medium hover:bg-surface-2"
          >
            <CheckBox on={all} mixed={!all && !none} />
            Select all
          </button>
        </li>
        {values.map((v) => (
          <li key={v.value}>
            <button
              type="button"
              role="checkbox"
              aria-checked={ticked(v.value)}
              onClick={() => toggle(v.value)}
              className="flex w-full items-center gap-2 rounded-md px-1.5 py-1 text-left hover:bg-surface-2"
            >
              <CheckBox on={ticked(v.value)} />
              <span className={`truncate ${v.value === '' ? 'italic text-muted' : ''}`}>{v.label}</span>
            </button>
          </li>
        ))}
        {found.isPending && (
          <li className="flex justify-center py-3">
            <Spinner small />
          </li>
        )}
        {!found.isPending && values.length === 0 && (
          <li className="px-1.5 py-2 text-muted">{find ? 'Nothing matches' : 'Nothing to filter by'}</li>
        )}
      </ul>
      {found.data?.more && (
        <p className="mt-1 px-1.5 text-xs text-muted">Showing the first {formatCount(values.length)}. Search to find the others.</p>
      )}
      <Actions
        active={active}
        ready={!none}
        onClear={() => {
          onApply([])
          onClose()
        }}
        onApply={() => {
          onApply(valuesEntries(column, chosen))
          onClose()
        }}
        onClose={onClose}
      />
    </div>
  )
}

function TempoRange({
  filters,
  active,
  onApply,
  onClose,
}: {
  filters: TrackFilters
  active: boolean
  onApply: (entries: string[]) => void
  onClose: () => void
}) {
  const range = rangeFilter(filters.cf ?? [])
  const [from, setFrom] = useState(range?.from?.toString() ?? '')
  const [to, setTo] = useState(range?.to?.toString() ?? '')
  const bpm = (v: string) => (/^\d{1,3}$/.test(v.trim()) ? Number(v.trim()) : null)
  const ok = (v: string) => v.trim() === '' || bpm(v) !== null
  const entries = [...(bpm(from) !== null ? [`tempo:from:${bpm(from)}`] : []), ...(bpm(to) !== null ? [`tempo:to:${bpm(to)}`] : [])]
  const field = `w-20 ${fieldFrame} px-2.5 py-1.5 text-sm tabular-nums`
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault()
        onApply(entries)
        onClose()
      }}
    >
      <div className="flex items-center gap-2 px-1">
        <label className="flex items-center gap-2">
          From
          <input
            inputMode="numeric"
            value={from}
            onChange={(e) => setFrom(e.target.value)}
            aria-label="Tempo from (BPM)"
            className={field}
            autoFocus
          />
        </label>
        <label className="flex items-center gap-2">
          to
          <input inputMode="numeric" value={to} onChange={(e) => setTo(e.target.value)} aria-label="Tempo to (BPM)" className={field} />
        </label>
        <span className="text-muted">BPM</span>
      </div>
      <p className="mt-1.5 px-1 text-xs text-muted">Tracks without a known tempo are left out.</p>
      <Actions
        active={active}
        ready={ok(from) && ok(to) && entries.length > 0}
        onClear={() => {
          onApply([])
          onClose()
        }}
        onApply={() => {
          onApply(entries)
          onClose()
        }}
        onClose={onClose}
      />
    </form>
  )
}
