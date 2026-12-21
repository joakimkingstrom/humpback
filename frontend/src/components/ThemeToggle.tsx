import { useEffect, useRef, useState } from 'react'
import type { ThemeChoice } from '../theme'

type Slot = 'light' | 'dark'
/** Each side's plainer theme, opening below it. */
const DEEP = { light: 'white', dark: 'black' } as const
const NAMES: Record<ThemeChoice, string> = { light: 'Light', dark: 'Dark', white: 'White', black: 'Black', system: 'System' }
/** How long the second row stays after a theme's chosen in it, before it folds (ms). */
const PAUSE = 650
const COLUMNS = 3

const slotOf = (choice: ThemeChoice): Slot | null =>
  choice === 'light' || choice === 'white' ? 'light' : choice === 'dark' || choice === 'black' ? 'dark' : null

// The second row's place below the first (px): the toggle's padding and border between them.
const BELOW = 'calc(100% + 4px)'
/** How tall the tab grows below the toggle (px): its padding, a row, its padding, its border. */
const TAB = 37

/**
 * Light, Dark and System, on a pill that slides to the one chosen. Choosing Light or Dark
 * opens a tab below just that side, growing out of the toggle, with its plainer theme (White,
 * Black): the pill moves down to it when that's chosen, and a moment later the tab folds
 * away, the pill rising with White or Black in it and pushing Light or Dark out at the top.
 * The side then says White or Black; choosing it opens the tab again.
 */
export function ThemeToggle({ choice, onChoose }: { choice: ThemeChoice; onChoose: (next: ThemeChoice) => void }) {
  const [open, setOpen] = useState<Slot | null>(null)
  // The side the tab opens below: kept while it folds, so it closes where it opened.
  const [side, setSide] = useState<Slot>('light')
  const timer = useRef<number | undefined>(undefined)
  useEffect(() => () => window.clearTimeout(timer.current), [])
  const fold = () => {
    window.clearTimeout(timer.current)
    timer.current = window.setTimeout(() => setOpen(null), PAUSE)
  }
  const active = slotOf(choice)
  // A side, folded: chosen (as Light or Dark) unless it already is, and opened.
  const pickSide = (slot: Slot) => {
    window.clearTimeout(timer.current)
    if (active !== slot) onChoose(slot)
    setSide(slot)
    setOpen(slot)
  }
  const pick = (next: ThemeChoice) => {
    onChoose(next)
    fold()
  }
  const column = choice === 'system' ? 2 : active === 'dark' ? 1 : 0
  const row = active && open === active && choice === DEEP[active] ? 1 : 0

  const label = (slot: Slot, name: ThemeChoice, deep: boolean) => {
    const expanded = open === slot
    const deepChosen = choice === DEEP[slot]
    // Where it sits (in rows, from the top) and whether it shows: open, both; folded, the
    // chosen one at the top, Light or Dark pushed out above it, White or Black hidden behind
    // Light or Dark (so opening slides it down out of the toggle, as the tab grows).
    const at = expanded ? (deep ? 1 : 0) : deepChosen ? (deep ? 0 : -1) : 0
    const shown = expanded || deepChosen === deep
    const chosen = choice === name
    return (
      <button
        key={name}
        type="button"
        aria-pressed={chosen}
        aria-hidden={!shown || undefined}
        tabIndex={shown && at !== -1 ? undefined : -1}
        onClick={() => (expanded ? pick(name) : pickSide(slot))}
        // (White and Black under the pill until chosen: they slide out from beneath it.)
        className={`theme-cell absolute left-0 top-0 ${deep && !chosen ? 'z-0' : 'z-[2]'} flex h-8 items-center justify-center whitespace-nowrap px-3 text-sm font-medium ${
          chosen ? 'text-on-accent' : 'text-muted hover:text-text'
        } ${shown ? '' : 'pointer-events-none opacity-0'}`}
        style={{
          width: `${100 / COLUMNS}%`,
          transform: `translate(${(slot === 'dark' ? 1 : 0) * 100}%, ${at === 1 ? BELOW : `${at * 100}%`})`,
        }}
      >
        {NAMES[name]}
      </button>
    )
  }

  const tabColumn = side === 'dark' ? 1 : 0
  return (
    // (Room below for the tab as it opens: what's under the toggle moves down with it.)
    <div className="theme-rows" style={{ paddingBottom: open ? TAB : 0 }}>
      <div
        className="pop-seg seg-morph relative w-full rounded-lg border border-border bg-surface-2 p-0.5"
        data-slide
        role="group"
        aria-label="Theme"
      >
        {/* The tab: framed as the toggle is, joined to it (over its bottom edge), as wide as a side. */}
        <span
          aria-hidden
          className="pop-seg-tab theme-tab pointer-events-none absolute top-full overflow-hidden rounded-b-lg border-x border-b border-border bg-surface-2"
          style={{
            left: `calc(0.125rem + ${tabColumn} * (100% - 0.25rem) / ${COLUMNS} - 1px)`,
            width: `calc((100% - 0.25rem) / ${COLUMNS} + 2px)`,
            height: open ? TAB : 0,
            opacity: open ? 1 : 0,
          }}
        />
        <div className="relative h-8">
          <span
            aria-hidden
            className="seg-pill seg-pill-moves pointer-events-none absolute left-0 top-0 z-[1] h-8 rounded-md bg-accent shadow-sm"
            style={{ width: `${100 / COLUMNS}%`, transform: `translate(${column * 100}%, ${row ? BELOW : '0'})` }}
          />
          {label('light', 'light', false)}
          {label('light', 'white', true)}
          {label('dark', 'dark', false)}
          {label('dark', 'black', true)}
          <button
            type="button"
            aria-pressed={choice === 'system'}
            onClick={() => {
              window.clearTimeout(timer.current)
              setOpen(null)
              onChoose('system')
            }}
            className={`theme-cell absolute left-0 top-0 z-[2] flex h-8 items-center justify-center whitespace-nowrap px-3 text-sm font-medium ${
              choice === 'system' ? 'text-on-accent' : 'text-muted hover:text-text'
            }`}
            style={{ width: `${100 / COLUMNS}%`, transform: 'translate(200%, 0)' }}
          >
            {NAMES.system}
          </button>
        </div>
      </div>
    </div>
  )
}
