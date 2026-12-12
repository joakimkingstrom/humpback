import { type CSSProperties } from 'react'
import { BANDS, FLAT, PRESETS, RANGE, boost, presetOf, setEqualiser, useEqualiser, useOutput } from '../player/equaliser'
import { equaliserWorks } from '../player/engine'
import { Select } from './Select'
import { Switch } from './Switch'
import { Tooltip } from './Tooltip'
import { Card, UndoIcon, Help } from './ui'

const hz = (f: number) => (f >= 1000 ? `${f / 1000}k` : String(f))
const spoken = (f: number) => (f >= 1000 ? `${f / 1000} kilohertz` : `${f} hertz`)
const db = (v: number) => `${v > 0 ? '+' : v < 0 ? '−' : ''}${Math.abs(v)}`

/** One upright slider: up is more. Filled from the middle (0 dB) to the thumb. */
function Band({
  name,
  label,
  value,
  disabled,
  onChange,
}: {
  name: string
  label: string
  value: number
  disabled: boolean
  onChange: (value: number) => void
}) {
  const at = ((value + RANGE) / (RANGE * 2)) * 100
  const track = `linear-gradient(to right, var(--color-border) ${Math.min(50, at)}%, var(--color-accent) ${Math.min(50, at)}%, var(--color-accent) ${Math.max(50, at)}%, var(--color-border) ${Math.max(50, at)}%)`
  return (
    <div className="flex min-w-0 flex-1 flex-col items-center gap-1.5">
      <span className={`text-[10px] tabular-nums ${value ? 'font-semibold text-accent' : 'text-muted'}`} aria-hidden>
        {db(value)}
      </span>
      <div className="relative h-36 w-5">
        <input
          type="range"
          min={-RANGE}
          max={RANGE}
          step={0.5}
          value={value}
          disabled={disabled}
          aria-label={name}
          aria-orientation="vertical"
          aria-valuetext={`${db(value)} dB`}
          onChange={(e) => onChange(Number(e.target.value))}
          onDoubleClick={() => onChange(0)}
          className="dial absolute touch-none left-1/2 top-1/2 w-36 -translate-x-1/2 -translate-y-1/2 -rotate-90"
          style={{ '--dial-track': track } as CSSProperties}
        />
      </div>
      <span className="text-[10px] text-muted" aria-hidden>
        {label}
      </span>
    </div>
  )
}

/** The equaliser (Settings → Play): the output's, where its name is known, otherwise this
 * browser's; see player/equaliser. */
export function EqualiserCard() {
  const eq = useEqualiser()
  const output = useOutput()
  const works = equaliserWorks()
  const off = !works || !eq.on
  const preset = presetOf(eq.gains)
  const flat = preset === 'flat' && eq.preamp === 0
  const options = [...(preset ? [] : [{ value: 'custom', label: 'Your own' }]), ...PRESETS.map((p) => ({ value: p.id, label: p.name }))]
  return (
    <Card title="Equaliser">
      <div className="space-y-4 text-sm">
        <div className="flex items-start justify-between gap-4">
          <span className="min-w-0">
            <span id="eq-on" className="block font-medium">
              <Help
                text={
                  output
                    ? 'Shapes the sound for what it comes out of. Each output keeps its own, so the headphones and the speakers can differ.'
                    : 'Shapes the sound for what it comes out of. It’s kept in this browser, so the laptop’s speakers and the headphones at work can each have their own.'
                }
              >
                Equaliser
              </Help>
            </span>
            {output && (
              <span className="block text-xs text-muted">
                For <span className="font-medium text-text">{output}</span>
              </span>
            )}
          </span>
          <span className="shrink-0">
            <Switch on={works && eq.on} onChange={(on) => setEqualiser({ ...eq, on })} labelledBy="eq-on" disabled={!works} />
          </span>
        </div>
        <div className={`space-y-4 ${off ? 'opacity-50' : ''}`}>
          <div className="flex items-center justify-between gap-4">
            <span id="eq-preset" className="font-medium">
              Start from
            </span>
            <span className="flex shrink-0 items-center gap-2">
              <Tooltip content="Back to flat">
                <button
                  type="button"
                  aria-label="Back to flat"
                  disabled={off || flat}
                  onClick={() => setEqualiser({ ...FLAT, on: eq.on })}
                  className="rounded-md p-1.5 text-muted hover:bg-surface-2 hover:text-text disabled:pointer-events-none disabled:opacity-40"
                >
                  <UndoIcon className="size-4" />
                </button>
              </Tooltip>
              <Select<string>
                labelledBy="eq-preset"
                size="sm"
                value={preset ?? 'custom'}
                options={options}
                onChange={(id) => {
                  const picked = PRESETS.find((p) => p.id === id)
                  if (picked) setEqualiser({ ...eq, gains: [...picked.gains] })
                }}
              />
            </span>
          </div>
          <div role="group" aria-label="Bands" className="flex items-stretch gap-0.5">
            <Band name="Preamp" label="Pre" value={eq.preamp} disabled={off} onChange={(preamp) => setEqualiser({ ...eq, preamp })} />
            <span className="mx-1 w-px shrink-0 bg-border sm:mx-2" aria-hidden />
            {BANDS.map((f, i) => (
              <Band
                key={f}
                name={spoken(f)}
                label={hz(f)}
                value={eq.gains[i]}
                disabled={off}
                onChange={(v) => setEqualiser({ ...eq, gains: eq.gains.map((g, j) => (j === i ? v : g)) })}
              />
            ))}
          </div>
        </div>
        <p className="text-xs text-muted">
          {works ? (
            <>
              {eq.on && boost(eq) > 0
                ? 'Something’s turned up, so a limiter catches the peaks: turn the preamp down to keep clear of it. '
                : 'Whatever’s turned up goes through a limiter, so nothing clips. '}
              Casting and AirPlay play without it, and so does Safari.
            </>
          ) : (
            <>Safari plays without the equaliser (so AirPlay keeps working): it&rsquo;s there in Chrome, Edge and Firefox.</>
          )}
        </p>
      </div>
    </Card>
  )
}
