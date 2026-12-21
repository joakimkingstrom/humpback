import { useMe, useSetPreferences } from '../api/hooks'
import { useEffect, useRef, useState } from 'react'
import { useReducedMotion, useRoomForBackgrounds } from '../motion'
import { BACKDROP_STYLES, DEFAULT_STRENGTH, DEFAULT_STYLE, SPEEDS, type BackdropStyle } from '../backdrop'
import { glows, useStyle, useTheme, type ThemeChoice } from '../theme'
import type { BackgroundSettings } from './CoverBackground'
import { Segmented } from './Segmented'
import { ThemeToggle } from './ThemeToggle'
import { OwnThemes } from './OwnThemes'
import { Select } from './Select'
import { Tooltip } from './Tooltip'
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
  const [, setChoice, choice, name] = useTheme()
  const [style, setStyle, styles] = useStyle()
  const pickStyle = (next: string) => {
    setStyle(next)
    // (On the account with the theme, when it keeps one.)
    if (me.data?.preferences?.theme) save.mutate({ style: next })
  }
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
      <Background glowing={glows(name)} />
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

type Look = BackdropStyle | 'off' | 'covers'
const LOOK_TIPS: Record<Look, string> = {
  cover: 'Each colour where it is on the cover: blue at the top of the cover is blue at the top of the page',
  random: 'The cover’s colours, scattered: each track looks different',
  blurred: 'The cover itself, blurred behind the page',
  off: 'The theme’s own colour',
  covers: 'Album covers slowly passing behind the page: light ones in Light and White, dark ones in Dark and Black',
}

/**
 * What's behind the page, in one place: Dark and Light's glow in the colours of the cover
 * playing (placed as on the cover, scattered, or the cover blurred), or album covers slowly
 * passing (all, or one colour's; not on phones), or nothing for Black and White. Below it,
 * whatever that one has: whether the glow moves, how fast (the covers too), how strong the
 * glow is, and how blurred the page is over the covers.
 */
function Background({ glowing }: { glowing: boolean }) {
  const me = useMe()
  const save = useSetPreferences()
  const reduced = useReducedMotion()
  const room = useRoomForBackgrounds()
  const prefs = me.data?.preferences
  const style = prefs?.backdrop ?? DEFAULT_STYLE
  const background: Required<BackgroundSettings> = { ...DEFAULT, ...prefs?.background }
  const set = (patch: Partial<BackgroundSettings>) => save.mutate({ background: { ...background, ...patch } })
  const covers = room && background.mode !== 'off'
  const looks: [Look, string][] = [
    ...(glowing ? BACKDROP_STYLES : [['off', 'Off'] as [Look, string]]),
    ...(room ? [['covers', 'Covers'] as [Look, string]] : []),
  ]
  // (Black or White on a phone: nothing to choose.)
  if (looks.length < 2) return null
  const look: Look = covers ? 'covers' : glowing ? style : 'off'
  const choose = (next: Look) => {
    if (next === 'covers') set({ mode: 'covers' })
    else if (next === 'off') set({ mode: 'off' })
    else save.mutate({ backdrop: next, ...(background.mode !== 'off' ? { background: { ...background, mode: 'off' } } : {}) })
  }
  const drifts = !covers && glowing && style !== 'blurred'
  const moving = covers || (drifts && prefs?.backdrop_moves === true)
  const speed = prefs?.backdrop_speed ?? (covers ? background.speed : 'normal')
  return (
    <div className="space-y-2">
      <p className="text-xs font-semibold uppercase tracking-wider text-muted">
        <Help text="Dark and Light glow with the colours of the cover playing: darker ones in Dark, paler ones in Light. A cover with only black, grey and white keeps the theme’s own background, as does stopping. Black and White are plain, unless covers are behind them.">
          Background
        </Help>
      </p>
      <Segmented label="Background" value={look} onChange={choose} options={looks} tips={LOOK_TIPS} size="sm" className="w-full" slide />
      {covers && (
        <div className="flex flex-wrap gap-1.5" role="radiogroup" aria-label="Which covers">
          <Tooltip content="All covers">
            <button
              type="button"
              role="radio"
              aria-checked={background.mode === 'covers'}
              aria-label="All covers"
              onClick={() => set({ mode: 'covers' })}
              className={`size-6 rounded-full ring-1 ring-border ${background.mode === 'covers' ? 'ring-2 ring-text ring-offset-2 ring-offset-surface' : ''}`}
              style={{
                background: `conic-gradient(${FAMILIES.slice(0, 8)
                  .map(([, , swatch]) => swatch)
                  .join(', ')}, ${FAMILIES[0][2]})`,
              }}
            />
          </Tooltip>
          {FAMILIES.map(([key, label, swatch]) => (
            <Tooltip key={key} content={label}>
              <button
                type="button"
                role="radio"
                aria-checked={background.mode === 'colour' && background.family === key}
                aria-label={label}
                onClick={() => set({ mode: 'colour', family: key })}
                className={`size-6 rounded-full ring-1 ring-border ${background.mode === 'colour' && background.family === key ? 'ring-2 ring-text ring-offset-2 ring-offset-surface' : ''}`}
                style={{ background: swatch }}
              />
            </Tooltip>
          ))}
        </div>
      )}
      {drifts && (
        <label className="flex items-center gap-2">
          <input
            type="checkbox"
            checked={prefs?.backdrop_moves === true}
            onChange={(e) => save.mutate({ backdrop_moves: e.target.checked })}
          />
          <span>Animated</span>
        </label>
      )}
      {moving && !reduced && (
        <Segmented
          label="Speed"
          value={speed}
          onChange={(backdrop_speed) => save.mutate({ backdrop_speed })}
          options={SPEEDS}
          size="sm"
          className="w-full"
          slide
        />
      )}
      {moving && reduced && (
        <p className="text-xs text-muted">
          {covers ? 'Your system asks for less motion, so no covers are shown.' : 'Your system asks for less motion, so it stays still.'}
        </p>
      )}
      {!covers && glowing && (
        <StrengthSlider
          value={prefs?.backdrop_strength ?? DEFAULT_STRENGTH}
          onChange={(backdrop_strength) => save.mutate({ backdrop_strength })}
        />
      )}
      {covers && <BlurSlider value={background.blur} onChange={(blur) => set({ blur })} />}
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
