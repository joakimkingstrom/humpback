import { useEffect, useRef, useState } from 'react'
import { useShowShared } from '../api/hooks'
import { useActiveLibrary } from '../api/library'
import { useSharedLibraries } from '../api/federation'
import { navMenuItem, navMenuPanel, navSwitchClass } from './looks'
import { Select } from './Select'
import type { Schemas } from '../api/client'

type Choice = { value: string; label: string; group?: string }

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
    { value: 'all', label: 'Everything' },
    { value: 'mine', label: 'Only mine' },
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
  if (!whose) return null
  const chosen = whose.options.find((o) => o.value === whose.value) ?? whose.options[0]
  return (
    <div ref={box} className="relative">
      <button
        type="button"
        aria-label="Whose music"
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
        className={navSwitchClass(open)}
      >
        <svg viewBox="0 0 16 16" className="size-4" aria-hidden>
          <g fill="none" stroke="currentColor" strokeWidth={1.4} strokeLinecap="round">
            <circle cx="6" cy="5.5" r="2.2" />
            <path d="M2 13c.4-2.2 2-3.4 4-3.4s3.6 1.2 4 3.4" />
            <path d="M10.6 3.6a2.1 2.1 0 1 1 .4 4M11.6 9.8c1.3.3 2.2 1.5 2.4 3.2" />
          </g>
        </svg>
        <span className="inline-flex items-center gap-1">
          {chosen.label}
          <svg viewBox="0 0 12 12" className={`size-3 opacity-60 transition-transform ${open ? 'rotate-180' : ''}`} aria-hidden>
            <path d="M2.5 4.5 6 8l3.5-3.5" fill="none" stroke="currentColor" strokeWidth={1.6} strokeLinecap="round" />
          </svg>
        </span>
      </button>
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
                  {o.label}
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
