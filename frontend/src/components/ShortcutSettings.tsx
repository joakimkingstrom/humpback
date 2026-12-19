import { useEffect, useRef, useState } from 'react'
import { comboOf, MOVE_KEY_CHOICES, showKeys, showModifier, SHORTCUTS, TAKEN, useShortcuts, type ShortcutId } from '../player/shortcuts'
import { Segmented } from './Segmented'
import { Card } from './ui'
import { Tooltip } from './Tooltip'

/** Settings → Play → Keyboard shortcuts: every shortcut the site has, and changing them (the
 * next keys pressed; two in a row make a pair). Keys another one had are swapped with it. */
export function ShortcutSettings() {
  const { keys, changed, set, reset, moveKey, setMoveKey } = useShortcuts()
  const [recording, setRecording] = useState<ShortcutId | null>(null)
  const [said, setSaid] = useState<string | null>(null)
  const groups = [...new Set(SHORTCUTS.map((s) => s.group))]
  return (
    <div className="space-y-6">
      {said && (
        <p role="status" className="text-sm text-accent">
          {said}
        </p>
      )}
      {groups.map((group) => (
        <Card key={group} title={group}>
          <ul className="divide-y divide-border">
            {SHORTCUTS.filter((s) => s.group === group).map((s) => (
              <li key={s.id} className="flex flex-wrap items-center justify-between gap-3 py-2 text-sm">
                <span>{s.name}</span>
                <span className="flex items-center gap-2">
                  {recording === s.id ? (
                    <Recorder
                      onDone={(next) => {
                        setRecording(null)
                        if (!next) return
                        if (next.split(' ').some((k) => TAKEN.has(k)))
                          return setSaid(`${showKeys(next)} is already used by the site. Choose another.`)
                        const other = set(s.id, next)
                        setSaid(
                          other
                            ? `${showKeys(next)} was ${SHORTCUTS.find((x) => x.id === other)!.name}, so that’s now ${showKeys(keys[s.id])}.`
                            : null,
                        )
                      }}
                    />
                  ) : (
                    <kbd className="rounded-md border border-border bg-surface-2 px-2 py-0.5 font-sans text-xs font-semibold">
                      {showKeys(keys[s.id])}
                    </kbd>
                  )}
                  <button
                    type="button"
                    aria-label={`Change: ${s.name}`}
                    onClick={() => {
                      setSaid(null)
                      setRecording(recording === s.id ? null : s.id)
                    }}
                    className="rounded-md px-2 py-0.5 text-xs font-medium text-muted hover:bg-surface-2 hover:text-text"
                  >
                    Change
                  </button>
                  {changed[s.id] && (
                    <Tooltip content={`Back to ${showKeys(s.keys)}`}>
                      <button
                        type="button"
                        aria-label={`Default: ${s.name}`}
                        onClick={() => reset(s.id)}
                        className="rounded-md px-1.5 py-0.5 text-xs text-muted hover:bg-surface-2 hover:text-text"
                      >
                        ↺
                      </button>
                    </Tooltip>
                  )}
                </span>
              </li>
            ))}
            {group === 'Soniverse' && (
              <li className="flex flex-wrap items-center justify-between gap-3 py-2 text-sm">
                <span>Key to hold to drag the map around</span>
                <Segmented
                  size="sm"
                  label="Key to hold to drag the soniverse around"
                  value={moveKey}
                  options={MOVE_KEY_CHOICES.map((k) => [k, showModifier(k)])}
                  onChange={setMoveKey}
                />
              </li>
            )}
          </ul>
        </Card>
      ))}
      {Object.keys(changed).length > 0 && (
        <button type="button" onClick={() => reset()} className="text-sm text-accent hover:underline">
          All as they came
        </button>
      )}
    </div>
  )
}

/** Listening for the new keys: one, or two in a row (a pair). Esc gives up. */
function Recorder({ onDone }: { onDone: (keys: string | null) => void }) {
  const [got, setGot] = useState<string[]>([])
  const timer = useRef(0)
  const done = useRef(onDone)
  done.current = onDone
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      e.preventDefault()
      e.stopPropagation()
      if (e.key === 'Escape') return done.current(null)
      const combo = comboOf(e)
      if (!combo) return
      window.clearTimeout(timer.current)
      setGot((was) => {
        const next = [...was, combo].slice(0, 2)
        if (next.length === 2) queueMicrotask(() => done.current(next.join(' ')))
        else timer.current = window.setTimeout(() => done.current(next.join(' ')), 900)
        return next
      })
    }
    // (Before the shortcuts themselves hear it.)
    window.addEventListener('keydown', onKey, true)
    return () => {
      window.removeEventListener('keydown', onKey, true)
      window.clearTimeout(timer.current)
    }
  }, [])
  return (
    <kbd
      aria-live="polite"
      className="animate-pulse rounded-md border border-accent bg-accent/10 px-2 py-0.5 font-sans text-xs font-semibold text-accent"
    >
      {got.length ? `${showKeys(got.join(' '))}…` : 'Press the keys…'}
    </kbd>
  )
}
