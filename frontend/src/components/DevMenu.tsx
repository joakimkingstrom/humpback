import { focusOpener } from '../focus'
import { useEffect, useId, useRef, useState } from 'react'
import { Link } from 'react-router'
import { useDevMode, usePlayerSettings, useSetPreferences } from '../api/hooks'
import { setDevOption, useDevOptionOn } from '../devOptions'
import { POPOVER_PANEL, POPOVER_ROOT } from './headerPopover'
import { iconButton } from './looks'
import { SwitchRow } from './Switch'
import { Tooltip } from './Tooltip'

/** Dev mode's button in the header (only in dev mode: see private/dev-mode.md): its parts, to
 * turn on and off. The sound level panel is a setting, kept with the person's others; the rest
 * are kept in this browser. */
export function DevMenu() {
  const dev = useDevMode()
  const settings = usePlayerSettings()
  const save = useSetPreferences()
  const loudness = useDevOptionOn('loudness')
  const numbers = useDevOptionOn('numbers')
  const [open, setOpen] = useState(false)
  const root = useRef<HTMLDivElement>(null)
  const id = useId()
  useEffect(() => {
    if (!open) return
    const away = (e: PointerEvent) => {
      if (!root.current?.contains(e.target as Node)) setOpen(false)
    }
    const escape = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return
      focusOpener(root.current)
      setOpen(false)
    }
    document.addEventListener('pointerdown', away)
    document.addEventListener('keydown', escape)
    return () => {
      document.removeEventListener('pointerdown', away)
      document.removeEventListener('keydown', escape)
    }
  }, [open])
  if (!dev) return null

  return (
    // (Flex: the tooltip's inline box would sit on the text's baseline, the button raised.)
    <div ref={root} className={`${POPOVER_ROOT} flex`}>
      <Tooltip content="Dev mode">
        <button
          type="button"
          aria-haspopup="dialog"
          aria-expanded={open}
          aria-controls={id}
          aria-label="Dev mode"
          onClick={() => setOpen((o) => !o)}
          className={iconButton}
        >
          <svg
            viewBox="0 0 24 24"
            className="size-5"
            fill="none"
            stroke="currentColor"
            strokeWidth="1.8"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden
          >
            <path d="m8 7-5 5 5 5M16 7l5 5-5 5M13.5 4l-3 16" />
          </svg>
        </button>
      </Tooltip>
      {open && (
        <div
          id={id}
          role="dialog"
          aria-label="Dev mode"
          className={`${POPOVER_PANEL} w-80 space-y-4 rounded-2xl border border-border glass bg-surface p-4 text-sm shadow-lg`}
        >
          <h2 className="font-medium">Dev mode</h2>
          <SwitchRow
            label="Sound level panel"
            help="A panel over the page, to drag anywhere: what goes out now, live, how loud the tracks playing are against their own loudness, when the next track starts and why, and the player’s log. Kept with your settings."
            on={settings.sound_level_panel === true}
            onChange={(on) => save.mutate({ player: { ...settings, sound_level_panel: on } })}
          />
          <SwitchRow
            label="Loudness… in track menus"
            help="A track’s levels along it, and its intro and ending against the quiet levels set, with Measure again. Kept in this browser."
            on={loudness}
            onChange={(on) => setDevOption('loudness', on)}
          />
          <SwitchRow
            label="The analysis’s numbers"
            help="Every number the analysis has for a track, under The sound in the About panel. Kept in this browser."
            on={numbers}
            onChange={(on) => setDevOption('numbers', on)}
          />
          <Link
            to="/settings/play/player/fades"
            onClick={() => setOpen(false)}
            className="block text-accent underline-offset-2 hover:underline"
          >
            Between tracks’ advanced settings
          </Link>
        </div>
      )}
    </div>
  )
}
