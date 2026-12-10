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
