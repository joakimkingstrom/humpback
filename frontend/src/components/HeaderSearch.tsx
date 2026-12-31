import { useEffect, useId, useRef, useState, type KeyboardEvent } from 'react'
import { useNavigate } from 'react-router'
import type { Schemas } from '../api/client'
import { useActiveLibrary, useLibrarySearch } from '../api/library'
import { Artwork } from './library'
import { menuProps, type MenuTarget } from '../player/quickMenu'
import { fieldFrame, iconButton } from './looks'
import { SwitchRow } from './Switch'
import { useMe } from '../api/hooks'
import { AddToMine } from '../myLibrary/AddToMine'

type Hit = Schemas['SearchHit'] & { kind: 'artist' | 'album' | 'song' }

const GROUPS: [keyof Schemas['LibrarySearchOut'], Hit['kind'], string][] = [
  ['artists', 'artist', 'Artists'],
  ['albums', 'album', 'Albums'],
  ['songs', 'song', 'Tracks'],
]

function hrefOf(hit: Hit): string {
  if (hit.kind === 'artist') return `/library/artists/${hit.item_key}`
  if (hit.kind === 'album') return `/library/albums/${hit.item_key}`
  return hit.album_item_key ? `/library/albums/${hit.album_item_key}` : '/library'
}

/** Its quick menu (a right click, or a hold). */
function targetOf(hit: Hit, libraryId: number): MenuTarget {
  if (hit.kind === 'artist') return { kind: 'artist', libraryId, key: hit.item_key, title: hit.title, thumb: hit.thumb }
  if (hit.kind === 'album') return { kind: 'album', libraryId, key: hit.item_key, title: hit.title, artist: hit.subtitle, thumb: hit.thumb }
  return {
    kind: 'song',
    libraryId,
    key: hit.item_key,
    title: hit.title,
    artist: hit.subtitle,
    albumKey: hit.album_item_key,
    thumb: hit.thumb,
  }
}

function useDebounced(value: string, ms: number): string {
  const [debounced, setDebounced] = useState(value)
  useEffect(() => {
    const timer = window.setTimeout(() => setDebounced(value), ms)
    return () => window.clearTimeout(timer)
  }, [value, ms])
  return debounced
}

/** Whose it is: an artist's own name, or the first of what's under an album or a track. */
const artistOf = (hit: Hit) => (hit.kind === 'artist' ? hit.title : (hit.subtitle?.split(' · ')[0] ?? hit.title))

/** The search field and its results (a listbox under it): ↑ ↓ move, Enter opens the one
 * picked (the first when none is), Escape closes. */
function SearchField({ autoFocus = false, onDone, className = '' }: { autoFocus?: boolean; onDone?: () => void; className?: string }) {
  const { active } = useActiveLibrary()
  const navigate = useNavigate()
  const id = useId()
  const [text, setText] = useState('')
  const [open, setOpen] = useState(false)
  const [at, setAt] = useState(0)
  const root = useRef<HTMLDivElement>(null)
  const q = useDebounced(text.trim(), 200)
  // With friends' libraries as part of this one: only your own music to start with (as your
  // preference says), friends' too when ticked, for as long as the page is open.
  const widenable = active?.shared === 'all' && active.shared_friend == null
  const preferred = useMe().data?.preferences?.search_shared ?? false
  const [widened, setWidened] = useState<boolean | null>(null)
  const friendsToo = widened ?? preferred
  // With My library on: only what's in it, or all of the server's for as long as it's open.
  const mine = active?.my_library_on === true
  const [whole, setWhole] = useState(false)
  const found = useLibrarySearch(active?.id ?? null, q, widenable ? friendsToo : undefined, mine && whole)
  const hits: Hit[] = found.data ? GROUPS.flatMap(([key, kind]) => found.data![key].map((h) => ({ ...h, kind }))) : []
  const shown = open && q.length > 0 && text.trim().length > 0

  const [wasOpen, setWasOpen] = useState(open)
  if (open !== wasOpen) {
    setWasOpen(open)
    if (!open) setWhole(false)
  }

  useEffect(() => {
    if (!open) return
    const away = (e: PointerEvent) => {
      if (!root.current?.contains(e.target as Node)) setOpen(false)
    }
    document.addEventListener('pointerdown', away)
    return () => document.removeEventListener('pointerdown', away)
  }, [open])

  const go = (hit: Hit | undefined) => {
    if (!hit) return
    navigate(hrefOf(hit))
    setText('')
    setOpen(false)
    onDone?.()
  }
  const keys = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault()
      setOpen(true)
      if (hits.length) setAt((i) => (i + (e.key === 'ArrowDown' ? 1 : hits.length - 1)) % hits.length)
    } else if (e.key === 'Enter') {
      e.preventDefault()
      go(hits[at] ?? hits[0])
    } else if (e.key === 'Escape') {
      if (text) setText('')
      else onDone?.()
      setOpen(false)
    }
  }

  return (
    <div ref={root} className={`relative ${className}`}>
      <input
        type="search"
        role="combobox"
        aria-label="Search the library"
        aria-expanded={shown}
        aria-controls={`${id}-list`}
        aria-activedescendant={shown && hits[at] ? `${id}-${at}` : undefined}
        aria-autocomplete="list"
        autoFocus={autoFocus}
        placeholder={mine ? 'Search my library' : 'Search'}
        value={text}
        onChange={(e) => {
          setText(e.target.value)
          setAt(0)
          setOpen(true)
        }}
        onFocus={() => setOpen(true)}
        onKeyDown={keys}
        className={`w-full ${fieldFrame} px-3 py-1.5 text-sm`}
      />
      {shown && (
        <div
          data-no-drag
          className="absolute right-0 top-full z-30 mt-2 flex max-h-[70vh] w-full min-w-72 flex-col rounded-2xl border border-border glass bg-surface text-sm shadow-lg"
        >
          <div id={`${id}-list`} role="listbox" aria-label="Search results" className="min-h-0 overflow-y-auto p-2">
            {found.isPending ? (
              <p className="px-2 py-1.5 text-muted">Searching…</p>
            ) : hits.length === 0 ? (
              <p className="px-2 py-1.5 text-muted">{mine && !whole ? 'Nothing called that in your library.' : 'Nothing called that.'}</p>
            ) : (
              GROUPS.map(([key, kind, label]) => {
                const group = hits.filter((h) => h.kind === kind)
                if (group.length === 0) return null
                return (
                  <div key={key} role="group" aria-label={label}>
                    <p className="px-2 pb-1 pt-2 text-[13px] font-semibold text-muted">{label}</p>
                    {group.map((hit) => {
                      const i = hits.indexOf(hit)
                      const menu = active ? menuProps(targetOf(hit, active.id)) : null
                      return (
                        <div
                          key={`${kind}-${hit.item_key}`}
                          id={`${id}-${i}`}
                          role="option"
                          aria-selected={i === at}
                          data-click="open"
                          {...menu}
                          onContextMenu={(e) => {
                            menu?.onContextMenu(e)
                            setOpen(false)
                          }}
                          onPointerDown={(e) => {
                            e.preventDefault()
                            menu?.onPointerDown(e)
                          }}
                          onClick={() => go(hit)}
                          onPointerEnter={() => setAt(i)}
                          className={`flex cursor-pointer items-center gap-2 rounded-lg px-2 py-1.5 ${i === at ? 'bg-surface-2' : ''}`}
                        >
                          {active && (
                            <Artwork
                              libraryId={active.id}
                              path={hit.thumb}
                              title={hit.title}
                              size={96}
                              round={kind === 'artist'}
                              className="size-8 shrink-0"
                            />
                          )}
                          <span className="min-w-0 flex-1">
                            <span className="block truncate">{hit.title}</span>
                            {(hit.subtitle || hit.in_my_library === false) && (
                              <span className="block truncate text-xs text-muted">
                                {[hit.subtitle, hit.in_my_library === false && 'Not in my library'].filter(Boolean).join(' · ')}
                              </span>
                            )}
                          </span>
                          {active && hit.in_my_library === false && hit.artist_item_key != null && (
                            <AddToMine libraryId={active.id} artist={hit.artist_item_key} name={artistOf(hit)} />
                          )}
                        </div>
                      )
                    })}
                  </div>
                )
              })
            )}
          </div>
          {mine && (
            <div className="border-t border-border px-4 py-2.5 text-xs">
              <SwitchRow label="The whole server" on={whole} onChange={setWhole} />
            </div>
          )}
          {widenable && (
            <div className="border-t border-border px-4 py-2.5 text-xs">
              <SwitchRow label="Friends’ libraries too" on={friendsToo} onChange={setWidened} />
            </div>
          )}
        </div>
      )}
    </div>
  )
}

/** The header's library search: a field on wide screens; on narrower ones and phones an icon that opens a
 * full-width field. */
export function HeaderSearch() {
  const [phoneOpen, setPhoneOpen] = useState(false)
  return (
    <>
      <SearchField className="hidden min-w-28 max-w-96 flex-1 min-[1120px]:block" />
      <button
        type="button"
        aria-label="Search"
        title="Search"
        onClick={() => setPhoneOpen(true)}
        className={`${iconButton} min-[1120px]:hidden`}
      >
        <svg viewBox="0 0 24 24" className="size-5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" aria-hidden>
          <circle cx="11" cy="11" r="6.5" />
          <path d="M16 16l4.5 4.5" />
        </svg>
      </button>
      {phoneOpen && (
        <div className="fixed inset-x-0 top-0 z-30 flex items-start gap-2 border-b border-border bg-bg p-3 pt-[calc(env(safe-area-inset-top)+0.75rem)] min-[1120px]:hidden">
          <SearchField autoFocus onDone={() => setPhoneOpen(false)} className="flex-1" />
          <button type="button" onClick={() => setPhoneOpen(false)} className="rounded-lg px-2 py-1.5 text-sm text-muted hover:text-text">
            Close
          </button>
        </div>
      )}
    </>
  )
}
