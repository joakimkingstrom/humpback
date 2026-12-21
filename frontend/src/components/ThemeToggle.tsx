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

/**
 * Light, Dark and System, on a pill that slides to the one chosen. Choosing Light or Dark
 * opens a second row below it, inside the toggle, with its plainer theme (White, Black): the
 * pill moves down to it when that's chosen, and a moment later the row folds, the pill
 * rising with White or Black in it and pushing Light or Dark out at the top. The side then
 * says White or Black; choosing it opens the row again.
 */
export function ThemeToggle({ choice, onChoose }: { choice: ThemeChoice; onChoose: (next: ThemeChoice) => void }) {
  const [open, setOpen] = useState<Slot | null>(null)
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
    // chosen one at the top, Light or Dark pushed out above it, White or Black waiting below.
    const at = expanded ? (deep ? 1 : 0) : deepChosen ? (deep ? 0 : -1) : deep ? 1 : 0
    const shown = expanded || deepChosen === deep
    const chosen = choice === name
    return (
      <button
        key={name}
        type="button"
        aria-pressed={chosen}
        aria-hidden={!shown || (at === 1 && !expanded) || undefined}
        tabIndex={shown && at !== -1 ? undefined : -1}
        onClick={() => (expanded ? pick(name) : pickSide(slot))}
        className={`theme-cell absolute left-0 top-0 z-[1] flex h-8 items-center justify-center whitespace-nowrap px-3 text-sm font-medium ${
          chosen ? 'text-on-accent' : 'text-muted hover:text-text'
        } ${shown ? '' : 'pointer-events-none opacity-0'}`}
        style={{
          width: `${100 / COLUMNS}%`,
          transform: `translate(${(slot === 'dark' ? 1 : 0) * 100}%, ${at * 100}%)`,
        }}
      >
        {NAMES[name]}
      </button>
    )
  }

  return (
    <div className="pop-seg seg-morph w-full rounded-lg border border-border bg-surface-2 p-0.5" data-slide role="group" aria-label="Theme">
      <div className="theme-rows relative overflow-hidden" style={{ height: open ? '4rem' : '2rem' }}>
        <span
          aria-hidden
          className="seg-pill seg-pill-moves pointer-events-none absolute left-0 top-0 h-8 rounded-md bg-accent shadow-sm"
          style={{ width: `${100 / COLUMNS}%`, transform: `translate(${column * 100}%, ${row * 100}%)` }}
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
          className={`theme-cell absolute left-0 top-0 z-[1] flex h-8 items-center justify-center whitespace-nowrap px-3 text-sm font-medium ${
            choice === 'system' ? 'text-on-accent' : 'text-muted hover:text-text'
          }`}
          style={{ width: `${100 / COLUMNS}%`, transform: 'translate(200%, 0)' }}
        >
          {NAMES.system}
        </button>
      </div>
    </div>
  )
}
