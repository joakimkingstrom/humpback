import { focusOpener } from '../focus'
import { useEffect, useId, useRef, useState } from 'react'
import { Link } from 'react-router'
import { usePlayerSettings, useSetPreferences, useShowShared } from '../api/hooks'
import { useActiveLibrary } from '../api/library'
import { useSharedLibraries } from '../api/federation'
import { useShowMyLibrary } from '../api/myLibrary'
import { navMenuItem, navMenuPanel, navOutlinePill } from './looks'
import { Tooltip } from './Tooltip'
import { Card, Help } from './ui'
import { Switch } from './Switch'
import { ColorPicker } from './controls'
import type { Schemas } from '../api/client'

type Choice = { value: string; label: string; group?: string }

/** Which kind a choice is: My library, this server's, everything, or a friend's library. */
const kindOf = (value: string) => (value === 'all' || value === 'my' || value === 'server' ? value : 'friend')

/** A choice's icon colour (Settings → Play → Layout): Everything's and a friend's as set,
 * else the text colour (Everything) or the accent (a friend's); My library and This server never have one. */
function whoseColour(value: string, colours: Record<string, string> | undefined): string | undefined {
  if (value === 'my' || value === 'server') return undefined
  return colours?.[value] ?? (value === 'all' ? undefined : 'var(--color-accent)')
}

/** Filled in: two people for everything, one for My library or a friend's (told apart by
 * colour: your own never has one), and a server for this one's. */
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
      <g fill="currentColor" stroke="currentColor" strokeWidth={1.5} strokeLinecap="round" strokeLinejoin="round">
        {kind === 'server' ? (
          <path fillRule="evenodd" d="M3 3.2h10v3.6H3ZM3 9.2h10v3.6H3ZM5.2 4.6v.8h.8v-.8ZM5.2 10.6v.8h.8v-.8Z" strokeWidth={1.2} />
        ) : kind === 'all' ? (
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
            <path d="M3.5 13.2c.5-2.4 2.3-3.7 4.5-3.7s4 1.3 4.5 3.7Z" />
          </>
        )}
      </g>
    </svg>
  )
}

/** Whose music the library shows: My library (once there is one), all of this server's,
 * everything with the libraries shared with you, or one friend's. The choices, the one chosen,
 * and choosing. */
function useWhose(server: Schemas['LibraryOut']) {
  const show = useShowShared(server.id)
  const showMine = useShowMyLibrary(server.id)
  const shared = useSharedLibraries()
  const sharing = Boolean(server.shared) && server.shared !== 'none'
  const friends = sharing ? (shared.data?.libraries ?? []).filter((l) => l.accepted) : []
  const current = server.my_library_on
    ? 'my'
    : !sharing || server.shared === 'mine'
      ? 'server'
      : server.shared_friend != null
        ? `friend-${server.shared_friend}`
        : 'all'
  // (The choice shows at once; the answer settles it.)
  const asked = show.variables
  const value = showMine.isPending
    ? showMine.variables
      ? 'my'
      : 'server'
    : show.isPending && asked
      ? !asked.shown
        ? 'server'
        : asked.friend != null
          ? `friend-${asked.friend}`
          : 'all'
      : current
  const options: Choice[] = [
    ...(server.my_library_made ? [{ value: 'my', label: 'My library' }] : []),
    { value: 'server', label: 'This server' },
    ...(sharing ? [{ value: 'all', label: 'Everything' }] : []),
    ...friends.map((f) => ({ value: `friend-${f.peer_id}`, label: f.server, group: 'Friends' })),
  ]
  const choose = (v: string) => {
    if (v === value) return
    if (v === 'my') showMine.mutate(true)
    else if (v === 'server' && server.my_library_on) showMine.mutate(false)
    else if (v === 'server') show.mutate({ shown: false })
    else if (v === 'all') show.mutate({ shown: true })
    else show.mutate({ shown: true, friend: Number(v.slice('friend-'.length)) })
  }
  return { value, options, choose }
}

/** Which library to browse and play from, in the header beside its pages, looking like them.
 * `compact`: its icon alone, for a phone. */
export function HeaderWhoseMusic({ compact = false }: { compact?: boolean }) {
  const { active } = useActiveLibrary()
  if (!active) return null
  return <NavWhose server={active} compact={compact} />
}

function NavWhose({ server, compact }: { server: Schemas['LibraryOut']; compact: boolean }) {
  const whose = useWhose(server)
  const [open, setOpen] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!open) return
    const away = (e: PointerEvent) => {
      if (!box.current?.contains(e.target as Node)) setOpen(false)
    }
    const key = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return
      focusOpener(box.current)
      setOpen(false)
    }
    document.addEventListener('pointerdown', away, true)
    document.addEventListener('keydown', key)
    return () => {
      document.removeEventListener('pointerdown', away, true)
      document.removeEventListener('keydown', key)
    }
  }, [open])
  const settings = usePlayerSettings()
  const chosen = whose.options.find((o) => o.value === whose.value) ?? whose.options.find((o) => o.value === 'server')!
  const names = !compact && (settings.whose_names ?? true)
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
      {/* (Its name only where the header has room for it and the search.) */}
      {names && <span className="max-xl:hidden">{chosen.label}</span>}
      <svg viewBox="0 0 12 12" className={`size-3 opacity-60 transition-transform ${open ? 'rotate-180' : ''}`} aria-hidden>
        <path d="M2.5 4.5 6 8l3.5-3.5" fill="none" stroke="currentColor" strokeWidth={1.6} strokeLinecap="round" />
      </svg>
    </button>
  )
  return (
    // (Set apart from the pages before it: it isn't one of them.)
    <div ref={box} className={`relative ${compact ? '' : 'ml-1 xl:ml-4'}`}>
      {names ? button : <Tooltip content={chosen.label}>{button}</Tooltip>}
      {open && (
        // (pt-1.5, as the other menus have it.)
        <div className={`absolute top-full z-40 pt-1.5 ${compact ? 'max-sm:fixed max-sm:left-4 max-sm:top-12 right-0' : 'left-0'}`}>
          <div role="menu" aria-label="Whose music" className={navMenuPanel}>
            {whose.options.map((o, i) => (
              <div key={o.value}>
                {o.group && whose.options[i - 1]?.group !== o.group && (
                  <p className="px-3 pb-0.5 pt-1.5 text-xs font-semibold text-muted">{o.group}</p>
                )}
                <button
                  type="button"
                  role="menuitemradio"
                  aria-checked={o.value === whose.value}
                  onClick={() => {
                    whose.choose(o.value)
                    focusOpener(box.current)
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
            {!server.my_library_made && (
              <Link
                to="/library/mine"
                role="menuitem"
                onClick={() => setOpen(false)}
                className={`flex items-center gap-2 whitespace-nowrap ${navMenuItem(false)}`}
              >
                <svg viewBox="0 0 16 16" className="size-4 shrink-0" aria-hidden>
                  <path d="M8 3v10M3 8h10" fill="none" stroke="currentColor" strokeWidth={1.8} strokeLinecap="round" />
                </svg>
                Create a library of my own
              </Link>
            )}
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

/** Settings → Play → Layout: the library switch in the header, names beside its icons or not,
 * and the icons' colours. Only with a library shared with you (nothing to colour without one). */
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
            <Help text="In the header: each choice’s name beside its icon. Off: the icon alone, with the name in its tooltip.">
              Names beside the icons
            </Help>
          </span>
          <Switch on={settings.whose_names ?? true} onChange={(whose_names) => put({ whose_names })} label="Names beside the icons" />
        </div>
        <div className="space-y-3">
          <p className="text-[13px] font-semibold text-muted">
            <Help text="My library and This server always use the text colour.">Icon colours</Help>
          </p>
          {colourRow('all', 'Everything', themeHex('--color-text', '#eaf4f4'))}
          {friends.map((f) => colourRow(`friend-${f.peer_id}`, f.server, themeHex('--color-accent', '#4fd1c5')))}
        </div>
      </div>
    </Card>
  )
}
