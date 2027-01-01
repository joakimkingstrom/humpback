import { useFocusBack } from '../focus'
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { useLocation, useNavigate } from 'react-router'
import { useMe, usePlayerSettings } from '../api/hooks'
import { useDevPart } from '../devOptions'
import { imageUrl, useActiveLibrary, useArtist, useSongVersions } from '../api/library'
import { useArtistsToChoose, useChooseArtist, useForgetMyLibrary, useMyLibrary, useSaveMyLibrary } from '../api/myLibrary'
import { PATHS } from '../myLibrary/icons'
import { ruleOf, type Choice } from '../myLibrary/rule'
import { useMineByName, type MineDone } from '../myLibrary/byName'
import { useUndoNote } from '../myLibrary/undoNote'
import { andAlike, leftOutText, onlyThem } from '../myLibrary/words'
import { stationPicture } from '../api/radio'
import { playTrack, stopAudio, unlockAudio, useAudio } from '../audio'
import { canEditQueue, setItemRating, showError } from '../player/engine'
import { useOtherPlayers } from '../player/commands'
import { nameOf, onNow, playOn, thisKind, thisName, useControlled, useShownPlayer } from '../player/playingOn'
import { PlayerIcon } from './PlayingOn'
import { useItemRating, useRate } from '../api/ratings'
import { StarRating } from './StarRating'
import { closeNowPlaying } from '../player/nowPlaying'
import { pinFor, usePins } from '../player/pins'
import {
  albumSongs,
  closeQuickMenu,
  menuItems,
  menuProps,
  openQuickMenu,
  useOpenMenu,
  type MenuTarget,
  type Open,
} from '../player/quickMenu'
import { SongVersions } from './SongVersions'
import { CoverDialog } from './Covers'
import { LoudnessDialog } from './LoudnessDialog'
import { MergeDialog } from './MergeDialog'
import { ArtistInfoDialog } from './ArtistInfoDialog'
import { InfoDialog, type InfoOf } from './InfoDialog'
import { LidarrArtistDialog } from './LidarrArtist'
import { useLidarrAvailable } from '../api/lidarr'
import { useMyRequests } from '../api/requests'
import { ShareDialog } from './ShareDialog'
import { useSharing } from '../api/sharing'
import { useQueryClient } from '@tanstack/react-query'
import { errorMessage } from '../api/client'
import { addToPlaylist, newPlaylistOf, playlistKeys, usePlaylists } from '../api/playlists'
import { usePlayMode } from '../player/mode'
import { addToCollection, collectionKeys, newCollection, useCollections, type CollectionKind } from '../api/collections'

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

/** An artist who isn't in the library (a similar one): a click, a right click or a hold
 * opens what you can do (add them to Lidarr, look them up, find gigs). */
export function OutsideArtist({ libraryId, name, className }: { libraryId: number; name: string; className: string }) {
  const target: MenuTarget = { kind: 'outside', libraryId, title: name }
  return (
    <button
      type="button"
      aria-haspopup="menu"
      className={className}
      {...menuProps(target, true)}
      onClick={(e) => openQuickMenu(target, e.currentTarget)}
    >
      {name}
    </button>
  )
}

// --- the menu ---------------------------------------------------------------------------------

/** The one menu (in the layout). */
export function QuickMenu() {
  const current = useOpenMenu()
  const [versionsOf, setVersionsOf] = useState<{ libraryId: number; key: number; title: string } | null>(null)
  const [shareOf, setShareOf] = useState<Shared | null>(null)
  const [lidarrOf, setLidarrOf] = useState<string | null>(null)
  const [coverOf, setCoverOf] = useState<{ libraryId: number; key: number } | null>(null)
  const [loudnessOf, setLoudnessOf] = useState<{ libraryId: number; key: number; title: string } | null>(null)
  const [mergeOf, setMergeOf] = useState<Merging | null>(null)
  const [infoOf, setInfoOf] = useState<InfoOf | null>(null)
  const [artistOf, setArtistOf] = useState<ArtistOf | null>(null)
  const [note, say] = useUndoNote()
  const libraryId = useActiveLibrary().active?.id ?? 0
  const undo = useSaveMyLibrary(libraryId, true)
  const forget = useForgetMyLibrary(libraryId)
  const navigate = useNavigate()
  const { pathname } = useLocation()
  return (
    <>
      {current && (
        <Menu
          key={`${current.x},${current.y},${current.target.title}`}
          at={current}
          onVersions={setVersionsOf}
          onShare={setShareOf}
          onLidarr={setLidarrOf}
          onCover={setCoverOf}
          onLoudness={setLoudnessOf}
          onMerge={setMergeOf}
          onInfo={setInfoOf}
          onArtistInfo={setArtistOf}
          onMine={({ text, before }) => say(text, () => (before ? undo.mutate(before) : forget.mutate()))}
        />
      )}
      {note}
      {infoOf && <InfoDialog key={`${infoOf.albumKey}:${infoOf.trackKey}`} of={infoOf} onClose={() => setInfoOf(null)} />}
      {artistOf && <ArtistInfoDialog libraryId={artistOf.libraryId} artistKey={artistOf.key} onClose={() => setArtistOf(null)} />}
      {coverOf && <CoverDialog libraryId={coverOf.libraryId} trackKey={coverOf.key} onClose={() => setCoverOf(null)} />}
      {loudnessOf && (
        <LoudnessDialog
          libraryId={loudnessOf.libraryId}
          itemKey={loudnessOf.key}
          title={loudnessOf.title}
          onClose={() => setLoudnessOf(null)}
        />
      )}
      {mergeOf && (
        <MergeDialog
          libraryId={mergeOf.libraryId}
          kind={mergeOf.kind}
          itemKey={mergeOf.key}
          title={mergeOf.title}
          onClose={() => setMergeOf(null)}
          // (On the page of the one that went: on to the one kept.)
          onMerged={(kept, away) => {
            const pages = mergeOf.kind === 'artist' ? '/library/artists' : '/library/albums'
            if (pathname === `${pages}/${away}`) void navigate(`${pages}/${kept}`, { replace: true })
          }}
        />
      )}
      {lidarrOf && <LidarrArtistDialog name={lidarrOf} onClose={() => setLidarrOf(null)} />}
      {versionsOf && (
        <SongVersions
          libraryId={versionsOf.libraryId}
          itemKey={versionsOf.key}
          title={versionsOf.title}
          onClose={() => setVersionsOf(null)}
        />
      )}
      {shareOf && <ShareDialog {...shareOf} onClose={() => setShareOf(null)} />}
    </>
  )
}

type ArtistOf = { libraryId: number; key: number }
type Merging = { libraryId: number; kind: 'artist' | 'album'; key: number; title: string }
type Shared = { libraryId: number; kind: 'album' | 'song'; itemKey: number; title: string; subtitle?: string | null }

function Menu({
  at,
  onVersions,
  onShare,
  onLidarr,
  onCover,
  onLoudness,
  onMerge,
  onInfo,
  onArtistInfo,
  onMine,
}: {
  at: Open
  onVersions: (v: { libraryId: number; key: number; title: string }) => void
  onShare: (s: Shared) => void
  onLidarr: (name: string) => void
  onCover: (c: { libraryId: number; key: number }) => void
  onLoudness: (l: { libraryId: number; key: number; title: string }) => void
  onMerge: (m: Merging) => void
  onInfo: (i: InfoOf) => void
  onArtistInfo: (a: ArtistOf) => void
  onMine: (done: MineDone) => void
}) {
  const t = at.target
  const box = useRef<HTMLDivElement>(null)
  const navigate = useNavigate()
  const { pathname } = useLocation()
  const player = useShownPlayer()
  const others = useOtherPlayers().filter((p) => p.there)
  const controlled = useControlled()
  const versions = useSongVersions(t.libraryId, t.kind === 'song' ? t.key : null)
  const lidarr = useLidarrAvailable()
  const loudness = useDevPart('loudness')
  const requests = useMyRequests()
  const { sidebar } = usePlayerSettings()
  const pins = usePins()
  const pin = pinFor(t)
  const sharing = useSharing()
  const me = useMe()
  const audio = useAudio()
  const previewing = t.kind === 'song' && audio.key === `track:${t.libraryId}:${t.key}` && audio.status !== 'idle'
  // Its pages: the actions, the playlists to add it to, the collections, My library, or the players to play it on.
  const [page, setPage] = useState<'main' | 'addto' | 'collect' | 'mine' | 'playon'>('main')
  const play = usePlayMode()
  const { active } = useActiveLibrary()
  // An artist of this server's own: in My library, out of it, or not known (it isn't what's shown).
  const mayChoose = t.kind === 'artist' && active?.id === t.libraryId && active.kind === 'own' && active.shared_friend == null
  const mineOn = mayChoose && active.my_library_on
  const inside = useArtist(t.libraryId, mineOn ? t.key : 0).data?.in_my_library
  const byName = useMineByName(t.libraryId, onMine)
  const items = menuItems(t, {
    exclude: mayChoose && inside !== false ? () => byName(t.key, t.title, 'left_out') : undefined,
    include: mineOn && inside === false ? () => byName(t.key, t.title, 'added') : undefined,
    addTo: t.kind === 'song' || t.kind === 'album' ? () => setPage('addto') : undefined,
    playOn: others.length ? () => setPage('playon') : undefined,
    // (Not in Play: nothing there edits the library.)
    collect: (t.kind === 'song' || t.kind === 'album' || t.kind === 'artist') && !play ? () => setPage('collect') : undefined,
    mine: mineOn && inside !== false ? () => setPage('mine') : undefined,
    share:
      sharing.data?.enabled && (t.kind === 'album' || t.kind === 'song')
        ? () =>
            onShare({
              libraryId: t.libraryId,
              kind: t.kind === 'album' ? 'album' : 'song',
              itemKey: t.key,
              title: t.title,
              subtitle: t.artist,
            })
        : undefined,
    mix:
      sharing.data?.enabled && t.kind === 'playlist' && t.id !== null
        ? (kind) => navigate(`/play/mixtape/${t.id}?kind=${kind}`)
        : undefined,
    pinned: pin ? pins.isPinned(pin) : false,
    togglePin: sidebar && pin ? () => pins.toggle(pin) : undefined,
    playing: player.status !== 'idle' && player.libraryId === t.libraryId,
    path: pathname,
    versions: (versions.data?.versions.length ?? 0) > 1,
    preview: t.kind === 'song' ? () => (previewing ? stopAudio() : (unlockAudio(), void playTrack(t.libraryId, t.key))) : undefined,
    previewing,
    queue: canEditQueue(player) && player.items[player.index] ? { playingItem: player.items[player.index].item_id } : null,
    lidarr: t.kind === 'outside' && lidarr ? () => onLidarr(t.title) : undefined,
    request: Boolean(requests.data?.permission && requests.data.permission.permission !== 'none'),
    // (From now playing too: it closes, as its own links do.)
    go: (to) => {
      closeNowPlaying()
      navigate(to)
    },
    showVersions: () => t.kind === 'song' && onVersions({ libraryId: t.libraryId, key: t.key, title: t.title }),
    cover: t.kind === 'song' && me.data?.is_admin ? () => onCover({ libraryId: t.libraryId, key: t.key }) : undefined,
    loudness: t.kind === 'song' && loudness ? () => onLoudness({ libraryId: t.libraryId, key: t.key, title: t.title }) : undefined,
    // (Not in Play: nothing there edits the library.)
    merge:
      (t.kind === 'artist' || t.kind === 'album') && me.data?.is_admin && !pathname.startsWith('/play')
        ? () => onMerge({ libraryId: t.libraryId, kind: t.kind, key: t.key, title: t.title })
        : undefined,
    info:
      t.kind === 'album'
        ? () => onInfo({ libraryId: t.libraryId, albumKey: t.key, trackKey: null })
        : t.kind === 'song' && t.albumKey
          ? () => onInfo({ libraryId: t.libraryId, albumKey: t.albumKey!, trackKey: t.key })
          : t.kind === 'artist'
            ? () => onArtistInfo({ libraryId: t.libraryId, key: t.key })
            : undefined,
  })

  useFocusBack(box)
  // On screen, near where it was opened; the first item focused (arrow keys move).
  useLayoutEffect(() => {
    const el = box.current
    if (!el) return
    const { width, height } = el.getBoundingClientRect()
    el.style.left = `${Math.max(8, Math.min(at.x, window.innerWidth - width - 8))}px`
    el.style.top = `${Math.max(8, at.y + height > window.innerHeight - 8 ? at.y - height - 8 : at.y)}px`
    el.style.visibility = 'visible'
    el.querySelector<HTMLButtonElement>('[role=menuitem]')?.focus()
  }, [at, items.length, page])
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

  // Its picture: a station's own, a playlist's image (already an address of ours), or the library's.
  const thumb =
    t.kind === 'radio'
      ? stationPicture(t.libraryId, t.station, 96)
      : 'thumb' in t && t.thumb
        ? t.thumb.startsWith('/api/')
          ? t.thumb
          : imageUrl(t.libraryId, t.thumb, 96)
        : null
  const sub =
    t.kind === 'album'
      ? (t.artist ?? 'Album')
      : t.kind === 'song'
        ? [t.artist, t.album].filter(Boolean).join(' · ') || 'Track'
        : t.kind === 'artist'
          ? 'Artist'
          : t.kind === 'playlist'
            ? 'Playlist'
            : t.kind === 'collection'
              ? 'Collection'
              : t.kind === 'radio'
                ? 'Your radio'
                : t.kind === 'outside'
                  ? 'Not in your library'
                  : 'Radio'
  return (
    <div
      ref={box}
      role="menu"
      aria-label={t.title}
      className="fixed z-50 w-64 rounded-xl border border-border glass bg-surface p-1.5 text-sm shadow-2xl"
      style={{ visibility: 'hidden', left: 0, top: 0 }}
    >
      <div className="mb-1 flex min-w-0 items-center gap-2.5 border-b border-border px-1.5 pb-2 pt-1">
        {thumb ? (
          <img src={thumb} alt="" className={`size-10 shrink-0 object-cover ${t.kind === 'artist' ? 'rounded-full' : 'rounded'}`} />
        ) : (
          // (No picture: a sign for what it is.)
          <span className="flex size-10 shrink-0 items-center justify-center rounded bg-surface-2 text-muted" aria-hidden>
            {t.kind === 'outside' && (
              <svg
                viewBox="0 0 24 24"
                className="size-5"
                fill="none"
                stroke="currentColor"
                strokeWidth={2}
                strokeLinecap="round"
                aria-hidden
              >
                <path d="M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4 21a8 8 0 0 1 16 0" />
              </svg>
            )}
            {t.kind === 'radio' && (
              <svg
                viewBox="0 0 24 24"
                className="size-5"
                fill="none"
                stroke="currentColor"
                strokeWidth={2}
                strokeLinecap="round"
                aria-hidden
              >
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
      {page === 'main' && (t.kind === 'song' || t.kind === 'album' || t.kind === 'artist') && <MenuStars target={t} />}
      {page === 'addto' && (t.kind === 'song' || t.kind === 'album') ? (
        <AddTo target={t} onBack={() => setPage('main')} />
      ) : page === 'collect' && (t.kind === 'song' || t.kind === 'album' || t.kind === 'artist') ? (
        <CollectTo target={t} onBack={() => setPage('main')} />
      ) : page === 'mine' && t.kind === 'artist' ? (
        <MineTo target={t} onBack={() => setPage('main')} onDone={onMine} />
      ) : page === 'playon' ? (
        <>
          <Item icon="m15 18-6-6 6-6" more={false} onClick={() => setPage('main')}>
            Back
          </Item>
          <div className="my-1 border-t border-border" />
          {(controlled ? [null, ...others] : others).map((p) => (
            <Item
              key={p?.player ?? 'here'}
              glyph={<PlayerIcon kind={p ? p.kind : thisKind()} className="size-[17px] shrink-0 text-muted" />}
              onClick={() => {
                const play = items.find((x) => x.id === 'play')
                closeQuickMenu()
                if (play) void playOn(p?.player ?? null, play.action)
              }}
            >
              <span className="min-w-0 flex-1">
                <span className="block truncate">{p ? nameOf(p) : thisName()}</span>
                {p && <span className="block truncate text-xs text-muted">{onNow(p)}</span>}
              </span>
            </Item>
          ))}
        </>
      ) : (
        items.map((item) => (
          <Item
            key={item.id}
            icon={item.icon}
            more={item.more}
            out={item.out}
            onClick={() => {
              if (!item.more) closeQuickMenu()
              void item.action()
            }}
          >
            {item.label}
          </Item>
        ))
      )}
    </div>
  )
}

/** Your rating, above Play: a pick saves it, shows it a moment (with a tick), then the menu
 * closes. Half stars by the side of the star clicked, as everywhere. */
function MenuStars({ target: t }: { target: Extract<MenuTarget, { kind: 'song' | 'album' | 'artist' }> }) {
  const known = useItemRating(t.libraryId, t.key)
  const rate = useRate(t.libraryId)
  const [picked, setPicked] = useState<{ value: number | null } | null>(null)
  const [saved, setSaved] = useState(false)
  const value = picked ? picked.value : (known.data?.user_rating ?? null)
  const what = t.kind === 'song' ? 'track' : t.kind
  return (
    <div className="mb-1 flex items-center gap-2 border-b border-border px-2 pb-2 pt-1">
      <span className={known.isPending ? 'opacity-50' : undefined}>
        <StarRating
          label={`Rate the ${what}`}
          value={value}
          size="size-[22px]"
          onChange={(rating) => {
            if (saved || rate.isPending) return
            setPicked({ value: rating })
            rate.mutate(
              { item_key: t.key, rating },
              {
                onSuccess: () => {
                  if (t.kind === 'song') setItemRating(t.key, rating)
                  setSaved(true)
                  window.setTimeout(closeQuickMenu, 600)
                },
                onError: () => setPicked(null),
              },
            )
          }}
        />
      </span>
      {saved && (
        <svg
          viewBox="0 0 24 24"
          className="size-4 shrink-0 text-accent"
          fill="none"
          stroke="currentColor"
          strokeWidth={2.6}
          strokeLinecap="round"
          strokeLinejoin="round"
          role="img"
          aria-label="Saved"
        >
          <path d="M5 12.5l4.5 4.5L19 7.5" />
        </svg>
      )}
      {rate.isError && (
        <span role="alert" className="min-w-0 truncate text-[11px] text-danger">
          {errorMessage(rate.error)}
        </span>
      )}
    </div>
  )
}

/** "Add to a playlist": your playlists (a click adds it, then the menu closes), or a new one
 * of just this. */
function AddTo({ target: t, onBack }: { target: Extract<MenuTarget, { kind: 'song' | 'album' }>; onBack: () => void }) {
  const qc = useQueryClient()
  const lists = usePlaylists(t.libraryId)
  const [busy, setBusy] = useState(false)
  const [done, setDone] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [naming, setNaming] = useState(false)
  const [name, setName] = useState('')
  const songs = () => (t.kind === 'song' ? Promise.resolve([t.key]) : albumSongs(t.libraryId, t.key))
  const run = async (to: string, add: (keys: number[]) => Promise<unknown>) => {
    setBusy(true)
    setError(null)
    try {
      await add(await songs())
      void qc.invalidateQueries({ queryKey: playlistKeys.all(t.libraryId) })
      setDone(to)
      window.setTimeout(closeQuickMenu, 1100)
    } catch (e) {
      setError(errorMessage(e))
    } finally {
      setBusy(false)
    }
  }
  if (done)
    return (
      <p role="status" className="flex items-center gap-2 px-2 py-2 text-sm">
        <svg
          viewBox="0 0 24 24"
          className="size-4 shrink-0 text-accent"
          fill="none"
          stroke="currentColor"
          strokeWidth={2.6}
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden
        >
          <path d="M5 12.5l4.5 4.5L19 7.5" />
        </svg>
        <span className="min-w-0 truncate">Added to {done}</span>
      </p>
    )
  return (
    <>
      <Item icon="m15 18-6-6 6-6" more={false} onClick={onBack}>
        Back
      </Item>
      <div className="my-1 border-t border-border" />
      <div className="max-h-64 overflow-y-auto">
        {lists.isPending && <p className="px-2 py-1.5 text-xs text-muted">Looking for your playlists…</p>}
        {(lists.data ?? []).map((p) => (
          <Item
            key={p.id}
            icon="M3 6h12M3 12h12M3 18h6M17 14v6M14 17h6"
            more={false}
            disabled={busy}
            onClick={() => void run(p.name, (keys) => addToPlaylist(t.libraryId, p.id, keys))}
          >
            <span className="min-w-0 flex-1 truncate">{p.name}</span>
          </Item>
        ))}
      </div>
      {naming ? (
        <form
          className="flex gap-1.5 px-1 py-1"
          onSubmit={(e) => {
            e.preventDefault()
            const n = name.trim()
            if (n) void run(n, (keys) => newPlaylistOf(t.libraryId, n, keys))
          }}
        >
          <input
            autoFocus
            value={name}
            onChange={(e) => setName(e.target.value)}
            maxLength={200}
            placeholder="Its name"
            aria-label="The new playlist’s name"
            className="min-w-0 flex-1 rounded-md border border-border bg-surface-2 px-2 py-1 text-sm outline-none focus:border-accent"
          />
          <button
            type="submit"
            disabled={busy || !name.trim()}
            className="rounded-md bg-accent px-2.5 text-xs font-semibold text-on-accent disabled:opacity-50"
          >
            Create
          </button>
        </form>
      ) : (
        <Item icon="M12 5v14M5 12h14" more={false} onClick={() => setNaming(true)}>
          A new playlist…
        </Item>
      )}
      {error && <p className="px-2 pb-1 text-xs text-danger">{error}</p>}
    </>
  )
}

/** "My library": both ways to leave the artist out. */
function MineTo({
  target: t,
  onBack,
  onDone,
}: {
  target: Extract<MenuTarget, { kind: 'artist' }>
  onBack: () => void
  onDone: (done: MineDone) => void
}) {
  const mine = useMyLibrary(t.libraryId).data
  const known = useArtistsToChoose(t.libraryId).data?.find((a) => a.key === t.key)
  const choose = useChooseArtist(t.libraryId)
  const pick = (choice: Choice, text: string) => {
    if (!mine) return
    const before = { rule: ruleOf(mine.rule), radio_degrees: mine.radio_degrees }
    closeQuickMenu()
    choose.mutateAsync({ key: t.key, choice }).then(
      () => onDone({ text, before }),
      (error) => showError(errorMessage(error)),
    )
  }
  return (
    <>
      <Item icon="m15 18-6-6 6-6" more={false} onClick={onBack}>
        Back
      </Item>
      <div className="my-1 border-t border-border" />
      {!mine || !known ? (
        <p className="px-2 py-1.5 text-xs text-muted">Looking for them in your library…</p>
      ) : (
        <>
          <Item icon={PATHS.cross} onClick={() => pick('left_out', leftOutText(known, false))}>
            {onlyThem(known)}
          </Item>
          {known.alike > 0 && (
            <Item icon={PATHS.crosses} onClick={() => pick('left_out_alike', leftOutText(known, true))}>
              {andAlike(known)}
            </Item>
          )}
        </>
      )}
    </>
  )
}

/** "Add to a collection": the collections of its kind you can change (a click adds it, then
 * the menu closes), or a new one of just this. */
function CollectTo({ target: t, onBack }: { target: Extract<MenuTarget, { kind: 'song' | 'album' | 'artist' }>; onBack: () => void }) {
  const qc = useQueryClient()
  const kind: CollectionKind = t.kind === 'song' ? 'track' : t.kind
  const all = useCollections(t.libraryId)
  const mine = (all.data ?? []).filter((c) => c.mine && c.kind === kind)
  const [busy, setBusy] = useState(false)
  const [done, setDone] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [naming, setNaming] = useState(false)
  const [name, setName] = useState('')
  const run = async (to: string, add: () => Promise<unknown>) => {
    setBusy(true)
    setError(null)
    try {
      await add()
      void qc.invalidateQueries({ queryKey: collectionKeys.all(t.libraryId) })
      setDone(to)
      window.setTimeout(closeQuickMenu, 1100)
    } catch (e) {
      setError(errorMessage(e))
    } finally {
      setBusy(false)
    }
  }
  if (done)
    return (
      <p role="status" className="flex items-center gap-2 px-2 py-2 text-sm">
        <svg
          viewBox="0 0 24 24"
          className="size-4 shrink-0 text-accent"
          fill="none"
          stroke="currentColor"
          strokeWidth={2.6}
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden
        >
          <path d="M5 12.5l4.5 4.5L19 7.5" />
        </svg>
        <span className="min-w-0 truncate">Added to {done}</span>
      </p>
    )
  return (
    <>
      <Item icon="m15 18-6-6 6-6" more={false} onClick={onBack}>
        Back
      </Item>
      <div className="my-1 border-t border-border" />
      <div className="max-h-64 overflow-y-auto">
        {all.isPending && <p className="px-2 py-1.5 text-xs text-muted">Looking for collections…</p>}
        {mine.map((c) => (
          <Item
            key={c.id}
            icon="M4 7h16M6 4h12M3 10h18v10H3z"
            more={false}
            disabled={busy}
            onClick={() => void run(c.title, () => addToCollection(t.libraryId, c.id, [t.key]))}
          >
            <span className="min-w-0 flex-1 truncate">{c.title}</span>
          </Item>
        ))}
      </div>
      {naming ? (
        <form
          className="flex gap-1.5 px-1 py-1"
          onSubmit={(e) => {
            e.preventDefault()
            const n = name.trim()
            if (n) void run(n, () => newCollection(t.libraryId, { title: n, kind, item_keys: [t.key] }))
          }}
        >
          <input
            autoFocus
            value={name}
            onChange={(e) => setName(e.target.value)}
            maxLength={200}
            placeholder="Its name"
            aria-label="The new collection’s name"
            className="min-w-0 flex-1 rounded-md border border-border bg-surface-2 px-2 py-1 text-sm outline-none focus:border-accent"
          />
          <button
            type="submit"
            disabled={busy || !name.trim()}
            className="rounded-md bg-accent px-2.5 text-xs font-semibold text-on-accent disabled:opacity-50"
          >
            Create
          </button>
        </form>
      ) : (
        <Item icon="M12 5v14M5 12h14" more={false} onClick={() => setNaming(true)}>
          A new collection…
        </Item>
      )}
      {error && <p className="px-2 pb-1 text-xs text-danger">{error}</p>}
    </>
  )
}

function Item({
  icon = '',
  glyph,
  onClick,
  more = false,
  out = false,
  disabled = false,
  children,
}: {
  icon?: string
  /** Drawn in place of the `icon` path (a player's own icon). */
  glyph?: ReactNode
  onClick: () => void
  more?: boolean
  out?: boolean
  disabled?: boolean
  children: ReactNode
}) {
  return (
    <button
      type="button"
      role="menuitem"
      aria-haspopup={more ? 'menu' : undefined}
      disabled={disabled}
      onClick={onClick}
      className="flex w-full items-center gap-2.5 rounded-lg px-2 py-1.5 text-left outline-none hover:bg-surface-2 focus-visible:bg-surface-2 disabled:opacity-50"
    >
      {glyph ?? (
        <svg
          viewBox="0 0 24 24"
          className="size-[17px] shrink-0 text-muted"
          fill="none"
          stroke="currentColor"
          strokeWidth={2}
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden
        >
          <path d={icon} />
        </svg>
      )}
      {children}
      {more && (
        <svg
          viewBox="0 0 24 24"
          className="ml-auto size-4 shrink-0 text-muted"
          fill="none"
          stroke="currentColor"
          strokeWidth={2.2}
          strokeLinecap="round"
          aria-hidden
        >
          <path d="m9 6 6 6-6 6" />
        </svg>
      )}
      {out && (
        // (It opens another site.)
        <svg
          viewBox="0 0 24 24"
          className="ml-auto size-3.5 shrink-0 text-muted"
          fill="none"
          stroke="currentColor"
          strokeWidth={2.2}
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden
        >
          <path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5" />
        </svg>
      )}
    </button>
  )
}
