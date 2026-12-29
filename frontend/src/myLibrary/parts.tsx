import { MenuButton } from '../components/Menu'
import { iconButton } from '../components/looks'
import { Tooltip } from '../components/Tooltip'
import { Help } from '../components/ui'
import { usePhone } from '../motion'
import type { LibraryArtist } from '../api/myLibrary'
import { PATHS } from './icons'
import { degreesText } from './rule'
import { andAlike, onlyThem } from './words'

/** The pieces My library's page and its wizard share. */

export function Icon({ name, className = 'size-4.5' }: { name: keyof typeof PATHS; className?: string }) {
  return (
    <svg
      viewBox="0 0 24 24"
      className={`${className} shrink-0`}
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden
    >
      <path d={PATHS[name]} />
    </svg>
  )
}

/** An icon button with its name as its tooltip. */
export function IconButton({
  icon,
  label,
  onClick,
  pressed,
  tone = '',
}: {
  icon: keyof typeof PATHS
  label: string
  onClick: () => void
  pressed?: boolean
  /** Its colour when it's pressed. */
  tone?: string
}) {
  return (
    <Tooltip content={label}>
      <button
        type="button"
        aria-label={label}
        aria-pressed={pressed}
        onClick={onClick}
        className={`${iconButton} ${pressed ? `bg-surface-2 ${tone}` : ''}`}
      >
        <Icon name={icon} />
      </button>
    </Tooltip>
  )
}

/** The two ways to leave an artist out: only them, or with those who sound a lot like them.
 * Two buttons side by side; on a phone one, whose menu says both in words. */
export function LeaveOut({
  artist,
  onOut,
  out = null,
  both = true,
}: {
  artist: LibraryArtist
  onOut: (wide: boolean) => void
  /** The way they're left out now (a second press takes it back). */
  out?: 'left_out' | 'left_out_alike' | null
  /** False: something beside it leaves out only them already (a switch). */
  both?: boolean
}) {
  const phone = usePhone()
  if (phone) {
    return (
      <MenuButton
        icon={<Icon name="cross" />}
        label={`Leave out ${artist.name}`}
        on={out !== null}
        items={[
          { label: out === 'left_out' ? `Don’t leave out ${artist.name}` : onlyThem(artist), onSelect: () => onOut(false) },
          ...(artist.alike
            ? [
                {
                  label: out === 'left_out_alike' ? `Don’t leave out ${artist.name} and those like them` : andAlike(artist),
                  onSelect: () => onOut(true),
                },
              ]
            : []),
        ]}
      />
    )
  }
  return (
    <>
      {both && (
        <IconButton icon="cross" label={onlyThem(artist)} pressed={out === 'left_out'} tone="text-danger" onClick={() => onOut(false)} />
      )}
      <IconButton
        icon="crosses"
        label={andAlike(artist)}
        pressed={out === 'left_out_alike'}
        tone="text-danger"
        onClick={() => onOut(true)}
      />
    </>
  )
}

/** How many degrees something strays, 0 to 6: what it means now in words, over a slider with
 * its stops. */
export function Degrees({
  label,
  help,
  value,
  onChange,
  none,
  large = false,
}: {
  label: string
  help?: string
  value: number
  onChange: (degrees: number) => void
  /** What zero is called. */
  none?: string
  /** The words alone, big (the wizard's step, whose title says what it is). */
  large?: boolean
}) {
  const words = degreesText(value, none)
  return (
    <div>
      {large ? (
        <p className="mb-5 [font-family:var(--font-heading)] text-4xl leading-tight">{words}</p>
      ) : (
        <div className="mb-2 flex items-baseline justify-between gap-3 text-sm">
          <span className="font-medium">{help ? <Help text={help}>{label}</Help> : label}</span>
          <span className="text-right text-muted">{words}</span>
        </div>
      )}
      <input
        type="range"
        aria-label={label}
        aria-valuetext={words}
        min={0}
        max={6}
        step={1}
        value={value}
        onChange={(e) => onChange(Number(e.target.value))}
        className="block w-full"
        style={{ ['--fill' as string]: `${(value / 6) * 100}%` }}
      />
      {/* (Under the middle of the thumb at each stop, which is 8px in at the ends.) */}
      <div aria-hidden className="relative mx-2 mt-1 h-5 text-xs text-muted">
        {[0, 1, 2, 3, 4, 5, 6].map((n) => (
          <span
            key={n}
            className={`absolute -translate-x-1/2 tabular-nums ${n === value ? 'font-semibold text-text' : ''}`}
            style={{ left: `${(n / 6) * 100}%` }}
          >
            {n}°
          </span>
        ))}
      </div>
    </div>
  )
}
