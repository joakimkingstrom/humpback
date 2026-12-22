import { useId, type ReactNode } from 'react'
import { Help } from './ui'

/** An on/off switch in the app's colours (not the browser's checkbox): `label` names it for
 * screen readers when nothing beside it does (`labelledBy`). */
export function Switch({
  on,
  onChange,
  label,
  labelledBy,
  disabled = false,
}: {
  on: boolean
  onChange: (on: boolean) => void
  label?: string
  labelledBy?: string
  disabled?: boolean
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={on}
      aria-label={labelledBy ? undefined : label}
      aria-labelledby={labelledBy}
      disabled={disabled}
      onClick={() => onChange(!on)}
      className={`pop-switch relative inline-flex h-6 w-11 shrink-0 items-center rounded-full transition-colors disabled:opacity-40 ${on ? 'bg-accent' : 'bg-border'}`}
    >
      <span
        className={`inline-block size-5 rounded-full bg-white shadow transition-transform ${on ? 'translate-x-[22px]' : 'translate-x-0.5'}`}
      />
    </button>
  )
}

/**
 * A switch with its name beside it. What it does goes in `help` (a tooltip on the name);
 * `note` is for a short fact that's worth seeing all the time, such as a count.
 */
export function SwitchRow({
  label,
  help,
  note,
  on,
  onChange,
  disabled = false,
  labelFirst = false,
  className = '',
}: {
  label: ReactNode
  help?: ReactNode
  note?: ReactNode
  on: boolean
  onChange: (on: boolean) => void
  disabled?: boolean
  /** The label on the switch's left (as at a page's top right), not its right. */
  labelFirst?: boolean
  className?: string
}) {
  const id = useId()
  return (
    <div className={`flex items-center gap-3 ${className}`}>
      {!labelFirst && <Switch on={on} onChange={onChange} labelledBy={id} disabled={disabled} />}
      <span className={`min-w-0 ${labelFirst ? 'text-right' : ''}`}>
        <span id={id} className="font-medium">
          {help ? <Help text={help}>{label}</Help> : label}
        </span>
        {note && <span className="block text-xs text-muted">{note}</span>}
      </span>
      {labelFirst && <Switch on={on} onChange={onChange} labelledBy={id} disabled={disabled} />}
    </div>
  )
}
