import { useMe, useSetPreferences } from '../api/hooks'
import { useEffect, useRef, useState } from 'react'
import { useReducedMotion, useRoomForBackgrounds } from '../motion'
import { BACKDROP_STYLES, DEFAULT_STRENGTH, DEFAULT_STYLE } from '../backdrop'
import { glows, useStyle, useTheme, type ThemeChoice } from '../theme'
import type { BackgroundSettings } from './CoverBackground'
import { Segmented } from './Segmented'
import { ThemeToggle } from './ThemeToggle'
import { OwnThemes } from './OwnThemes'
import { Select } from './Select'
type Family = NonNullable<BackgroundSettings['family']>
/** The colour families (as Library → Stats → Colours groups covers), with a swatch each. */
const FAMILIES: [Family, string, string][] = [
  ['red', 'Red', '#d64545'],
  ['orange', 'Orange', '#e8873a'],
  ['yellow', 'Yellow', '#e6c84a'],
  ['green', 'Green', '#4caf6a'],
  ['teal', 'Teal', '#2fa6a0'],
  ['blue', 'Blue', '#3f7fd9'],
  ['purple', 'Purple', '#8a5cd1'],
  ['pink', 'Pink', '#d65ca5'],
  ['white', 'White', '#f2f0ea'],
  ['grey', 'Grey', '#8b8a85'],
  ['black', 'Black', '#1c1d21'],
]
const DEFAULT: Required<BackgroundSettings> = { mode: 'off', family: 'blue', speed: 'normal', blur: 0 }
import { Help } from './ui'

/** The theme (Light, Dark, or the system's; White and Black below them), the style, and album
 * covers behind the pages (off, covers, or one colour's) with their speed: in the header's
 * menu and in Settings → You → Appearance, where Dark and Light's background is chosen too. A
 * theme chosen here is this browser's, and the account's too when it keeps one. */
export function ThemeOptions({ about = false }: { about?: boolean }) {
  const me = useMe()
  const save = useSetPreferences()
  const reduced = useReducedMotion()
  const room = useRoomForBackgrounds()
  const [, setChoice, choice, name] = useTheme()
  const [style, setStyle, styles] = useStyle()
  const pickStyle = (next: string) => {
    setStyle(next)
    // (On the account with the theme, when it keeps one.)
    if (me.data?.preferences?.theme) save.mutate({ style: next })
  }
  const background: Required<BackgroundSettings> = { ...DEFAULT, ...me.data?.preferences?.background }
  const set = (patch: Partial<BackgroundSettings>) => save.mutate({ background: { ...background, ...patch } })
  const choose = (next: ThemeChoice) => {
    setChoice(next)
    // The account's too when it keeps one; the system's: this browser follows its device.
    if (me.data?.preferences?.theme) save.mutate({ theme: next === 'system' ? null : next })
  }
  return (
    <div className="space-y-4 text-sm">
      <div className="space-y-1.5">
        <p className="text-xs font-semibold uppercase tracking-wider text-muted">Theme</p>
        <ThemeToggle choice={choice} onChoose={choose} />
      </div>
      {about && glows(name) && <Backdrop />}
      <div className="space-y-1.5">
        <p className="text-xs font-semibold uppercase tracking-wider text-muted">Style</p>
        {/* (A few side by side; more, the person's own themes say, in a list.) */}
        {styles.length <= 3 ? (
          <Segmented
            label="Style"
            value={style}
            onChange={pickStyle}
            options={styles.map((s) => [s.id, s.label] as [string, string])}
            tips={Object.fromEntries(styles.map((s) => [s.id, s.tip]))}
            className="w-full"
            slide
          />
        ) : (
          <Select
            label="Style"
            value={style}
            onChange={pickStyle}
            options={styles.map((s) => ({ value: s.id, label: s.label, group: s.own ? 'Your own' : 'The app’s' }))}
            className="w-full"
          />
        )}
      </div>
      {/* (Uploading one: in Settings, not the header's menu.) */}
      {about && me.data && <OwnThemes />}
      {/* Not on phones: the page covers nearly all of the covers there. */}
      {room && (
        <div className="space-y-2">
          <p className="text-xs font-semibold uppercase tracking-wider text-muted">Background</p>
          <Segmented
            label="Background"
            value={background.mode}
            onChange={(mode) => set({ mode })}
            options={[
              ['off', 'Off'],
              ['covers', 'Covers'],
              ['colour', 'Colour'],
            ]}
            className="w-full"
          />
          {background.mode === 'covers' && <p className="text-xs text-muted">Light covers in light mode, dark ones in dark mode.</p>}
          {background.mode === 'colour' && (
            <div className="flex flex-wrap gap-1.5" role="radiogroup" aria-label="Colour">
              {FAMILIES.map(([key, label, swatch]) => (
                <button
                  key={key}
                  type="button"
                  role="radio"
                  aria-checked={background.family === key}
                  aria-label={label}
                  title={label}
                  onClick={() => set({ family: key })}
                  className={`size-6 rounded-full ring-1 ring-border ${background.family === key ? 'ring-2 ring-text ring-offset-2 ring-offset-surface' : ''}`}
                  style={{ background: swatch }}
                />
              ))}
            </div>
          )}
          {background.mode !== 'off' && (
            <Segmented
              label="Speed"
              value={background.speed}
              onChange={(speed) => set({ speed })}
              options={[
                ['slow', 'Slow'],
                ['normal', 'Normal'],
                ['fast', 'Fast'],
              ]}
              size="sm"
              className="w-full"
            />
          )}
          {background.mode !== 'off' && <BlurSlider value={background.blur} onChange={(blur) => set({ blur })} />}
          {background.mode !== 'off' && reduced && (
            <p className="text-xs text-muted">Your system asks for less motion, so no covers are shown.</p>
          )}
        </div>
      )}
    </div>
  )
}

const MAX_BLUR = 24 // px

/** How much the covers are blurred behind the page's content: shown straight away while
 * dragging, and saved a moment after. */
function BlurSlider({ value, onChange }: { value: number; onChange: (blur: number) => void }) {
  const [blur, setBlur] = useState(value)
  const timer = useRef<number | undefined>(undefined)
  useEffect(() => () => window.clearTimeout(timer.current), [])
  return (
    <label className="block space-y-1">
      <span className="flex justify-between text-xs text-muted">
        <span>Blur behind the page</span>
        <span className="tabular-nums">{blur === 0 ? 'Off' : `${Math.round((100 * blur) / MAX_BLUR)}%`}</span>
      </span>
      <input
        type="range"
        min={0}
        max={MAX_BLUR}
        step={1}
        value={blur}
        onChange={(e) => {
          const next = Number(e.target.value)
          setBlur(next)
          document.documentElement.style.setProperty('--page-blur', `${next}px`)
          window.clearTimeout(timer.current)
          timer.current = window.setTimeout(() => onChange(next), 400)
        }}
        className="accent-range w-full"
      />
    </label>
  )
}

const BACKDROP_TIPS = {
  random: 'The cover’s colours, scattered: each track looks different',
  cover: 'Each colour where it is on the cover: blue at the top of the cover is blue at the top of the page',
  blurred: 'The cover itself, blurred behind the page',
}

/** Dark and Light's background (Settings → You → Appearance): how the colours of the cover
 * playing are placed, whether they move, and how strong they are. */
function Backdrop() {
  const me = useMe()
  const save = useSetPreferences()
  const reduced = useReducedMotion()
  const prefs = me.data?.preferences
  const style = prefs?.backdrop ?? DEFAULT_STYLE
  return (
    <div className="space-y-2">
      <p className="text-xs font-semibold uppercase tracking-wider text-muted">
        <Help text="Dark and Light glow with the colours of the cover playing: darker ones in Dark, paler ones in Light. A cover with only black, grey and white keeps the theme’s own background, as does stopping. Black and White are always plain.">
          Background colours
        </Help>
      </p>
      <Segmented
        label="Background colours"
        value={style}
        onChange={(backdrop) => save.mutate({ backdrop })}
        options={BACKDROP_STYLES}
        tips={BACKDROP_TIPS}
        size="sm"
        className="w-full"
        slide
      />
      {style !== 'blurred' && (
        <label className="flex items-center gap-2">
          <input
            type="checkbox"
            checked={prefs?.backdrop_moves === true}
            onChange={(e) => save.mutate({ backdrop_moves: e.target.checked })}
          />
          <span>Moves slowly</span>
        </label>
      )}
      {style !== 'blurred' && prefs?.backdrop_moves && reduced && (
        <p className="text-xs text-muted">Your system asks for less motion, so it stays still.</p>
      )}
      <StrengthSlider
        value={prefs?.backdrop_strength ?? DEFAULT_STRENGTH}
        onChange={(backdrop_strength) => save.mutate({ backdrop_strength })}
      />
    </div>
  )
}

/** How strong the cover's colours are: shown as it's dragged, and saved a moment after. */
function StrengthSlider({ value, onChange }: { value: number; onChange: (strength: number) => void }) {
  const [strength, setStrength] = useState(value)
  const timer = useRef<number | undefined>(undefined)
  useEffect(() => () => window.clearTimeout(timer.current), [])
  return (
    <label className="block space-y-1">
      <span className="flex justify-between text-xs text-muted">
        <span>Strength</span>
        <span className="tabular-nums">{strength}%</span>
      </span>
      <input
        type="range"
        min={10}
        max={100}
        step={10}
        value={strength}
        onChange={(e) => {
          const next = Number(e.target.value)
          setStrength(next)
          window.clearTimeout(timer.current)
          timer.current = window.setTimeout(() => onChange(next), 400)
        }}
        className="accent-range w-full"
      />
    </label>
  )
}
