import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { useLocation, useNavigate } from 'react-router'
import { usePlayerSettings } from '../api/hooks'
import { imageUrl, useSongVersions } from '../api/library'
import { stationPicture } from '../api/radio'
import { playTrack, stopAudio, unlockAudio, useAudio } from '../audio'
import { usePlayer } from '../player/engine'
import { pinFor, usePins } from '../player/pins'
import { closeQuickMenu, menuItems, openQuickMenu, useOpenMenu, type MenuTarget, type Open } from '../player/quickMenu'
import { SongVersions } from './SongVersions'
import { ShareDialog } from './ShareDialog'
import { useSharing } from '../api/sharing'

/** A "…" button that opens the menu (1-tap mode; none in 2-tap). */
export function MoreButton({ target, className = '' }: { target: MenuTarget; className?: string }) {
  const { tap } = usePlayerSettings()
  if (tap === 'two') return null
  return (
    <button
      type="button"
      aria-label={`More for ${target.title}`}
      aria-haspopup="menu"
      onClick={(e) => {
        e.preventDefault()
        e.stopPropagation()
        openQuickMenu(target, e.currentTarget)
      }}
      className={`flex size-8 items-center justify-center rounded-full text-muted hover:bg-surface-2 hover:text-text ${className}`}
    >
      <svg viewBox="0 0 24 24" className="size-[18px]" fill="currentColor" aria-hidden>
        <circle cx="5" cy="12" r="1.8" />
        <circle cx="12" cy="12" r="1.8" />
        <circle cx="19" cy="12" r="1.8" />
      </svg>
    </button>
  )
}

// --- the menu ---------------------------------------------------------------------------------

/** The one menu (in the layout). */
export function QuickMenu() {
  const current = useOpenMenu()
  const [versionsOf, setVersionsOf] = useState<{ serverId: number; key: number; title: string } | null>(null)
  const [shareOf, setShareOf] = useState<Shared | null>(null)
  return (
    <>
      {current && <Menu key={`${current.x},${current.y},${current.target.title}`} at={current} onVersions={setVersionsOf} onShare={setShareOf} />}
      {versionsOf && <SongVersions serverId={versionsOf.serverId} ratingKey={versionsOf.key} title={versionsOf.title} onClose={() => setVersionsOf(null)} />}
      {shareOf && <ShareDialog {...shareOf} onClose={() => setShareOf(null)} />}
    </>
  )
}

type Shared = { serverId: number; kind: 'album' | 'song'; ratingKey: number; title: string; subtitle?: string | null }

function Menu({ at, onVersions, onShare }: { at: Open; onVersions: (v: { serverId: number; key: number; title: string }) => void; onShare: (s: Shared) => void }) {
  const t = at.target
  const box = useRef<HTMLDivElement>(null)
  const navigate = useNavigate()
  const { pathname } = useLocation()
  const player = usePlayer()
  const versions = useSongVersions(t.serverId, t.kind === 'song' ? t.key : null)
  const { sidebar } = usePlayerSettings()
  const pins = usePins()
  const pin = pinFor(t)
  const sharing = useSharing()
  const audio = useAudio()
  const previewing = t.kind === 'song' && audio.key === `track:${t.serverId}:${t.key}` && audio.status !== 'idle'
  const items = menuItems(t, {
    share:
      sharing.data?.enabled && (t.kind === 'album' || t.kind === 'song')
        ? () => onShare({ serverId: t.serverId, kind: t.kind === 'album' ? 'album' : 'song', ratingKey: t.key, title: t.title, subtitle: t.artist })
        : undefined,
    mix: sharing.data?.enabled && t.kind === 'playlist' ? (kind) => navigate(`/play/mixtape/${t.id}?kind=${kind}`) : undefined,
    pinned: pin ? pins.isPinned(pin) : false,
    togglePin: sidebar && pin ? () => pins.toggle(pin) : undefined,
    playing: player.status !== 'idle' && player.serverId === t.serverId,
    path: pathname,
    versions: (versions.data?.versions.length ?? 0) > 1,
    preview: t.kind === 'song' ? () => (previewing ? stopAudio() : (unlockAudio(), void playTrack(t.serverId, t.key))) : undefined,
    previewing,
    go: (to) => navigate(to),
    showVersions: () => t.kind === 'song' && onVersions({ serverId: t.serverId, key: t.key, title: t.title }),
  })

  // On screen, near where it was opened; the first item focused (arrow keys move).
  useLayoutEffect(() => {
    const el = box.current
    if (!el) return
    const { width, height } = el.getBoundingClientRect()
    el.style.left = `${Math.max(8, Math.min(at.x, window.innerWidth - width - 8))}px`
    el.style.top = `${Math.max(8, at.y + height > window.innerHeight - 8 ? at.y - height - 8 : at.y)}px`
    el.style.visibility = 'visible'
    el.querySelector<HTMLButtonElement>('[role=menuitem]')?.focus()
  }, [at, items.length])
  useEffect(() => {
    const away = (e: PointerEvent) => {
      if (!box.current?.contains(e.target as Node)) closeQuickMenu()
    }
    const key = (e: KeyboardEvent) => {
      if (e.key === 'Escape') closeQuickMenu()
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault()
        const all = [...(box.current?.querySelectorAll<HTMLButtonElement>('[role=menuitem]') ?? [])]
        const i = all.indexOf(document.activeElement as HTMLButtonElement)
        all[(i + (e.key === 'ArrowDown' ? 1 : -1) + all.length) % all.length]?.focus()
      }
    }
    document.addEventListener('pointerdown', away, true)
    document.addEventListener('keydown', key)
    window.addEventListener('resize', closeQuickMenu)
    return () => {
      document.removeEventListener('pointerdown', away, true)
      document.removeEventListener('keydown', key)
      window.removeEventListener('resize', closeQuickMenu)
    }
  }, [])

  // Its picture: a station's own, a playlist's image (already an address of ours), or Plex's.
  const thumb =
    t.kind === 'radio'
      ? stationPicture(t.serverId, t.station, 96)
      : 'thumb' in t && t.thumb
        ? t.thumb.startsWith('/api/')
          ? t.thumb
          : imageUrl(t.serverId, t.thumb, 96)
        : null
  const sub =
    t.kind === 'album'
      ? (t.artist ?? 'Album')
      : t.kind === 'song'
        ? [t.artist, t.album].filter(Boolean).join(' · ') || 'Song'
        : t.kind === 'artist'
          ? 'Artist'
          : t.kind === 'playlist'
            ? 'Playlist'
            : t.kind === 'radio'
              ? 'Your station'
              : 'Radio'
  return (
    <div
      ref={box}
      role="menu"
      aria-label={t.title}
      className="fixed z-50 w-64 rounded-xl border border-border bg-surface p-1.5 text-sm shadow-2xl"
      style={{ visibility: 'hidden', left: 0, top: 0 }}
    >
      <div className="mb-1 flex min-w-0 items-center gap-2.5 border-b border-border px-1.5 pb-2 pt-1">
        {thumb ? (
          <img src={thumb} alt="" className={`size-10 shrink-0 object-cover ${t.kind === 'artist' ? 'rounded-full' : 'rounded'}`} />
        ) : (
          // (Plex's own radios have no picture: a radio's sign.)
          <span className="flex size-10 shrink-0 items-center justify-center rounded bg-surface-2 text-muted" aria-hidden>
            {(t.kind === 'station' || t.kind === 'radio') && (
              <svg viewBox="0 0 24 24" className="size-5" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" aria-hidden>
                <path d="M12 12m-2 0a2 2 0 1 0 4 0a2 2 0 1 0-4 0M16.2 7.8a6 6 0 0 1 0 8.4M7.8 16.2a6 6 0 0 1 0-8.4M19 5a10 10 0 0 1 0 14M5 19A10 10 0 0 1 5 5" />
              </svg>
            )}
          </span>
        )}
        <div className="min-w-0">
          <b className="block truncate font-semibold">{t.title}</b>
          <span className="block truncate text-xs text-muted">{sub}</span>
        </div>
      </div>
      {items.map((item) => (
        <Item
          key={item.id}
          icon={item.icon}
          onClick={() => {
            closeQuickMenu()
            void item.action()
          }}
        >
          {item.label}
        </Item>
      ))}
    </div>
  )
}

function Item({ icon, onClick, children }: { icon: string; onClick: () => void; children: ReactNode }) {
  return (
    <button
      type="button"
      role="menuitem"
      onClick={onClick}
      className="flex w-full items-center gap-2.5 rounded-lg px-2 py-1.5 text-left outline-none hover:bg-surface-2 focus-visible:bg-surface-2"
    >
      <svg viewBox="0 0 24 24" className="size-[17px] shrink-0 text-muted" fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" aria-hidden>
        <path d={icon} />
      </svg>
      {children}
    </button>
  )
}
