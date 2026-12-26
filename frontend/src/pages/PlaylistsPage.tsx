import { PlaylistImport } from '../components/PlaylistImport'
import { PlaylistImagePicker, UnsplashCredit } from '../components/PlaylistImagePicker'
import type { PlaylistArt } from '../api/playlistArt'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { NewButton } from '../components/NewButton'
import { usePlayMode } from '../player/mode'
import { start } from '../player/playingOn'
import { Link, Navigate, useNavigate, useParams, useSearchParams } from 'react-router'
import { menuProps } from '../player/quickMenu'
import { errorMessage, type Schemas } from '../api/client'
import { imageUrl, useTags } from '../api/library'
import {
  fetchTagArtists,
  useDeletePlaylist,
  usePlaylist,
  useAdoptPlaylist,
  useHasFolders,
  useMusicFolders,
  usePlaylists,
  usePlaylistSearch,
  useOtherPlaylists,
  usePlaylistSongs,
  usePreview,
  useRebuildPlaylist,
  useSavePlaylist,
  useSetPlaylistTracks,
  useSuggestions,
  type Definition,
  type Playlist,
  type PlaylistDetail,
  type OtherPlaylist,
  type Schedule,
  type SeedArtist,
  type SeedTrack,
} from '../api/playlists'
import { Dialog } from '../components/Dialog'
import { DjDials, type DialValues } from '../components/DjDials'
import { NO_DIALS, turnedOwnDials } from '../dials'
import { Artwork } from '../components/library'
import { RateStars } from '../components/RateStars'
import { useSonicStatus } from '../api/sonic'
import { FolderPick } from '../components/FolderPick'
import { Removable } from '../components/Removable'
import { SearchPick } from '../components/SearchPick'
import { Switch } from '../components/Switch'
import { Segmented, Toggles } from '../components/Segmented'
import { InstrumentPick, instrumentOf, useHasInstruments, type Instrument } from '../components/InstrumentPick'
import { useRatingScale } from '../components/ratingScale'
import { Select } from '../components/Select'
import { StarRating } from '../components/StarRating'
import { Tooltip } from '../components/Tooltip'
import { PlayButton } from '../components/PlayButton'
import { Badge, Button, Card, Help, Notice, Spinner } from '../components/ui'
import { buttonClass, fieldClass } from '../components/looks'
import { useLibrary } from '../components/useLibrary'
import { useStoredChoice } from '../storedChoice'
import { formatCount, formatDuration, formatListeningTime, formatRelative } from '../format'

type Order = Definition['order']
type NewAlbums = { days: number; per_album: number }
type CoversRule = NonNullable<Schemas['Rules']['covers']>
type LyricsRule = NonNullable<Schemas['Rules']['lyrics']>
const COVERS: { value: CoversRule; label: string }[] = [
  { value: 'any', label: 'Covers or not' },
  { value: 'only', label: 'Only covers' },
  { value: 'none', label: 'No covers' },
]
const LYRICS: { value: LyricsRule; label: string }[] = [
  { value: 'any', label: 'With or without lyrics' },
  { value: 'with', label: 'Only tracks with lyrics' },
  { value: 'synced', label: 'Only synced lyrics' },
  { value: 'word', label: 'Only word-synced lyrics' },
]
const FRESH_DAYS = [7, 14, 30, 60, 90].map((n) => ({ value: n, label: `${n} days` }))
const FRESH_SONGS = [1, 2, 3, 5, 10].map((n) => ({ value: n, label: n === 1 ? 'track' : `${n} tracks` }))
type Op = 'AND' | 'OR'

const SCHEDULES: { value: Schedule; label: string }[] = [
  { value: 'manual', label: 'Only when I rebuild it' },
  { value: 'daily', label: 'Refresh daily' },
  { value: 'weekly', label: 'Refresh weekly' },
  { value: 'monthly', label: 'Refresh monthly' },
]
const LIMITS = [25, 50, 100, 200, 500, 1000, 0]
const TOP_PERCENT = [0, 10, 25, 50, 75]

/** The value, once it has stopped changing for `ms`. */
function useDebounced<T>(value: T, ms: number): T {
  const [settled, setSettled] = useState(value)
  useEffect(() => {
    const timer = window.setTimeout(() => setSettled(value), ms)
    return () => window.clearTimeout(timer)
  }, [value, ms])
  return settled
}

function scheduleText(schedule: Schedule) {
  return { manual: 'Rebuilt manually', daily: 'Refreshed daily', weekly: 'Refreshed weekly', monthly: 'Refreshed monthly' }[schedule]
}

// --- list ------------------------------------------------------------------------------------

export function PlaylistsPage() {
  const { active, blocker } = useLibrary()
  return <>{blocker ?? <Playlists libraryId={active!.id} />}</>
}

function StatusBadge({ playlist }: { playlist: Playlist }) {
  if (playlist.status === 'queued' || playlist.status === 'running')
    return (
      <span className="inline-flex items-center gap-1.5 text-xs text-muted">
        <Spinner small /> Building…
      </span>
    )
  if (playlist.status === 'error') return <Badge>Needs attention</Badge>
  if (playlist.status === 'ok') return <Badge tone="ok">Built</Badge>
  return <Badge>Not built yet</Badge>
}

type SetlistDisplay = {
  songs: number
  missing: { artist: string; title: string }[]
  missing_count?: number
  /** The setlists on setlist.fm (a post-gig playlist's). */
  links?: { artist: string; url: string }[]
}

/** A post-gig playlist's setlists on setlist.fm: an icon each (named in its tooltip). */
function SetlistLinks({ playlist }: { playlist: Playlist }) {
  const links = (playlist.display as { setlist?: SetlistDisplay } | null)?.setlist?.links ?? []
  if (links.length === 0) return null
  return (
    <ul className="flex flex-wrap items-center gap-1" aria-label="On setlist.fm">
      {links.map((l) => {
        const label = links.length > 1 && l.artist ? `${l.artist}’s setlist on setlist.fm` : 'The setlist on setlist.fm'
        return (
          <li key={l.url}>
            <Tooltip content={label}>
              <a
                href={l.url}
                target="_blank"
                rel="noreferrer"
                aria-label={label}
                className="flex items-center gap-1.5 rounded-lg border border-border px-2 py-1 text-xs text-muted hover:text-text"
              >
                <svg
                  viewBox="0 0 24 24"
                  className="size-4"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="1.8"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  aria-hidden
                >
                  <path d="M9 18V6l10-2v12" />
                  <circle cx="6.5" cy="18" r="2.5" />
                  <circle cx="16.5" cy="16" r="2.5" />
                </svg>
                {links.length > 1 && l.artist ? l.artist : 'setlist.fm'}
              </a>
            </Tooltip>
          </li>
        )
      })}
    </ul>
  )
}

/** Gig playlists: the setlists' songs that aren't in the library, listed when opened. */
function SetlistMissing({ playlist }: { playlist: Playlist }) {
  const setlist = (playlist.display as { setlist?: SetlistDisplay } | null)?.setlist
  if (!setlist) return null
  const count = setlist.missing_count ?? setlist.missing.length
  if (count === 0) return <p className="text-xs text-muted">Every track from the setlists is in your library.</p>
  const artists = new Set(setlist.missing.map((m) => m.artist)).size
  return (
    <details className="text-xs text-muted">
      <summary className="cursor-pointer hover:text-text">
        {formatCount(count)} of the setlists' {formatCount(setlist.songs)} tracks {count === 1 ? 'isn’t' : 'aren’t'} in your library
      </summary>
      <ul className="mt-1 space-y-0.5 pl-4">
        {setlist.missing.map((m) => (
          <li key={`${m.artist}|${m.title}`}>
            {artists > 1 && <span>{m.artist} · </span>}
            {m.title}
          </li>
        ))}
        {count > setlist.missing.length && <li>and {formatCount(count - setlist.missing.length)} more</li>}
      </ul>
    </details>
  )
}

type CardView = 'covers' | 'details'
const CARD_VIEWS: [CardView, string][] = [
  ['covers', 'Covers'],
  ['details', 'Details'],
]

/** Import (folded away), with how the playlists are shown on its row, then the playlists. */
function Playlists({ libraryId }: { libraryId: number }) {
  const [view, setView] = useStoredChoice<CardView>('playlists-view', ['covers', 'details'], 'covers')
  return (
    <div className="space-y-6">
      <PlaylistImport
        libraryId={libraryId}
        extra={<Segmented label="Show the playlists as" value={view} options={CARD_VIEWS} onChange={setView} size="sm" />}
      />
      <PlaylistList libraryId={libraryId} view={view} />
      <OtherPlaylists libraryId={libraryId} />
    </div>
  )
}

type Result = { count?: number; duration_ms?: number; artists?: number; top_artists?: string[]; covers?: string[]; image_error?: string }

/** Whether the playlist's image (made by Humpback) shows its name already. */
function imageHasName(p: Playlist) {
  const art = p.art
  return Boolean(art?.applied) && (art?.kind === 'preset' || (art?.kind === 'upload' && art.name_on_upload))
}

/** The playlist's image: the one made for it, else a few of its album covers. */
function PlaylistPicture({ libraryId, playlist, className = '' }: { libraryId: number; playlist: Playlist; className?: string }) {
  const covers = (playlist.last_result as Result).covers ?? []
  const applied = playlist.art?.applied
  if (applied)
    return (
      <img
        src={`/api/libraries/${libraryId}/playlists/${playlist.id}/image?v=${applied}`}
        alt=""
        loading="lazy"
        className={`aspect-square object-cover ${className}`}
      />
    )
  if (covers.length >= 4)
    return (
      <span className={`grid aspect-square grid-cols-2 overflow-hidden ${className}`} aria-hidden>
        {covers.slice(0, 4).map((c) => (
          <img key={c} src={imageUrl(libraryId, c, 200) ?? undefined} alt="" loading="lazy" className="size-full object-cover" />
        ))}
      </span>
    )
  if (covers.length > 0)
    return (
      <img
        src={imageUrl(libraryId, covers[0], 400) ?? undefined}
        alt=""
        loading="lazy"
        className={`aspect-square object-cover ${className}`}
      />
    )
  return (
    <span className={`flex aspect-square items-center justify-center bg-surface-2 text-muted ${className}`} aria-hidden>
      <NoteIcon className="size-1/4" />
    </span>
  )
}

function NoteIcon({ className = 'size-4' }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 24 24"
      className={className}
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden
    >
      <path d="M9 18V5l11-2v13" />
      <circle cx="6" cy="18" r="3" />
      <circle cx="17" cy="16" r="3" />
    </svg>
  )
}

const ICONS = {
  info: (
    <>
      <circle cx="12" cy="12" r="8.5" />
      <path d="M12 11v5M12 8h.01" />
    </>
  ),
  edit: <path d="M4 20h4L19 9l-4-4L4 16z" />,
  rebuild: (
    <>
      <path d="M20 11a8 8 0 1 0-2.3 5.7" />
      <path d="M20 5v6h-6" />
    </>
  ),
  delete: <path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13" />,
  remove: <path d="M6 6l12 12M18 6 6 18" />,
  grip: <path d="M9 6h.01M15 6h.01M9 12h.01M15 12h.01M9 18h.01M15 18h.01" strokeWidth="2.6" />,
  play: <path d="M8 5.5v13l10.5-6.5z" fill="currentColor" stroke="none" />,
  adopt: (
    <>
      <path d="M12 4v11M7.5 10.5 12 15l4.5-4.5" />
      <path d="M5 19h14" />
    </>
  ),
  clock: (
    <>
      <circle cx="12" cy="12" r="8.5" />
      <path d="M12 7.5V12l3 2" />
    </>
  ),
  people: (
    <>
      <circle cx="9" cy="9" r="3.5" />
      <path d="M3 20c.8-3.2 3.2-5 6-5s5.2 1.8 6 5M16 5.5a3.5 3.5 0 0 1 0 7M18 15c1.6.6 2.6 2.4 3 5" />
    </>
  ),
}

function Icon({ name, className = 'size-4' }: { name: keyof typeof ICONS; className?: string }) {
  return (
    <svg
      viewBox="0 0 24 24"
      className={className}
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden
    >
      {ICONS[name]}
    </svg>
  )
}

/** Your other playlists (made by hand, brought over, or imported from a file or a link):
 * to play, and (not in Play) a regular one brought into Humpback to edit. */
function OtherPlaylists({ libraryId }: { libraryId: number }) {
  const found = useOtherPlaylists(libraryId)
  const adopt = useAdoptPlaylist(libraryId)
  const play = usePlayMode()
  const [error, setError] = useState<string | null>(null)
  if (!found.data?.length) return null
  const button = 'grid size-8 place-items-center rounded-md hover:bg-white/15 disabled:opacity-40'
  return (
    <section className="space-y-3" aria-labelledby="other-playlists">
      <div>
        <h2 id="other-playlists" className="font-display text-lg font-bold">
          <Help text="Your other playlists: created manually, in another app, or imported.">Other playlists</Help>
        </h2>
      </div>
      {error && <Notice tone="error">{error}</Notice>}
      <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4" aria-label="Other playlists">
        {found.data.map((p: OtherPlaylist) => {
          const pic = imageUrl(libraryId, p.picture, 400)
          const go = () => void start(libraryId, { kind: 'playlist', key: p.key }, p.title)
          return (
            <li key={p.key} className="pop-art group relative overflow-hidden rounded-2xl bg-surface-2">
              <button type="button" onClick={go} aria-label={`Play ${p.title}`} className="block w-full">
                {pic ? (
                  <img
                    src={pic}
                    alt=""
                    loading="lazy"
                    className="aspect-square w-full object-cover transition-opacity group-hover:opacity-90"
                  />
                ) : (
                  <span className="flex aspect-square items-center justify-center text-muted" aria-hidden>
                    <NoteIcon className="size-1/4" />
                  </span>
                )}
              </button>
              <div className="absolute right-2 top-2 flex gap-0.5 rounded-lg bg-black/55 p-0.5 text-white opacity-100 transition-opacity md:opacity-0 md:group-focus-within:opacity-100 md:group-hover:opacity-100">
                <Tooltip content="Play">
                  <button type="button" aria-label={`Play ${p.title}`} onClick={go} className={button}>
                    <Icon name="play" />
                  </button>
                </Tooltip>
                {!play && !p.smart && (
                  <Tooltip content="Import into Humpback to edit it here (the same playlist: nothing else changes)">
                    <button
                      type="button"
                      aria-label={`Import ${p.title} into Humpback`}
                      disabled={adopt.isPending}
                      onClick={() => {
                        setError(null)
                        adopt.mutate(p.key, { onError: (e) => setError(errorMessage(e)) })
                      }}
                      className={button}
                    >
                      {adopt.isPending && adopt.variables === p.key ? <Spinner small /> : <Icon name="adopt" />}
                    </button>
                  </Tooltip>
                )}
              </div>
              <div className="pointer-events-none absolute inset-x-0 bottom-0 bg-gradient-to-t from-black/80 to-transparent px-3 pb-2.5 pt-8 text-white">
                <h3 className="truncate text-sm font-semibold">{p.title}</h3>
                <p className="text-xs text-white/80">
                  {p.smart ? 'Smart · ' : ''}
                  {formatCount(p.tracks)} {p.tracks === 1 ? 'track' : 'tracks'}
                  {p.duration_ms ? ` · ${formatListeningTime(p.duration_ms)}` : ''}
                </p>
              </div>
            </li>
          )
        })}
      </ul>
    </section>
  )
}

/** Details, edit, rebuild and delete: icon buttons with tooltips. */
function PlaylistActions({
  libraryId,
  playlist,
  onInfo,
  onDelete,
  onError,
  className,
  buttonClass,
}: {
  libraryId: number
  playlist: Playlist
  onInfo: () => void
  onDelete: () => void
  onError: (message: string) => void
  className: string
  buttonClass: string
}) {
  const rebuild = useRebuildPlaylist(libraryId)
  const building = playlist.status === 'queued' || playlist.status === 'running'
  return (
    <div className={className}>
      <Tooltip content="Details">
        <button type="button" aria-label={`Details of ${playlist.name}`} onClick={onInfo} className={buttonClass}>
          <Icon name="info" />
        </button>
      </Tooltip>
      <Tooltip content="Edit">
        <Link to={`/library/playlists/${playlist.id}`} aria-label={`Edit ${playlist.name}`} className={buttonClass}>
          <Icon name="edit" />
        </Link>
      </Tooltip>
      {/* (One made by hand has nothing to pick again.) */}
      {!playlist.by_hand && (
        <Tooltip content="Rebuild now">
          <button
            type="button"
            aria-label={`Rebuild ${playlist.name} now`}
            disabled={building || rebuild.isPending}
            onClick={() => rebuild.mutate(playlist.id, { onError: (e) => onError(errorMessage(e)) })}
            className={`${buttonClass} disabled:opacity-40`}
          >
            {rebuild.isPending ? <Spinner small /> : <Icon name="rebuild" />}
          </button>
        </Tooltip>
      )}
      <Tooltip content="Remove">
        <button type="button" aria-label={`Remove ${playlist.name}`} onClick={onDelete} className={buttonClass}>
          <Icon name="delete" />
        </button>
      </Tooltip>
    </div>
  )
}

/** "42 songs · 2 h 51 min" */
function songsAndLength(result: Result) {
  return `${formatCount(result.count ?? 0)} ${result.count === 1 ? 'track' : 'tracks'} · ${formatListeningTime(result.duration_ms ?? 0)}`
}

/** What doesn't fit on a card: the description, the setlists' songs, when it's rebuilt, the
 * artists, and the M3U8 downloads. */
function PlaylistInfo({ libraryId, playlist, onClose }: { libraryId: number; playlist: Playlist; onClose: () => void }) {
  const result = playlist.last_result as Result
  return (
    <Dialog
      title={playlist.name}
      subtitle={result.count !== undefined ? songsAndLength(result) : undefined}
      onClose={onClose}
      panelClassName="max-h-[90dvh] w-full max-w-lg"
    >
      <div className="space-y-4 text-sm">
        <div className="flex items-start gap-4">
          <PlaylistPicture libraryId={libraryId} playlist={playlist} className="pop-art pop-thin w-24 shrink-0 rounded-lg" />
          <div className="min-w-0 space-y-2">
            {playlist.description && <p className="leading-relaxed">{playlist.description}</p>}
            <StatusBadge playlist={playlist} />
          </div>
        </div>
        {playlist.status === 'error' && playlist.error && <Notice tone="warn">{playlist.error}</Notice>}
        {result.image_error && <Notice tone="warn">The playlist image couldn’t be created: {result.image_error}</Notice>}
        {playlist.art?.kind === 'photo' && playlist.art.unsplash && <UnsplashCredit photo={playlist.art.unsplash} />}
        <SetlistLinks playlist={playlist} />
        <SetlistMissing playlist={playlist} />
        <dl className="grid grid-cols-[8rem_minmax(0,1fr)] gap-x-3 gap-y-1.5 text-sm">
          <dt className="text-muted">Refreshes</dt>
          <dd>{scheduleText(playlist.schedule)}</dd>
          {playlist.last_built_at && (
            <>
              <dt className="text-muted">Last built</dt>
              <dd>{formatRelative(playlist.last_built_at)}</dd>
            </>
          )}
          {result.top_artists?.length ? (
            <>
              <dt className="text-muted">Artists</dt>
              <dd>
                {result.top_artists.join(', ')}
                {(result.artists ?? 0) > result.top_artists.length &&
                  ` and ${formatCount((result.artists ?? 0) - result.top_artists.length)} more`}
              </dd>
            </>
          ) : null}
          {playlist.exportable && (
            <>
              <dt className="text-muted">Download (M3U8)</dt>
              <dd>
                <a href={`/api/libraries/${libraryId}/playlists/${playlist.id}/export.m3u8`} download className="text-accent underline">
                  Whole file paths
                </a>
                {' · '}
                <Tooltip content="Paths relative to your music folder: save the file in that folder.">
                  <a
                    href={`/api/libraries/${libraryId}/playlists/${playlist.id}/export.m3u8?paths=relative`}
                    download
                    className="text-accent underline"
                  >
                    relative paths
                  </a>
                </Tooltip>
              </dd>
            </>
          )}
        </dl>
      </div>
    </Dialog>
  )
}

function PlaylistList({ libraryId, view }: { libraryId: number; view: CardView }) {
  const playlists = usePlaylists(libraryId)
  const play = usePlayMode()
  const [deleting, setDeleting] = useState<Playlist | null>(null)
  const [info, setInfo] = useState<Playlist | null>(null)
  const [error, setError] = useState<string | null>(null)

  if (playlists.isPending) return <Spinner />
  if (playlists.isError) return <Notice tone="error">{errorMessage(playlists.error)}</Notice>
  const shownInfo = info && (playlists.data.find((p) => p.id === info.id) ?? info)

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between gap-3">
        <p className="text-sm text-muted">{playlists.data.length === 0 ? '' : `${formatCount(playlists.data.length)} playlists`}</p>
        {/* (Play: at the top right, by the page's name, as Radios' New station is.) */}
        {!play && <NewButton to="/library/playlists/new" label="New playlist" />}
      </div>
      {error && <Notice tone="error">{error}</Notice>}
      {playlists.data.length === 0 ? (
        <Card>
          <div className="space-y-2 text-sm">
            <p className="font-semibold">No playlists yet</p>
            <p className="text-muted">
              Start from a few artists, tracks, or a genre, add similar artists, then keep only what you rate highly or each artist’s most
              popular tracks. Playlists are saved to the library and can refresh daily, weekly, or monthly.
            </p>
          </div>
        </Card>
      ) : view === 'covers' ? (
        <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4" aria-label="Playlists">
          {playlists.data.map((p) => {
            const result = p.last_result as Result
            const building = p.status === 'queued' || p.status === 'running'
            return (
              <li key={p.id} className="pop-art group relative overflow-hidden rounded-2xl bg-surface-2">
                <Link to={`/library/playlists/${p.id}/songs`} aria-label={`Open ${p.name}`} className="block">
                  <PlaylistPicture libraryId={libraryId} playlist={p} className="w-full transition-opacity group-hover:opacity-90" />
                </Link>
                <PlaylistActions
                  libraryId={libraryId}
                  playlist={p}
                  onInfo={() => setInfo(p)}
                  onDelete={() => setDeleting(p)}
                  onError={setError}
                  className="absolute right-2 top-2 flex gap-0.5 rounded-lg bg-black/55 p-0.5 text-white opacity-100 transition-opacity md:opacity-0 md:group-focus-within:opacity-100 md:group-hover:opacity-100"
                  buttonClass="grid size-8 place-items-center rounded-md hover:bg-white/15"
                />
                <div className="pointer-events-none absolute inset-x-0 bottom-0 bg-gradient-to-t from-black/80 to-transparent px-3 pb-2.5 pt-8 text-white">
                  {/* The image shows the name already; one without its name says it here. */}
                  <h2 className={imageHasName(p) ? 'sr-only' : 'truncate text-sm font-semibold'}>{p.name}</h2>
                  <p className="flex items-center gap-2 text-xs text-white/80">
                    {building ? (
                      <>
                        <Spinner small /> Building…
                      </>
                    ) : (
                      <>
                        <span
                          className={`size-2 shrink-0 rounded-full ${p.status === 'ok' ? 'bg-ok' : 'bg-warn'}`}
                          title={p.status === 'ok' ? 'Built' : p.status === 'error' ? 'Needs attention' : 'Not built yet'}
                        />
                        {result.count !== undefined ? songsAndLength(result) : 'Not built yet'}
                      </>
                    )}
                  </p>
                </div>
              </li>
            )
          })}
        </ul>
      ) : (
        <ul className="grid gap-3 md:grid-cols-2" aria-label="Playlists">
          {playlists.data.map((p) => {
            const result = p.last_result as Result
            return (
              <li key={p.id}>
                <Card className="h-full">
                  <div className="flex gap-4">
                    <Link to={`/library/playlists/${p.id}/songs`} aria-label={`Open ${p.name}`} className="w-28 shrink-0">
                      <PlaylistPicture libraryId={libraryId} playlist={p} className="pop-art pop-thin w-full rounded-lg hover:opacity-90" />
                    </Link>
                    <div className="flex min-w-0 flex-1 flex-col gap-2">
                      <div className="flex items-start justify-between gap-3">
                        <h2 className="min-w-0 font-semibold leading-snug">
                          <Link to={`/library/playlists/${p.id}/songs`} className="hover:underline">
                            {p.name}
                          </Link>
                        </h2>
                        <div className="shrink-0 whitespace-nowrap">
                          <StatusBadge playlist={p} />
                        </div>
                      </div>
                      {result.count !== undefined && (
                        <p className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted">
                          <span className="inline-flex items-center gap-1.5">
                            <NoteIcon />
                            {formatCount(result.count)} {result.count === 1 ? 'track' : 'tracks'}
                          </span>
                          <span className="inline-flex items-center gap-1.5">
                            <Icon name="clock" />
                            {formatListeningTime(result.duration_ms ?? 0)}
                          </span>
                          {result.artists !== undefined && (
                            <span className="inline-flex items-center gap-1.5">
                              <Icon name="people" />
                              {formatCount(result.artists)} {result.artists === 1 ? 'artist' : 'artists'}
                            </span>
                          )}
                        </p>
                      )}
                      <p className="text-xs text-muted">{scheduleText(p.schedule)}</p>
                      <PlaylistActions
                        libraryId={libraryId}
                        playlist={p}
                        onInfo={() => setInfo(p)}
                        onDelete={() => setDeleting(p)}
                        onError={setError}
                        className="-ml-1.5 mt-auto flex gap-0.5"
                        buttonClass="grid size-8 place-items-center rounded-md text-muted hover:bg-surface-2 hover:text-text"
                      />
                    </div>
                  </div>
                </Card>
              </li>
            )
          })}
        </ul>
      )}
      {shownInfo && <PlaylistInfo libraryId={libraryId} playlist={shownInfo} onClose={() => setInfo(null)} />}
      {deleting && <DeleteDialog libraryId={libraryId} playlist={deleting} onClose={() => setDeleting(null)} />}
    </div>
  )
}

function DeleteDialog({ libraryId, playlist, onClose }: { libraryId: number; playlist: Playlist; onClose: () => void }) {
  const remove = useDeletePlaylist(libraryId)
  const [builtToo, setBuiltToo] = useState(playlist.playlist_key !== null)
  return (
    <Dialog title={`Remove “${playlist.name}”?`} onClose={onClose}>
      <div className="space-y-4">
        {playlist.playlist_key !== null && (
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={builtToo} onChange={(e) => setBuiltToo(e.target.checked)} />
            Remove the built playlist too
          </label>
        )}
        {!builtToo && playlist.playlist_key !== null && (
          <p className="text-sm text-muted">It stays as an ordinary playlist and won’t refresh any more.</p>
        )}
        {remove.isError && <Notice tone="error">{errorMessage(remove.error)}</Notice>}
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button
            variant="primary"
            busy={remove.isPending}
            onClick={() => remove.mutate({ id: playlist.id, builtToo }, { onSuccess: onClose })}
          >
            Remove
          </Button>
        </div>
      </div>
    </Dialog>
  )
}

// --- builder ---------------------------------------------------------------------------------

/** Library → Playlists → a playlist: its image and details, and every song in it as last
 * built, in its order. */
export function PlaylistSongsPage() {
  const { active, blocker } = useLibrary()
  const id = Number(useParams().id)
  return blocker ?? <PlaylistSongs libraryId={active!.id} id={id} />
}

function PlaylistSongs({ libraryId, id }: { libraryId: number; id: number }) {
  const playlists = usePlaylists(libraryId)
  const playlist = playlists.data?.find((p) => p.id === id)
  const songs = usePlaylistSongs(libraryId, id, playlist?.last_built_at)
  const setTracks = useSetPlaylistTracks(libraryId, id)
  // A change just made (one moved or taken out), shown until the playlist's own list has it.
  const [changed, setChanged] = useState<{ keys: number[]; of: unknown } | null>(null)
  // The one being dragged, and where it would go (its place among the rest).
  const [drag, setDrag] = useState<{ key: number; over: number } | null>(null)
  const [info, setInfo] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const [error, setError] = useState<string | null>(null)
  if (playlists.isPending) return <Spinner />
  if (playlists.isError) return <Notice tone="error">{errorMessage(playlists.error)}</Notice>
  // Not (or no longer, once deleted) one of this person's playlists.
  if (!playlist) return <Navigate to="/library/playlists" replace />
  const result = playlist.last_result as Result
  const building = playlist.status === 'queued' || playlist.status === 'running'
  const all = songs.data?.songs ?? []
  const shown = changed && changed.of === songs.data ? changed.keys.flatMap((k) => all.find((s) => s.item_key === k) ?? []) : all
  const editable = playlist.by_hand && !building
  const save = (keys: number[]) => {
    setError(null)
    setChanged({ keys, of: songs.data })
    setTracks.mutate(keys, {
      onError: (e) => {
        setChanged(null)
        setError(errorMessage(e))
      },
    })
  }
  /** Moves it to that place among the rest. */
  const moveTo = (key: number, place: number) => {
    const rest = shown.map((s) => s.item_key).filter((k) => k !== key)
    const at = Math.max(0, Math.min(place, rest.length))
    const keys = [...rest.slice(0, at), key, ...rest.slice(at)]
    if (keys.some((k, i) => k !== shown[i].item_key)) save(keys)
  }
  const placeAt = (from: Element, y: number, key: number) => {
    const others = [...(from.closest('ol')?.querySelectorAll<HTMLElement>('[data-track]') ?? [])].filter(
      (r) => r.dataset.track !== String(key),
    )
    const i = others.findIndex((r) => y < r.getBoundingClientRect().top + r.getBoundingClientRect().height / 2)
    return i === -1 ? others.length : i
  }
  return (
    <div className="space-y-6">
      <Link to="/library/playlists" className="inline-flex items-center gap-1 text-sm text-muted hover:text-text">
        ← Playlists
      </Link>
      <div className="flex flex-col gap-5 sm:flex-row sm:items-end">
        <PlaylistPicture
          libraryId={libraryId}
          playlist={playlist}
          className="pop-art w-40 shrink-0 self-center rounded-xl shadow-lg sm:self-auto"
        />
        <div className="min-w-0 flex-1 space-y-2">
          <h1 className="text-3xl font-bold tracking-tight">{playlist.name}</h1>
          {playlist.description && <p className="text-sm leading-relaxed text-muted">{playlist.description}</p>}
          <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-muted">
            {building ? (
              <span className="inline-flex items-center gap-2">
                <Spinner small /> Building…
              </span>
            ) : (
              <StatusBadge playlist={playlist} />
            )}
            {result.count !== undefined && <span>{songsAndLength(result)}</span>}
            <span>{playlist.by_hand ? 'Made by hand' : scheduleText(playlist.schedule)}</span>
          </p>
          <PlaylistActions
            libraryId={libraryId}
            playlist={playlist}
            onInfo={() => setInfo(true)}
            onDelete={() => setDeleting(true)}
            onError={setError}
            className="-ml-1.5 flex gap-0.5"
            buttonClass="grid size-8 place-items-center rounded-md text-muted hover:bg-surface-2 hover:text-text"
          />
        </div>
      </div>
      {error && <Notice tone="error">{error}</Notice>}
      <Card>
        {songs.isPending ? (
          <Spinner />
        ) : songs.isError ? (
          <Notice tone="error">{errorMessage(songs.error)}</Notice>
        ) : shown.length === 0 ? (
          <p className="text-sm text-muted">
            {songs.data.built ? 'No tracks in it: its rules match none right now.' : 'Not built yet: its tracks show here once it’s built.'}
          </p>
        ) : (
          <ol className="-my-2 divide-y divide-border" aria-label="Tracks">
            {shown.map((s, i) => (
              <li
                key={s.item_key}
                data-track={s.item_key}
                className={`relative flex items-center gap-3 py-2 text-sm ${drag?.key === s.item_key ? 'opacity-40' : ''}`}
                {...menuProps(() => ({
                  kind: 'song',
                  libraryId,
                  key: s.item_key,
                  title: s.title,
                  artist: s.artist,
                  album: s.album,
                  albumKey: s.album_key,
                  artistKey: s.artist_key,
                  thumb: s.thumb,
                  songs: shown.map((x) => x.item_key),
                }))}
              >
                {/* (Where the one dragged would go: a line before this row, or after the last.) */}
                {drag !== null &&
                  drag.key !== s.item_key &&
                  drag.over === shown.filter((x) => x.item_key !== drag.key).findIndex((x) => x.item_key === s.item_key) && (
                    <span aria-hidden className="absolute inset-x-0 -top-px z-[1] h-0.5 rounded bg-accent" />
                  )}
                {drag !== null && drag.key !== s.item_key && i === shown.length - 1 && drag.over >= shown.length - 1 && (
                  <span aria-hidden className="absolute inset-x-0 -bottom-px z-[1] h-0.5 rounded bg-accent" />
                )}
                {editable && shown.length > 1 && (
                  <Tooltip content="Drag it to move it, or the arrow keys here">
                    <button
                      type="button"
                      aria-label={`Move ${s.title}`}
                      className="-mx-1.5 grid size-7 shrink-0 cursor-grab touch-none place-items-center rounded-md text-muted hover:bg-surface-2 hover:text-text active:cursor-grabbing"
                      onPointerDown={(e) => {
                        if (e.button !== 0) return
                        e.preventDefault()
                        e.currentTarget.setPointerCapture(e.pointerId)
                        setDrag({ key: s.item_key, over: i })
                      }}
                      onPointerMove={(e) => {
                        if (drag?.key !== s.item_key) return
                        const over = placeAt(e.currentTarget, e.clientY, s.item_key)
                        if (over !== drag.over) setDrag({ key: s.item_key, over })
                      }}
                      onPointerUp={() => {
                        if (drag?.key !== s.item_key) return
                        setDrag(null)
                        moveTo(s.item_key, drag.over)
                      }}
                      onPointerCancel={() => setDrag(null)}
                      onKeyDown={(e) => {
                        if (e.key !== 'ArrowUp' && e.key !== 'ArrowDown') return
                        e.preventDefault()
                        moveTo(s.item_key, i + (e.key === 'ArrowUp' ? -1 : 1))
                      }}
                    >
                      <Icon name="grip" />
                    </button>
                  </Tooltip>
                )}
                <span className="w-7 shrink-0 text-right text-xs text-muted tabular-nums">{i + 1}</span>
                <Artwork
                  libraryId={libraryId}
                  path={s.thumb}
                  title={s.album ?? s.title}
                  size={96}
                  className="size-10 shrink-0 rounded-md!"
                />
                <div className="min-w-0 flex-1">
                  <p className="truncate font-medium">{s.title}</p>
                  <p className="truncate text-xs text-muted">
                    {s.artist_key ? (
                      <Link
                        to={`/library/artists/${s.artist_key}`}
                        className="hover:text-text hover:underline"
                        {...menuProps({ kind: 'artist', libraryId, key: s.artist_key, title: s.artist ?? 'Artist' })}
                      >
                        {s.artist}
                      </Link>
                    ) : (
                      s.artist
                    )}
                    {s.album && (
                      <>
                        {' · '}
                        {s.album_key ? (
                          <Link
                            to={`/library/albums/${s.album_key}`}
                            className="hover:text-text hover:underline"
                            {...menuProps({
                              kind: 'album',
                              libraryId,
                              key: s.album_key,
                              title: s.album,
                              artist: s.artist,
                              artistKey: s.artist_key,
                              thumb: s.thumb,
                            })}
                          >
                            {s.album}
                          </Link>
                        ) : (
                          s.album
                        )}
                      </>
                    )}
                  </p>
                </div>
                <span className="max-sm:hidden">
                  <RateStars libraryId={libraryId} itemKey={s.item_key} value={s.rating} label={`Rate ${s.title}`} size="size-3.5" />
                </span>
                <span className="w-10 shrink-0 text-right text-xs text-muted tabular-nums">{formatDuration(s.duration_ms)}</span>
                {editable && shown.length > 1 && (
                  <Tooltip content="Take it out of the playlist">
                    <button
                      type="button"
                      aria-label={`Take ${s.title} out of the playlist`}
                      onClick={() => save(shown.map((x) => x.item_key).filter((k) => k !== s.item_key))}
                      className="-mr-1.5 grid size-7 shrink-0 place-items-center rounded-md text-muted hover:bg-surface-2 hover:text-text"
                    >
                      <Icon name="remove" />
                    </button>
                  </Tooltip>
                )}
              </li>
            ))}
          </ol>
        )}
      </Card>
      {info && <PlaylistInfo libraryId={libraryId} playlist={playlist} onClose={() => setInfo(false)} />}
      {deleting && <DeleteDialog libraryId={libraryId} playlist={playlist} onClose={() => setDeleting(false)} />}
    </div>
  )
}

export function PlaylistEditorPage() {
  const { active, blocker } = useLibrary()
  const { id } = useParams()
  const playlistId = id && id !== 'new' ? Number(id) : null
  return (
    <>
      <div className="mb-4">
        <Link to="/library/playlists" className="text-sm text-muted hover:text-text">
          ← All playlists
        </Link>
        <h2 className="mt-1 text-xl font-bold tracking-tight">{playlistId === null ? 'New playlist' : 'Edit playlist'}</h2>
      </div>
      {blocker ??
        (playlistId === null ? <Builder libraryId={active!.id} initial={null} /> : <LoadPlaylist libraryId={active!.id} id={playlistId} />)}
    </>
  )
}

function LoadPlaylist({ libraryId, id }: { libraryId: number; id: number }) {
  const playlist = usePlaylist(libraryId, id)
  if (playlist.isPending) return <Spinner />
  if (playlist.isError) return <Notice tone="error">{errorMessage(playlist.error)}</Notice>
  return <Builder key={id} libraryId={libraryId} initial={playlist.data} />
}

type Draft = {
  name: string
  description: string
  schedule: Schedule
  artists: SeedArtist[]
  tracks: SeedTrack[]
  /** Also your forgotten favourites (found again at each refresh). */
  forgotten: boolean
  /** Also the tracks you last heard ten years ago or more (found again at each refresh). */
  longUnheard: boolean
  /** Also every song with one of these words in its title (found again at each refresh). */
  titleWords: string[]
  /** Also the best songs of albums added lately ("Fresh picks", found again at each refresh). */
  newAlbums: NewAlbums | null
  /** Also every cover song in the library (found again at each refresh). */
  allCovers: boolean
  /** Every song in the library, like Library Radio (best with the dials). */
  wholeLibrary: boolean
  /** Also the tracks that sound like the chosen artists' (found again at each refresh). */
  sound: Sound | null
  /** Which way a shuffled pick leans. */
  dials: DialValues
  /** ...and on the server's own dials, by slug. */
  ownDials: Record<string, number>
  minRating: number | null
  includeUnrated: boolean
  topPercent: number
  op: Op
  limit: number
  order: Order
  genres: string[]
  /** Only songs whose album or artist has one of these. */
  tags: RuleTag[]
  covers: CoversRule
  lyrics: LyricsRule
  /** Leaves out the tracks whose files are all in these music folders (by id). */
  notFolders: number[]
  /** Only tracks the analysis hears this instrument in. */
  instrument: Instrument | null
  /** Its image. */
  art: PlaylistArt
}

type RuleTag = { id: number; name: string; kind: string }
type NamedArtist = { key: number; name: string }
type Sound = { astray: number; notArtists: NamedArtist[] }

function draftFrom(p: PlaylistDetail | null, forgotten = false): Draft {
  const d = p?.definition as Definition | undefined
  const display = (p?.display ?? {}) as { genres?: string[]; tags?: RuleTag[]; not_artists?: NamedArtist[] }
  const ruleTags = d?.rules?.tags ?? []
  return {
    name: p?.name ?? '',
    description: p?.description ?? '',
    schedule: p?.schedule ?? 'manual',
    artists: p?.seed_artists ?? [],
    tracks: p?.seed_tracks ?? [],
    forgotten: d?.forgotten ?? forgotten,
    longUnheard: d?.long_unheard ?? false,
    titleWords: d?.title_words ?? [],
    newAlbums: d?.new_albums ? { days: d.new_albums.days ?? 30, per_album: d.new_albums.per_album ?? 3 } : null,
    allCovers: d?.all_covers ?? false,
    wholeLibrary: d?.whole_library ?? false,
    sound: d?.sound
      ? {
          astray: d.sound.astray ?? 1,
          // (Names come from the display copy, as the tags' do.)
          notArtists: (d.sound.not_artists ?? []).map((key) => display.not_artists?.find((a) => a.key === key) ?? { key, name: `#${key}` }),
        }
      : null,
    dials: { ...NO_DIALS, ...d?.dials },
    ownDials: d?.own_dials ?? {},
    minRating: d?.rules?.min_rating ?? null,
    includeUnrated: d?.rules?.include_unrated ?? true,
    topPercent: d?.rules?.top_percent ?? 0,
    op: d?.rules?.op ?? 'AND',
    limit: d ? (d.limit ?? 0) : 100,
    order: d?.order ?? 'random',
    genres: display.genres ?? [],
    // Names come from the display copy; a tag without one still filters.
    tags: ruleTags.map((id) => display.tags?.find((t) => t.id === id) ?? { id, name: `#${id}`, kind: 'genre' }),
    covers: d?.rules?.covers ?? 'any',
    lyrics: d?.rules?.lyrics ?? 'any',
    notFolders: d?.rules?.not_folders ?? [],
    instrument: instrumentOf(d?.rules?.instrument),
    // A new playlist: the server's default preset.
    art: p?.art ?? { kind: 'preset', gigs: false, seed: 0, name_on_upload: true },
  }
}

/** Something to pick songs from: artists, songs, or a rule that finds them. */
function hasSource(draft: Draft) {
  return draft.artists.length > 0 || draft.tracks.length > 0 || hasFinder(draft)
}

/** A rule that finds songs by itself (forgotten favourites, new albums, title words, covers). */
function hasFinder(draft: Draft) {
  return (
    draft.forgotten || draft.longUnheard || draft.newAlbums !== null || draft.titleWords.length > 0 || draft.allCovers || draft.wholeLibrary
  )
}

function definitionOf(draft: Draft): Definition | null {
  if (!hasSource(draft)) return null
  return {
    artists: draft.artists.map((a) => a.item_key),
    tracks: draft.tracks.map((t) => t.item_key),
    forgotten: draft.forgotten,
    long_unheard: draft.longUnheard,
    new_albums: draft.newAlbums,
    title_words: draft.titleWords,
    all_covers: draft.allCovers,
    whole_library: draft.wholeLibrary,
    sound:
      draft.sound && draft.artists.length > 0
        ? { astray: draft.sound.astray, not_artists: draft.sound.notArtists.map((a) => a.key) }
        : null,
    dials: draft.dials,
    // (Only those turned: a dial left in the middle says nothing.)
    own_dials: turnedOwnDials(draft.ownDials),
    rules: {
      min_rating: draft.minRating,
      include_unrated: draft.includeUnrated,
      top_percent: draft.topPercent || null,
      op: draft.op,
      tags: draft.tags.map((t) => t.id),
      covers: draft.covers,
      lyrics: draft.lyrics,
      not_folders: draft.notFolders,
      instrument: draft.instrument,
    },
    limit: draft.limit || null,
    order: draft.order,
  }
}

function Builder({ libraryId, initial }: { libraryId: number; initial: PlaylistDetail | null }) {
  const navigate = useNavigate()
  const [params] = useSearchParams()
  // From History → Rediscover ("Make a playlist"): forgotten favourites, refreshed weekly.
  const [draft, setDraft] = useState<Draft>(() => {
    const fromRediscover = !initial && params.get('forgotten') === '1'
    const start = draftFrom(initial, fromRediscover)
    if (fromRediscover) return { ...start, name: 'Forgotten favourites', schedule: 'weekly' }
    // From the word cloud (Library → Stats): songs about a word, refreshed weekly.
    const word = !initial ? params.get('word')?.trim() : null
    if (word) return { ...start, titleWords: [word], name: `Tracks about ${word}`, schedule: 'weekly' }
    return start
  })
  const set = (patch: Partial<Draft>) => setDraft((d) => ({ ...d, ...patch }))
  const definition = useDebounced(definitionOf(draft), 350)
  const save = useSavePlaylist(libraryId, initial?.id ?? null)

  const addArtists = (artists: SeedArtist[]) =>
    setDraft((d) => {
      const have = new Set(d.artists.map((a) => a.item_key))
      return { ...d, artists: [...d.artists, ...artists.filter((a) => !have.has(a.item_key))] }
    })
  const addTrack = (track: SeedTrack) =>
    setDraft((d) => (d.tracks.some((t) => t.item_key === track.item_key) ? d : { ...d, tracks: [...d.tracks, track] }))

  const submit = () => {
    const def = definitionOf(draft)
    if (!def) return
    save.mutate(
      {
        name: draft.name.trim(),
        description: draft.description.trim() || null,
        schedule: draft.schedule,
        definition: def,
        display: { genres: draft.genres, tags: draft.tags, not_artists: draft.sound?.notArtists ?? [] },
        art: draft.art,
      },
      { onSuccess: () => navigate('/library/playlists') },
    )
  }
  const canSave = draft.name.trim().length > 0 && definitionOf(draft) !== null

  // From a tag page ("Make a playlist"): its top artists, only songs with the tag.
  const started = useRef(false)
  const [startError, setStartError] = useState<string | null>(null)
  useEffect(() => {
    const tagId = Number(params.get('tag'))
    if (initial || !tagId || started.current) return
    started.current = true
    const name = params.get('name') ?? ''
    const kind = params.get('kind') ?? 'genre'
    fetchTagArtists(libraryId, tagId)
      .then((artists) => {
        addArtists(artists)
        setDraft((d) => ({
          ...d,
          name: d.name || name,
          genres: name && !d.genres.includes(name) ? [...d.genres, name] : d.genres,
          tags: d.tags.some((t) => t.id === tagId) ? d.tags : [...d.tags, { id: tagId, name, kind }],
        }))
      })
      .catch((e: unknown) => setStartError(errorMessage(e)))
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once, from the address it opened with
  }, [])

  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,26rem)]">
      <div className="space-y-4">
        <Card title="1. Start from">
          <StartFrom
            libraryId={libraryId}
            onArtist={(a) => addArtists([a])}
            onTrack={addTrack}
            onGenre={(name, artists) => {
              addArtists(artists)
              setDraft((d) => (d.genres.includes(name) ? d : { ...d, genres: [...d.genres, name] }))
            }}
          />
          {startError && <Notice tone="error">{startError}</Notice>}
          {/* Rules that find tracks by themselves (found again at each refresh): any of them. */}
          <div className="mt-4 space-y-2">
            <p className="text-sm text-muted">Also, found again at each refresh:</p>
            <Toggles<Found>
              label="Also, found again at each refresh"
              on={(Object.keys(FOUND) as Found[]).filter((k) => foundOn(draft, k))}
              options={(Object.keys(FOUND) as Found[]).map((k) => [k, FOUND[k].name])}
              tips={Object.fromEntries((Object.keys(FOUND) as Found[]).map((k) => [k, FOUND[k].about]))}
              onToggle={(k, on) => setDraft((d) => foundSet(d, k, on))}
            />
            {draft.newAlbums && (
              <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
                <span>New albums: added in the last</span>
                <Select
                  size="sm"
                  label="Albums added in the last"
                  value={draft.newAlbums.days}
                  options={FRESH_DAYS}
                  onChange={(days) => set({ newAlbums: { ...draft.newAlbums!, days } })}
                />
                <span>· the top</span>
                <Select
                  size="sm"
                  label="Tracks from each album"
                  value={draft.newAlbums.per_album}
                  options={FRESH_SONGS}
                  onChange={(per_album) => set({ newAlbums: { ...draft.newAlbums!, per_album } })}
                />
                <span>of each</span>
              </div>
            )}
          </div>
          {draft.titleWords.length > 0 && (
            <ul className="mt-3 flex flex-wrap gap-1.5" aria-label="Words in the title">
              {draft.titleWords.map((w) => (
                <Removable key={w} label={`Remove “${w}”`} onRemove={() => set({ titleWords: draft.titleWords.filter((x) => x !== w) })}>
                  Tracks with “{w}” in the title
                </Removable>
              ))}
            </ul>
          )}
          <Chosen draft={draft} libraryId={libraryId} set={set} />
        </Card>
        {(draft.artists.length > 0 || draft.tracks.length > 0) && (
          <Suggestions libraryId={libraryId} draft={draft} onArtist={(a) => addArtists([a])} onTrack={addTrack} />
        )}
        <Card title="2. Keep">
          <Rules draft={draft} set={set} libraryId={libraryId} />
        </Card>
        <Card title="3. Save">
          <div className="space-y-3">
            <label className="block text-sm">
              <span className="mb-1 block font-medium">Name</span>
              <input
                value={draft.name}
                maxLength={200}
                onChange={(e) => set({ name: e.target.value })}
                placeholder="Like Trip hop essentials"
                className={`w-full ${fieldClass}`}
              />
            </label>
            <label className="block text-sm">
              <span className="mb-1 block font-medium">
                Description <span className="font-normal text-muted">(optional)</span>
              </span>
              <textarea
                value={draft.description}
                maxLength={2000}
                rows={2}
                onChange={(e) => set({ description: e.target.value })}
                className={`w-full ${fieldClass}`}
              />
            </label>
            <div className="space-y-1.5">
              <span className="block text-sm font-medium">Image</span>
              <PlaylistImagePicker
                libraryId={libraryId}
                title={draft.name}
                art={draft.art}
                onChange={(art) => set({ art })}
                artistKey={draft.artists[0]?.item_key ?? null}
              />
            </div>
            <div className="flex flex-wrap items-center gap-3">
              <Select label="Refresh" value={draft.schedule} options={SCHEDULES} onChange={(schedule) => set({ schedule })} />
              <p className="text-xs text-muted">A refresh picks the tracks again and replaces them in the same playlist.</p>
            </div>
            {save.isError && <Notice tone="error">{errorMessage(save.error)}</Notice>}
            <div className="flex gap-2">
              <Button variant="primary" onClick={submit} disabled={!canSave} busy={save.isPending}>
                {initial ? 'Save and update' : 'Create'}
              </Button>
              <Link to="/library/playlists" className={buttonClass('ghost')}>
                Cancel
              </Link>
            </div>
          </div>
        </Card>
      </div>
      <div className="min-w-0 lg:sticky lg:top-4 lg:self-start">
        <Preview libraryId={libraryId} definition={definition} />
      </div>
    </div>
  )
}

/** The rules that find tracks by themselves, as the builder's "found again" choices. */
type Found = 'forgotten' | 'unheard' | 'fresh' | 'covers' | 'library'
const FOUND: Record<Found, { name: string; about: string }> = {
  forgotten: {
    name: 'Your forgotten favourites',
    about: 'Tracks you’ve rated 4½ stars or more but haven’t played for a year or more.',
  },
  unheard: { name: 'Not heard in 10 years', about: 'Tracks you last played ten years ago or more.' },
  fresh: { name: 'The best of new albums', about: 'Each recently added album’s most popular tracks.' },
  covers: {
    name: 'Every cover',
    about:
      'Every track in the library that’s a cover of another track. To find them, turn on the SecondHandSongs source in Settings → Services → Music.',
  },
  library: {
    name: 'Your whole library',
    about:
      'Every track, like a library radio. Turn the DJ dials (under Keep) to lean it calmer or louder, towards the hits or the deep cuts, and towards your favourites.',
  },
}

function foundOn(d: Draft, k: Found): boolean {
  return k === 'forgotten'
    ? d.forgotten
    : k === 'unheard'
      ? d.longUnheard
      : k === 'fresh'
        ? d.newAlbums !== null
        : k === 'covers'
          ? d.allCovers
          : d.wholeLibrary
}

/** A rule turned on or off (some name the playlist, and set how it's built, when they come on). */
function foundSet(d: Draft, k: Found, on: boolean): Draft {
  const named = (name: string) => (d.name.trim() ? d.name : name)
  if (k === 'forgotten') return { ...d, forgotten: on }
  if (k === 'unheard') return { ...d, longUnheard: on }
  if (k === 'fresh')
    // Fresh picks: named and refreshed weekly unless already chosen otherwise.
    return on
      ? {
          ...d,
          newAlbums: { days: 30, per_album: 3 },
          name: named('Fresh picks'),
          schedule: d.schedule === 'manual' ? 'weekly' : d.schedule,
        }
      : { ...d, newAlbums: null }
  if (k === 'covers') return on ? { ...d, allCovers: true, name: named('Covers') } : { ...d, allCovers: false }
  // Like Library Radio: named, shuffled, and with a size for the dials to pick.
  return on
    ? { ...d, wholeLibrary: true, name: named('Library mix'), order: 'random', limit: d.limit || 100 }
    : { ...d, wholeLibrary: false }
}

function StartFrom({
  libraryId,
  onArtist,
  onTrack,
  onGenre,
}: {
  libraryId: number
  onArtist: (a: SeedArtist) => void
  onTrack: (t: SeedTrack) => void
  onGenre: (name: string, artists: SeedArtist[]) => void
}) {
  const [query, setQuery] = useState('')
  const q = useDebounced(query.trim(), 250)
  const results = usePlaylistSearch(libraryId, q)
  const genres = useTags(libraryId, 'genre')
  const styles = useTags(libraryId, 'style')
  const moods = useTags(libraryId, 'mood')
  const [genreError, setGenreError] = useState<string | null>(null)
  const [loadingGenre, setLoadingGenre] = useState(false)

  const tagOptions = [
    { value: 0, label: 'Add a genre, style, or mood’s top artists…' },
    ...(genres.data ?? []).map((t) => ({ value: t.id, label: t.name, group: 'Genres' })),
    ...(styles.data ?? []).map((t) => ({ value: t.id, label: t.name, group: 'Styles' })),
    ...(moods.data ?? []).map((t) => ({ value: t.id, label: t.name, group: 'Moods' })),
  ]
  const pickTag = async (id: number) => {
    if (!id) return
    const name = tagOptions.find((o) => o.value === id)?.label ?? ''
    setGenreError(null)
    setLoadingGenre(true)
    try {
      const artists = await fetchTagArtists(libraryId, id)
      if (artists.length === 0) setGenreError(`No artists found for ${name}.`)
      else onGenre(name, artists)
    } catch (e) {
      setGenreError(errorMessage(e))
    } finally {
      setLoadingGenre(false)
    }
  }

  const showResults = q.length >= 2 && query.trim().length >= 2
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-2">
        <input
          type="search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={(e) => e.key === 'Escape' && setQuery('')}
          placeholder="Search artists and tracks"
          aria-label="Search artists and tracks"
          className={`min-w-0 flex-1 basis-56 ${fieldClass}`}
        />
        <Select label="Genre, style, or mood" className="max-w-full" value={0} options={tagOptions} onChange={(id) => void pickTag(id)} />
        {loadingGenre && <Spinner small />}
      </div>
      {genreError && <Notice tone="warn">{genreError}</Notice>}
      {showResults && (
        <div className="rounded-xl border border-border bg-surface-2/50 p-2">
          {results.isPending ? (
            <Spinner small />
          ) : results.isError ? (
            <Notice tone="error">{errorMessage(results.error)}</Notice>
          ) : results.data.artists.length + results.data.tracks.length === 0 ? (
            <p className="px-2 py-1 text-sm text-muted">Nothing in your library matches “{q}”.</p>
          ) : (
            <div className="grid gap-2 sm:grid-cols-2">
              <ResultGroup title="Artists">
                {results.data.artists.map((a) => (
                  <ResultRow
                    key={a.item_key}
                    libraryId={libraryId}
                    thumb={a.thumb}
                    title={a.title}
                    round
                    onAdd={() => onArtist(a)}
                    label={`Add ${a.title}`}
                  />
                ))}
              </ResultGroup>
              <ResultGroup title="Tracks">
                {results.data.tracks.map((t) => (
                  <ResultRow
                    key={t.item_key}
                    libraryId={libraryId}
                    thumb={t.thumb}
                    title={t.title}
                    subtitle={t.artist}
                    onAdd={() => onTrack(t)}
                    label={`Add ${t.title}${t.artist ? ` by ${t.artist}` : ''}`}
                  />
                ))}
              </ResultGroup>
            </div>
          )}
        </div>
      )}
    </div>
  )
}

function ResultGroup({ title, children }: { title: string; children: ReactNode[] }) {
  if (children.length === 0) return null
  return (
    <div>
      <h3 className="px-2 pb-1 text-[11px] font-semibold uppercase tracking-wider text-muted">{title}</h3>
      <ul>{children}</ul>
    </div>
  )
}

function ResultRow({
  libraryId,
  thumb,
  title,
  subtitle,
  round = false,
  onAdd,
  label,
}: {
  libraryId: number
  thumb: string | null
  title: string
  subtitle?: string | null
  round?: boolean
  onAdd: () => void
  label: string
}) {
  return (
    <li>
      <button
        type="button"
        onClick={onAdd}
        aria-label={label}
        className="flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left hover:bg-surface-2"
      >
        <Artwork libraryId={libraryId} path={thumb} title={title} size={64} round={round} className="size-8 shrink-0 text-xs" />
        <span className="min-w-0 flex-1">
          <span className="block truncate text-sm">{title}</span>
          {subtitle && <span className="block truncate text-xs text-muted">{subtitle}</span>}
        </span>
        <span className="text-accent" aria-hidden>
          +
        </span>
      </button>
    </li>
  )
}

function Chosen({ draft, libraryId, set }: { draft: Draft; libraryId: number; set: (patch: Partial<Draft>) => void }) {
  if (draft.artists.length === 0 && draft.tracks.length === 0)
    return hasFinder(draft) ? null : (
      <p className="mt-3 text-sm text-muted">Nothing chosen yet. Artists bring all their tracks; tracks are always included.</p>
    )
  return (
    <div className="mt-4 space-y-3">
      {draft.artists.length > 0 && (
        <div>
          <div className="mb-1.5 flex items-center justify-between gap-2">
            <h3 className="text-sm font-medium">
              Artists <span className="text-muted">({draft.artists.length})</span>
            </h3>
            <button type="button" className="text-xs text-muted hover:text-text" onClick={() => set({ artists: [], genres: [] })}>
              Clear
            </button>
          </div>
          <ul className="flex flex-wrap gap-1.5">
            {draft.artists.map((a) => (
              <Removable
                key={a.item_key}
                label={`Remove ${a.title}`}
                onRemove={() => set({ artists: draft.artists.filter((x) => x.item_key !== a.item_key) })}
              >
                <Artwork libraryId={libraryId} path={a.thumb} title={a.title} size={64} round className="-ml-2 size-5 text-[10px]" />
                {a.title}
              </Removable>
            ))}
          </ul>
          {draft.genres.length > 0 && <p className="mt-1.5 text-xs text-muted">Started from {draft.genres.join(', ')}.</p>}
          <SoundsLike libraryId={libraryId} draft={draft} set={set} />
        </div>
      )}
      {draft.tracks.length > 0 && (
        <div>
          <h3 className="mb-1.5 text-sm font-medium">
            Tracks <span className="text-muted">({draft.tracks.length}, always included)</span>
          </h3>
          <ul className="flex flex-wrap gap-1.5">
            {draft.tracks.map((t) => (
              <Removable
                key={t.item_key}
                label={`Remove ${t.title}`}
                onRemove={() => set({ tracks: draft.tracks.filter((x) => x.item_key !== t.item_key) })}
              >
                {t.artist && <span className="text-muted">{t.artist} ·</span>}
                {t.title}
              </Removable>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}

const ASTRAY: [string, string][] = [
  ['0', 'Closest'],
  ['1', 'Close'],
  ['2', 'Some way'],
  ['3', 'Further'],
  ['4', 'Furthest'],
]

/** A sound of your own: also the tracks that sound like the chosen artists', by Humpback's
 * own analysis (so only once there is one), how far astray it may go, and the artists it
 * mustn't sound like. */
function SoundsLike({ libraryId, draft, set }: { libraryId: number; draft: Draft; set: (patch: Partial<Draft>) => void }) {
  const analysed = useSonicStatus(libraryId).data?.available ?? false
  const [q, setQ] = useState('')
  const search = usePlaylistSearch(libraryId, draft.sound ? q.trim() : '')
  const sound = draft.sound
  if (!analysed && !sound) return null
  const taken = new Set([...draft.artists.map((a) => a.item_key), ...(sound?.notArtists ?? []).map((a) => a.key)])
  return (
    <section aria-label="Sounds like them" className="mt-3 space-y-2.5 rounded-xl border border-border p-3">
      <div className="flex items-center justify-between gap-3">
        <div>
          <h4 id="sounds-like" className="text-sm font-medium">
            <Help text="Tracks by anyone that sound like these artists, repopulated at each refresh. Works best with ten or more artists.">
              Also what sounds like them
            </Help>
          </h4>
        </div>
        <Switch on={sound !== null} onChange={(on) => set({ sound: on ? { astray: 1, notArtists: [] } : null })} labelledBy="sounds-like" />
      </div>
      {sound && (
        <>
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-sm">How far astray</span>
            <Segmented
              label="How far astray"
              size="sm"
              value={String(sound.astray)}
              options={ASTRAY}
              onChange={(v) => set({ sound: { ...sound, astray: Number(v) } })}
            />
          </div>
          <div className="space-y-1.5">
            <p className="text-sm">
              But not like <span className="text-xs text-muted">(tracks nearer to these artists’ are left out)</span>
            </p>
            {sound.notArtists.length > 0 && (
              <ul className="flex flex-wrap gap-1.5">
                {sound.notArtists.map((a) => (
                  <Removable
                    key={a.key}
                    label={`Remove ${a.name}`}
                    onRemove={() => set({ sound: { ...sound, notArtists: sound.notArtists.filter((x) => x.key !== a.key) } })}
                  >
                    {a.name}
                  </Removable>
                ))}
              </ul>
            )}
            <SearchPick
              placeholder="Add an artist it mustn’t sound like…"
              query={q}
              onQuery={setQ}
              found={(search.data?.artists ?? []).filter((a) => !taken.has(a.item_key)).map((a) => ({ key: a.item_key, label: a.title }))}
              loading={search.isFetching}
              onPick={(f) => {
                set({ sound: { ...sound, notArtists: [...sound.notArtists, { key: f.key, name: f.label }] } })
                setQ('')
              }}
            />
          </div>
        </>
      )}
    </section>
  )
}

function AddChip({ children, onAdd, label }: { children: ReactNode; onAdd: () => void; label: string }) {
  return (
    <li>
      <button
        type="button"
        onClick={onAdd}
        aria-label={label}
        className="inline-flex items-center gap-1.5 rounded-full border border-dashed border-border px-3 py-1 text-sm text-muted hover:border-accent hover:text-text"
      >
        <span className="text-accent" aria-hidden>
          +
        </span>
        {children}
      </button>
    </li>
  )
}

function Suggestions({
  libraryId,
  draft,
  onArtist,
  onTrack,
}: {
  libraryId: number
  draft: Draft
  onArtist: (a: SeedArtist) => void
  onTrack: (t: SeedTrack) => void
}) {
  const artistKeys = draft.artists.map((a) => a.item_key)
  const trackKeys = draft.tracks.map((t) => t.item_key)
  const suggestions = useSuggestions(libraryId, artistKeys, trackKeys)
  const chosenArtists = new Set(artistKeys)
  const chosenTracks = new Set(trackKeys)
  const data = suggestions.data
  const similar = data?.similar.filter((a) => !chosenArtists.has(a.item_key)) ?? []
  const sonicArtists = data?.sonic_artists.filter((a) => !chosenArtists.has(a.item_key)) ?? []
  const sonicTracks = data?.sonic_tracks.filter((t) => !chosenTracks.has(t.item_key)) ?? []
  const empty = data && similar.length + sonicArtists.length + sonicTracks.length === 0

  return (
    <Card
      title="Add more like these"
      action={
        similar.length > 1 ? (
          <Button variant="ghost" size="xs" onClick={() => similar.forEach(onArtist)}>
            Add all similar
          </Button>
        ) : undefined
      }
    >
      {suggestions.isPending ? (
        <Spinner small />
      ) : suggestions.isError ? (
        <Notice tone="error">{errorMessage(suggestions.error)}</Notice>
      ) : empty ? (
        <p className="text-sm text-muted">No suggestions for these in your library.</p>
      ) : (
        <div className="space-y-3">
          {similar.length > 0 && (
            <SuggestionRow title="Similar artists">
              {similar.map((a) => (
                <AddChip key={a.item_key} onAdd={() => onArtist(a)} label={`Add ${a.title}`}>
                  {a.title}
                </AddChip>
              ))}
            </SuggestionRow>
          )}
          {sonicArtists.length > 0 && (
            <SuggestionRow title="Sonically similar artists">
              {sonicArtists.map((a) => (
                <AddChip key={a.item_key} onAdd={() => onArtist(a)} label={`Add ${a.title}`}>
                  {a.title}
                </AddChip>
              ))}
            </SuggestionRow>
          )}
          {sonicTracks.length > 0 && (
            <SuggestionRow title="Sonically similar tracks">
              {sonicTracks.map((t) => (
                <AddChip key={t.item_key} onAdd={() => onTrack(t)} label={`Add ${t.title}`}>
                  {t.artist && <span className="opacity-70">{t.artist} ·</span>}
                  {t.title}
                </AddChip>
              ))}
            </SuggestionRow>
          )}
        </div>
      )}
    </Card>
  )
}

function SuggestionRow({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div>
      <h3 className="mb-1.5 text-xs font-semibold uppercase tracking-wider text-muted">{title}</h3>
      <ul className="flex flex-wrap gap-1.5">{children}</ul>
    </div>
  )
}

/** A rule: its name, then its control. On phones the control sits on the right, under the
 * name when there's no room beside it. */
function RuleRow({ label, help, children }: { label: string; help?: string; children: ReactNode }) {
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
      <span className="font-medium sm:w-40">{help ? <Help text={help}>{label}</Help> : label}</span>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 max-sm:ml-auto max-sm:justify-end">{children}</div>
    </div>
  )
}

/** The music folders a playlist leaves out, and a list to pick another from. */
function FolderRule({ libraryId, value, onChange }: { libraryId: number; value: number[]; onChange: (v: number[]) => void }) {
  const folders = useMusicFolders(libraryId).data ?? []
  return (
    <>
      {value.length > 0 && (
        <ul className="flex flex-wrap gap-1.5">
          {value.map((id) => {
            const name = folders.find((f) => f.id === id)?.name ?? 'A folder that’s gone'
            return (
              <Removable key={id} label={`Stop leaving out ${name}`} onRemove={() => onChange(value.filter((x) => x !== id))}>
                {name}
              </Removable>
            )
          })}
        </ul>
      )}
      <FolderPick libraryId={libraryId} chosen={value} onPick={(f) => onChange([...value, f.id])} />
    </>
  )
}

function Rules({ draft, set, libraryId }: { draft: Draft; set: (patch: Partial<Draft>) => void; libraryId: number }) {
  const both = draft.minRating !== null && draft.topPercent > 0
  const thumbs = useRatingScale().scale === 'thumbs'
  const instruments = useHasInstruments(libraryId, draft.instrument)
  const folders = useHasFolders(libraryId) || draft.notFolders.length > 0
  return (
    <div className="space-y-4 text-sm">
      <TagRule libraryId={libraryId} tags={draft.tags} onChange={(tags) => set({ tags })} />
      {thumbs ? (
        <RuleRow label="Your ratings">
          <Select
            label="Your ratings"
            value={draft.minRating === null ? 'any' : 'liked'}
            options={[
              { value: 'any', label: 'Any' },
              { value: 'liked', label: 'Liked only' },
            ]}
            // (Any like: over two and a half stars, whatever stars it keeps.)
            onChange={(v) => set({ minRating: v === 'liked' ? 6 : null })}
          />
          {draft.minRating !== null && (
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={draft.includeUnrated} onChange={(e) => set({ includeUnrated: e.target.checked })} />
              Include unrated tracks
            </label>
          )}
        </RuleRow>
      ) : (
        <RuleRow label="Your rating at least">
          <StarRating value={draft.minRating} onChange={(minRating) => set({ minRating })} label="Minimum rating" />
          {draft.minRating === null ? (
            <span className="text-xs text-muted">Any (click a star to set)</span>
          ) : (
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={draft.includeUnrated} onChange={(e) => set({ includeUnrated: e.target.checked })} />
              Include unrated tracks
            </label>
          )}
        </RuleRow>
      )}
      <RuleRow label="Popularity">
        <Select
          label="Popularity"
          value={draft.topPercent}
          onChange={(topPercent) => set({ topPercent })}
          options={TOP_PERCENT.map((p) => ({
            value: p,
            label: p === 0 ? 'All tracks' : `Each artist’s top ${p}%`,
          }))}
        />
      </RuleRow>
      <RuleRow label="Covers" help="Tracks found to be covers (Settings → Services → Music).">
        <Select label="Covers" value={draft.covers} onChange={(covers) => set({ covers })} options={COVERS} />
      </RuleRow>
      <RuleRow label="Lyrics" help="In the tracks’ files (or next to them).">
        <Select label="Lyrics" value={draft.lyrics} onChange={(lyrics) => set({ lyrics })} options={LYRICS} />
      </RuleRow>
      {folders && (
        <RuleRow
          label="Leave out folders"
          help="Leaves out the tracks whose files are all in these music folders. A track that’s in another folder too stays in."
        >
          <FolderRule libraryId={libraryId} value={draft.notFolders} onChange={(notFolders) => set({ notFolders })} />
        </RuleRow>
      )}
      {instruments && (
        <RuleRow
          label="Instrument (beta)"
          help="Beta: Humpback’s own guess, based on the sound analysis. It finds tracks where an instrument stands out most, such as a saxophone solo in a track that otherwise has no saxophone."
        >
          <InstrumentPick libraryId={libraryId} value={draft.instrument} onChange={(instrument) => set({ instrument })} />
        </RuleRow>
      )}
      {both && (
        <RuleRow label="Combine">
          <Segmented
            label="Combine rules"
            value={draft.op}
            onChange={(op) => set({ op })}
            options={[
              ['AND', 'Both rules'],
              ['OR', 'Either rule'],
            ]}
          />
        </RuleRow>
      )}
      <RuleRow label="Size">
        <Select
          label="Size"
          value={draft.limit}
          onChange={(limit) => set({ limit })}
          options={LIMITS.map((n) => ({ value: n, label: n === 0 ? 'Every matching track' : `Up to ${n} tracks` }))}
        />
      </RuleRow>
      <RuleRow label="Sort">
        {/* Default: the chosen songs in the order they were added (gig playlists: setlist
            order), then the rest, most popular first. */}
        <Segmented
          label="Sort"
          value={draft.order}
          onChange={(order) => set({ order })}
          options={[
            ['listed', 'Default'],
            ['random', 'Shuffle'],
            ['popular', 'Popularity'],
          ]}
        />
      </RuleRow>
      <DjDials
        libraryId={libraryId}
        value={draft.dials}
        onChange={(dials) => set({ dials })}
        own={draft.ownDials}
        onOwnChange={(ownDials) => set({ ownDials })}
        shuffled={draft.order === 'random'}
        limited={draft.limit > 0}
      />
      <p className="text-xs text-muted">
        Tracks with more than one version (remasters, compilations, and so on) count once. Tracks you chose yourself are always kept.
      </p>
    </div>
  )
}

/** "Only songs with these genres, styles or moods" (on their album or artist). */
function TagRule({ libraryId, tags, onChange }: { libraryId: number; tags: RuleTag[]; onChange: (tags: RuleTag[]) => void }) {
  const genres = useTags(libraryId, 'genre')
  const styles = useTags(libraryId, 'style')
  const moods = useTags(libraryId, 'mood')
  const have = new Set(tags.map((t) => t.id))
  const groups: [string, Schemas['TagOut'][] | undefined][] = [
    ['Genres', genres.data],
    ['Styles', styles.data],
    ['Moods', moods.data],
  ]
  const all = groups.flatMap(([group, list]) => (list ?? []).filter((t) => !have.has(t.id)).map((t) => ({ ...t, group })))
  return (
    <RuleRow label="Only with">
      {tags.map((t) => (
        <span
          key={t.id}
          className="inline-flex items-center gap-1 rounded-full bg-accent/15 py-0.5 pl-2.5 pr-1 text-xs font-medium text-accent"
        >
          {t.name}
          <button
            type="button"
            onClick={() => onChange(tags.filter((x) => x.id !== t.id))}
            aria-label={`Remove ${t.name}`}
            className="rounded-full px-1 hover:bg-accent/20"
          >
            ×
          </button>
        </span>
      ))}
      <Select
        label="Only tracks with a genre, style, or mood"
        size="sm"
        value={0}
        onChange={(id) => {
          const t = all.find((x) => x.id === id)
          if (t) onChange([...tags, { id: t.id, name: t.name, kind: t.kind }])
        }}
        options={[
          { value: 0, label: tags.length ? 'Or…' : 'Any genre, style, or mood' },
          ...all.map((t) => ({ value: t.id, label: t.name, group: t.group })),
        ]}
      />
    </RuleRow>
  )
}

type Song = Schemas['PlaylistSong']

function Preview({ libraryId, definition }: { libraryId: number; definition: Definition | null }) {
  const preview = usePreview(libraryId, definition)
  return (
    <Card title="Preview" action={preview.isFetching ? <Spinner small /> : undefined}>
      {definition === null ? (
        <p className="text-sm text-muted">Choose some artists or tracks to see what the playlist will hold.</p>
      ) : preview.isPending ? (
        <Spinner />
      ) : preview.isError ? (
        <Notice tone="error">{errorMessage(preview.error)}</Notice>
      ) : preview.data.count === 0 ? (
        <p className="text-sm text-muted">No tracks match. Loosen the rules or add more artists.</p>
      ) : (
        <div className="space-y-3">
          <div>
            <p className="font-display text-2xl font-bold">{formatCount(preview.data.count)} tracks</p>
            <p className="text-sm text-muted">
              {formatListeningTime(preview.data.duration_ms)} · {formatCount(preview.data.artists)}{' '}
              {preview.data.artists === 1 ? 'artist' : 'artists'}
              {preview.data.matched > preview.data.count && ` · ${formatCount(preview.data.matched)} match`}
            </p>
          </div>
          <ol className="max-h-[60vh] space-y-1 overflow-y-auto pr-1">
            {preview.data.songs.map((s: Song) => (
              <li key={s.item_key} className="flex items-center gap-2">
                <Artwork libraryId={libraryId} path={s.thumb} title={s.title} size={64} className="size-9 shrink-0 text-xs" />
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-sm">{s.title}</span>
                  <span className="block truncate text-xs text-muted">
                    {s.artist}
                    {s.album && ` · ${s.album}`}
                  </span>
                </span>
                <span className="text-xs tabular-nums text-muted">{formatDuration(s.duration_ms)}</span>
                <PlayButton libraryId={libraryId} itemKey={s.item_key} title={s.title} size="size-7" />
              </li>
            ))}
          </ol>
          {preview.data.count > preview.data.songs.length && (
            <p className="text-xs text-muted">
              Showing {preview.data.songs.length} of {formatCount(preview.data.count)}.
              {definition.order === 'random' && ' The order is shuffled again when the playlist is built.'}
            </p>
          )}
        </div>
      )}
    </Card>
  )
}
