import { useEffect, useRef, useState, type ReactNode } from 'react'
import { useMe, useSetPreferences } from '../api/hooks'
import { MAX_THEME_BYTES, readTheme, type ThemeDefinition } from '../themes/definition'
import pop from '../themes/pop.json'
import { BUILT_IN_IDS, previewStyle, setOwnThemes, useStyle } from '../themes/styles'
import { Tooltip } from './Tooltip'

/** As many as an account keeps (the server's MAX_THEMES). */
const MAX_THEMES = 10

const icon = 'rounded-md p-1.5 text-muted hover:bg-surface-2 hover:text-text'

function Icon({ d }: { d: string }) {
  return (
    <svg
      viewBox="0 0 24 24"
      className="size-4"
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden
    >
      <path d={d} />
    </svg>
  )
}
const DOWNLOAD = 'M12 4v11m-5-5 5 5 5-5M5 20h14'
const REMOVE = 'M6 6l12 12M18 6 6 18'

/** A theme as a file to keep or share. */
function download(theme: object, name: string) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(theme, null, 2) + '\n'], { type: 'application/json' }))
  const a = document.createElement('a')
  a.href = url
  a.download = `${name}.json`
  a.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

/**
 * The person's own themes (Settings → Common → Theme): upload one, see it on the page, keep it
 * or not. A file is checked before anything is shown (readTheme: its size, that it's JSON, every
 * field), and the server checks it again before it keeps it. A theme is only ever settings: the
 * app writes the CSS from them (themes/compile.ts), so nothing in a file can run.
 */
export function OwnThemes() {
  const me = useMe()
  const save = useSetPreferences()
  const [style, setStyle] = useStyle()
  const mine = (me.data?.preferences?.themes ?? []) as ThemeDefinition[]
  const keeps = Boolean(me.data?.preferences?.theme)
  const file = useRef<HTMLInputElement>(null)
  const [trying, setTrying] = useState<ThemeDefinition | null>(null)
  const [problems, setProblems] = useState<string[]>([])

  // (Back to the chosen style if the page is left mid-try.)
  useEffect(() => () => previewStyle(null), [])

  const read = async (f: File | undefined) => {
    setProblems([])
    if (!f) return
    if (f.size > MAX_THEME_BYTES) return setProblems([`A theme is at most ${MAX_THEME_BYTES / 1024} KB: this isn’t one`])
    const checked = readTheme(await f.text())
    if (checked.problems) return setProblems(checked.problems)
    const theme = checked.theme
    if (BUILT_IN_IDS.includes(theme.id)) return setProblems([`Its id, “${theme.id}”, is one of the app’s own: give it another`])
    if (mine.length >= MAX_THEMES && !mine.some((t) => t.id === theme.id))
      return setProblems([`You can keep ${MAX_THEMES} themes: remove one to make room`])
    setTrying(theme)
    previewStyle(theme)
  }

  const keep = (theme: ThemeDefinition) => {
    // (One with the same id is replaced: a newer version of it.)
    const themes = [...mine.filter((t) => t.id !== theme.id), theme]
    save.mutate(
      { themes, ...(keeps ? { style: theme.id } : {}) },
      {
        onSuccess: () => {
          setOwnThemes(themes)
          setStyle(theme.id)
          setTrying(null)
        },
        onError: () => {
          previewStyle(null)
          setTrying(null)
          setProblems(['The server turned it down: it may be from a newer version of the app'])
        },
      },
    )
  }

  const cancel = () => {
    previewStyle(null)
    setTrying(null)
  }

  const remove = (id: string) => {
    const themes = mine.filter((t) => t.id !== id)
    const wasOn = style === id
    save.mutate({ themes, ...(wasOn && keeps ? { style: 'soft' } : {}) }, { onSuccess: () => setOwnThemes(themes) })
    if (wasOn) setStyle('soft')
  }

  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between gap-2">
        <p className="text-xs font-semibold uppercase tracking-wider text-muted">Your own styles</p>
        <div className="flex items-center gap-1">
          <Tooltip content="Pop as a file, to start a theme from">
            <button type="button" aria-label="Download Pop as a starting point" onClick={() => download(pop, 'pop')} className={icon}>
              <Icon d={DOWNLOAD} />
            </button>
          </Tooltip>
          <button
            type="button"
            onClick={() => file.current?.click()}
            className="pop-outline rounded-lg border border-border px-3 py-1 text-sm hover:bg-surface-2"
          >
            Upload a theme
          </button>
          <input
            ref={file}
            type="file"
            accept=".json,application/json"
            className="sr-only"
            tabIndex={-1}
            aria-hidden
            onChange={(e) => {
              void read(e.target.files?.[0])
              // (The same file again, after a fix, is a change too.)
              e.target.value = ''
            }}
          />
        </div>
      </div>

      {trying && (
        <div className="pop-card rounded-lg border border-accent bg-surface-2 p-3" role="status">
          <Named theme={trying}>
            <span className="text-xs text-muted">On the page now, to try</span>
          </Named>
          <div className="mt-2 flex gap-2">
            <button
              type="button"
              disabled={save.isPending}
              onClick={() => keep(trying)}
              className="rounded-lg bg-accent px-3 py-1.5 text-sm font-medium text-on-accent disabled:opacity-60"
            >
              Keep it
            </button>
            <button
              type="button"
              onClick={cancel}
              className="pop-outline rounded-lg border border-border px-3 py-1.5 text-sm hover:bg-surface"
            >
              Cancel
            </button>
          </div>
        </div>
      )}

      {problems.length > 0 && (
        <div className="rounded-lg border border-danger/50 p-3 text-xs" role="alert">
          <p className="font-medium text-danger">That theme can’t be used:</p>
          <ul className="mt-1 list-disc space-y-0.5 pl-4 text-muted">
            {problems.slice(0, 6).map((p) => (
              <li key={p}>{p}</li>
            ))}
            {problems.length > 6 && <li>and {problems.length - 6} more</li>}
          </ul>
        </div>
      )}

      {mine.length > 0 ? (
        <ul className="divide-y divide-border">
          {mine.map((t) => (
            <li key={t.id} className="flex items-center gap-2 py-1.5">
              <Named theme={t} />
              <Tooltip content="Download it">
                <button type="button" aria-label={`Download ${t.name}`} onClick={() => download(t, t.id)} className={icon}>
                  <Icon d={DOWNLOAD} />
                </button>
              </Tooltip>
              <Tooltip content="Remove it">
                <button type="button" aria-label={`Remove ${t.name}`} onClick={() => remove(t.id)} className={`${icon} hover:text-danger`}>
                  <Icon d={REMOVE} />
                </button>
              </Tooltip>
            </li>
          ))}
        </ul>
      ) : (
        !trying && (
          <p className="text-xs text-muted">
            A theme is a small file of settings: corners, lines, shadows, outlines and colours. It’s checked before it’s used.
          </p>
        )
      )}
    </div>
  )
}

/** A theme's name, with its author and description (as text, only ever). */
function Named({ theme, children }: { theme: ThemeDefinition; children?: ReactNode }) {
  return (
    <div className="min-w-0 flex-1">
      <p className="truncate text-sm font-medium">
        {theme.name}
        {theme.author && <span className="font-normal text-muted"> by {theme.author}</span>}
      </p>
      {theme.description && <p className="truncate text-xs text-muted">{theme.description}</p>}
      {children}
    </div>
  )
}
