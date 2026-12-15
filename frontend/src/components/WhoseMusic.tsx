import { useEffect, useId, useRef, useState } from 'react'
import { usePlayerSettings, useSetPreferences, useShowShared } from '../api/hooks'
import { useActiveLibrary } from '../api/library'
import { useSharedLibraries } from '../api/federation'
import { navMenuItem, navMenuPanel, navOutlinePill } from './looks'
import { Select } from './Select'
import { Tooltip } from './Tooltip'
import { Card, Help } from './ui'
import { Switch } from './Switch'
import { ColorPicker } from './controls'
import type { Schemas } from '../api/client'

type Choice = { value: string; label: string; group?: string }

/** Which of the three a choice is: everything, your own music, or a friend's library. */
const kindOf = (value: string) => (value === 'all' ? 'all' : value === 'mine' ? 'mine' : 'friend')

/** A choice's icon colour (Settings → Play → Layout): Everything's and a friend's as set,
 * else the text colour (Everything) or the accent (a friend's); Only mine never has one. */
function whoseColour(value: string, colours: Record<string, string> | undefined): string | undefined {
  if (value === 'mine') return undefined
  return colours?.[value] ?? (value === 'all' ? undefined : 'var(--color-accent)')
}

/** Two people for everything and one for a friend's, both filled in; one outlined for your
 * own music. */
export function WhoseIcon({ value, colour }: { value: string; colour?: string }) {
  const kind = kindOf(value)
  // (The person behind is cut back around the one in front, so the two stay apart.)
  const gap = `whose-gap-${useId().replace(/[^a-zA-Z0-9]/g, '')}`
  return (
    <svg viewBox="0 0 16 16" className="size-4 shrink-0" style={colour ? { color: colour } : undefined} aria-hidden>
      {kind === 'all' && (
        <mask id={gap}>
          <rect width="16" height="16" fill="white" />
          <g fill="black" stroke="black" strokeWidth={3.5} strokeLinejoin="round">
            <circle cx="6" cy="5.5" r="2.2" />
            <path d="M2 13c.4-2.2 2-3.4 4-3.4s3.6 1.2 4 3.4Z" />
          </g>
        </mask>
      )}
      <g
        fill={kind === 'mine' ? 'none' : 'currentColor'}
        stroke="currentColor"
        strokeWidth={1.5}
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        {kind === 'all' ? (
          <>
            <circle cx="6" cy="5.5" r="2.2" />
            <path d="M2 13c.4-2.2 2-3.4 4-3.4s3.6 1.2 4 3.4Z" />
            <g mask={`url(#${gap})`}>
              <circle cx="10.8" cy="5" r="2" />
              <path d="M8 12.6c.4-2 1.9-3.1 3.6-3.1s2.9 1.1 3.2 3.1Z" />
            </g>
          </>
        ) : (
          <>
            <circle cx="8" cy="5.5" r="2.4" />
            <path d={`M3.5 13.2c.5-2.4 2.3-3.7 4.5-3.7s4 1.3 4.5 3.7${kind === 'mine' ? '' : 'Z'}`} />
          </>
        )}
      </g>
    </svg>
  )
}

/** Whose music the library shows, with libraries shared with you: the choices, the one
 * chosen, and choosing. Nothing (null) while none is shared. */
function useWhose(server: Schemas['LibraryOut']) {
  const show = useShowShared(server.id)
  const shared = useSharedLibraries()
  if (!server.shared || server.shared === 'none') return null
  const friends = (shared.data?.libraries ?? []).filter((l) => l.accepted)
  const current = server.shared === 'mine' ? 'mine' : server.shared_friend != null ? `friend-${server.shared_friend}` : 'all'
  // (The choice shows at once; the answer settles it.)
  const asked = show.variables
  const value = show.isPending && asked ? (!asked.shown ? 'mine' : asked.friend != null ? `friend-${asked.friend}` : 'all') : current
  const options: Choice[] = [
    { value: 'mine', label: 'Only mine' },
    { value: 'all', label: 'Everything' },
    ...friends.map((f) => ({ value: `friend-${f.peer_id}`, label: f.server, group: 'Friends' })),
  ]
  const choose = (v: string) => {
    if (v === value) return
    if (v === 'all') show.mutate({ shown: true })
    else if (v === 'mine') show.mutate({ shown: false })
    else show.mutate({ shown: true, friend: Number(v.slice('friend-'.length)) })
  }
  return { value, options, choose }
}

/** With libraries shared with you: everything as one library, only your own music, or one
 * friend's library on its own. */
export function WhoseMusic({ server }: { server: Schemas['LibraryOut'] }) {
  const whose = useWhose(server)
  if (!whose) return null
  return <Select label="Whose music" size="sm" value={whose.value} options={whose.options} onChange={whose.choose} />
}

/** The same choice in Play's header, beside its pages (Settings), looking like them: which
 * library to browse and play from. Only there when a library is shared with you. */
export function HeaderWhoseMusic() {
  const { active } = useActiveLibrary()
  if (!active) return null
  return <NavWhose server={active} />
}

function NavWhose({ server }: { server: Schemas['LibraryOut'] }) {
  const whose = useWhose(server)
  const [open, setOpen] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!open) return
    const away = (e: PointerEvent) => {
      if (!box.current?.contains(e.target as Node)) setOpen(false)
    }
    const key = (e: KeyboardEvent) => e.key === 'Escape' && setOpen(false)
    document.addEventListener('pointerdown', away, true)
    document.addEventListener('keydown', key)
    return () => {
      document.removeEventListener('pointerdown', away, true)
      document.removeEventListener('keydown', key)
    }
  }, [open])
  const settings = usePlayerSettings()
  if (!whose) return null
  const chosen = whose.options.find((o) => o.value === whose.value) ?? whose.options.find((o) => o.value === 'all')!
  const names = settings.whose_names ?? true
  const button = (
    <button
      type="button"
      aria-label="Whose music"
      aria-haspopup="menu"
      aria-expanded={open}
      onClick={() => setOpen(!open)}
      className={`inline-flex ${navOutlinePill(open)}`}
    >
      <WhoseIcon value={chosen.value} colour={whoseColour(chosen.value, settings.whose_colours)} />
      {names && <span>{chosen.label}</span>}
      <svg viewBox="0 0 12 12" className={`size-3 opacity-60 transition-transform ${open ? 'rotate-180' : ''}`} aria-hidden>
        <path d="M2.5 4.5 6 8l3.5-3.5" fill="none" stroke="currentColor" strokeWidth={1.6} strokeLinecap="round" />
      </svg>
    </button>
  )
  return (
    // (Set apart from the pages before it: it isn't one of them.)
    <div ref={box} className="relative ml-4">
      {names ? button : <Tooltip content={chosen.label}>{button}</Tooltip>}
      {open && (
        // (pt-1.5, as the other menus have it.)
        <div className="absolute left-0 top-full z-40 pt-1.5">
          <div role="menu" aria-label="Whose music" className={navMenuPanel}>
            {whose.options.map((o, i) => (
              <div key={o.value}>
                {o.group && whose.options[i - 1]?.group !== o.group && (
                  <p className="px-3 pb-0.5 pt-1.5 text-[11px] font-semibold uppercase tracking-wider text-muted">{o.group}</p>
                )}
                <button
                  type="button"
                  role="menuitemradio"
                  aria-checked={o.value === whose.value}
                  onClick={() => {
                    whose.choose(o.value)
                    setOpen(false)
                  }}
                  className={`flex w-full items-center justify-between gap-3 ${navMenuItem(o.value === whose.value)}`}
                >
                  <span className="flex items-center gap-2">
                    <WhoseIcon value={o.value} colour={whoseColour(o.value, settings.whose_colours)} />
                    {o.label}
                  </span>
                  {o.value === whose.value && (
                    <svg viewBox="0 0 16 16" className="size-3.5 text-accent" aria-hidden>
                      <path
                        d="m3 8.5 3 3 7-7"
                        fill="none"
                        stroke="currentColor"
                        strokeWidth={1.8}
                        strokeLinecap="round"
                        strokeLinejoin="round"
                      />
                    </svg>
                  )}
                </button>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}

/** A colour of the theme's (`--color-text`, `--color-accent`), as hex, for a picker to start from. */
function themeHex(name: string, fallback: string): string {
  const found = getComputedStyle(document.documentElement).getPropertyValue(name).trim().toLowerCase()
  return /^#[0-9a-f]{6}$/.test(found) ? found : fallback
}

/** Settings → Play → Layout: the library switch in Play's header, names beside its icons or
 * not, and the icons' colours. Only with a library shared with you (no switch without one). */
export function WhoseSwitchCard() {
  const settings = usePlayerSettings()
  const save = useSetPreferences()
  const shared = useSharedLibraries()
  const friends = (shared.data?.libraries ?? []).filter((l) => l.accepted)
  if (!friends.length) return null
  const colours = settings.whose_colours ?? {}
  const put = (patch: Partial<typeof settings>) => save.mutate({ player: { ...settings, ...patch } })
  const paint = (value: string, hex: string | null) => {
    const next = { ...colours }
    if (hex) next[value] = hex
    else delete next[value]
    put({ whose_colours: next })
  }
  const colourRow = (value: string, name: string, fallback: string) => (
    <div key={value} className="flex items-center justify-between gap-3 text-sm">
      <span className="flex min-w-0 items-center gap-2">
        <WhoseIcon value={value} colour={whoseColour(value, colours)} />
        <span className="truncate font-medium">{name}</span>
      </span>
      <span className="flex items-center gap-1">
        {colours[value] && (
          <Tooltip content="Back to the usual colour">
            <button
              type="button"
              aria-label={`${name}: back to the usual colour`}
              onClick={() => paint(value, null)}
              className="rounded-md p-1.5 text-muted hover:bg-surface-2 hover:text-text"
            >
              <svg viewBox="0 0 16 16" className="size-4" aria-hidden>
                <path
                  d="M3 8a5 5 0 1 0 1.5-3.6M3 2.5v2.5h2.5"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth={1.5}
                  strokeLinecap="round"
                  strokeLinejoin="round"
                />
              </svg>
            </button>
          </Tooltip>
        )}
        <ColorPicker label={`${name}: icon colour`} value={colours[value] ?? fallback} onChange={(hex) => paint(value, hex)} />
      </span>
    </div>
  )
  return (
    <Card title="Library switch">
      <div className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
          <span className="font-medium">
            <Help text="In Play's header: each choice's name beside its icon. Off: the icon alone, with the name in its tooltip.">
              Names beside the icons
            </Help>
          </span>
          <Switch on={settings.whose_names ?? true} onChange={(whose_names) => put({ whose_names })} label="Names beside the icons" />
        </div>
        <div className="space-y-3">
          <p className="text-xs font-semibold uppercase tracking-wider text-muted">
            <Help text="Only mine always uses the text colour.">Icon colours</Help>
          </p>
          {colourRow('all', 'Everything', themeHex('--color-text', '#eaf4f4'))}
          {friends.map((f) => colourRow(`friend-${f.peer_id}`, f.server, themeHex('--color-accent', '#4fd1c5')))}
        </div>
      </div>
    </Card>
  )
}
