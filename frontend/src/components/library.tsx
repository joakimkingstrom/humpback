import { useState, type CSSProperties } from 'react'
import { Tooltip } from './Tooltip'
import type { Schemas } from '../api/client'
import { imageUrl, useStartSync, useSyncStatus } from '../api/library'
import { errorMessage } from '../api/client'
import { formatCount, formatRelative } from '../format'
import { statTile } from './looks'
import { EMPTY_STAR, liked, useRatingScale } from './ratingScale'
import { Thumb } from './StarRating'
import { Button, Notice, Spinner } from './ui'

/** Square artwork, with a lettered placeholder when there's none (or it fails). */
export function Artwork({
  libraryId,
  path,
  title,
  size = 256,
  round = false,
  className = '',
  style,
}: {
  libraryId: number
  path: string | null | undefined
  title: string
  size?: number
  round?: boolean
  className?: string
  style?: CSSProperties
}) {
  const [failed, setFailed] = useState(false)
  const src = imageUrl(libraryId, path, size)
  const shape = round ? 'rounded-full' : 'rounded-lg'
  if (!src || failed) {
    return (
      <div
        // (Outlined as a picture would be: the same frame, letter or not.)
        className={`pop-art ${size < 200 ? 'pop-thin' : ''} flex aspect-square items-center justify-center bg-surface-2 font-display text-2xl font-bold text-muted ${shape} ${className}`}
        style={style}
        aria-hidden
      >
        {title.slice(0, 1).toUpperCase()}
      </div>
    )
  }
  return (
    <img
      src={src}
      alt=""
      loading="lazy"
      decoding="async"
      onError={() => setFailed(true)}
      className={`pop-art ${size < 200 ? 'pop-thin' : ''} aspect-square bg-surface-2 object-cover ${shape} ${className}`}
      style={style}
    />
  )
}

/** Read-only rating on a 0-10 scale, shown as 5 stars with halves, or for someone who rates
 * with likes, a thumb up or down. */
export function Stars({ rating, className = '' }: { rating: number | null | undefined; className?: string }) {
  const { scale } = useRatingScale()
  if (rating === null || rating === undefined) {
    return <span className={`text-xs text-muted ${className}`}>Unrated</span>
  }
  if (scale === 'thumbs') {
    const up = liked(rating)
    return (
      <span className={`inline-flex items-center text-accent ${className}`} role="img" aria-label={up ? 'Liked' : 'Disliked'}>
        <Thumb down={!up} filled size="size-3.5" />
      </span>
    )
  }
  const stars = rating / 2
  return (
    <span className={`inline-flex items-center gap-px text-accent ${className}`} role="img" aria-label={`${stars} out of 5 stars`}>
      {[1, 2, 3, 4, 5].map((i) => {
        const fill = Math.max(0, Math.min(1, stars - (i - 1)))
        return (
          <svg key={i} viewBox="0 0 20 20" className="size-3.5" aria-hidden>
            <defs>
              <linearGradient id={`star-${i}-${fill}`}>
                <stop offset={`${fill * 100}%`} stopColor="currentColor" />
                <stop offset={`${fill * 100}%`} stopColor="currentColor" stopOpacity={EMPTY_STAR} />
              </linearGradient>
            </defs>
            <path fill={`url(#star-${i}-${fill})`} d="M10 1.5l2.6 5.3 5.9.9-4.3 4.1 1 5.8L10 14.9l-5.2 2.7 1-5.8L1.5 7.7l5.9-.9z" />
          </svg>
        )
      })}
    </span>
  )
}

const PHASES: Record<string, string> = {
  artists: 'Reading artists',
  albums: 'Reading albums',
  tracks: 'Reading tracks',
  artist_details: 'Getting genres, moods, and similar artists',
  album_details: 'Getting album genres and moods',
  artist_activity: 'Checking recent scrobbles and ratings',
  album_activity: 'Checking recent scrobbles and ratings',
  track_activity: 'Checking recent scrobbles and ratings',
  // (Someone else's server: one step, their own.)
  own_state: 'Importing your ratings and scrobbles',
}

function SyncProgress({ run }: { run: Schemas['SyncRunOut'] }) {
  if (run.status === 'queued') {
    return <p className="text-sm text-muted">Waiting for the background worker…</p>
  }
  const { phase, done, total } = run.progress as { phase?: string; done?: number; total?: number }
  const pct = done && total ? Math.min(100, Math.round((done / total) * 100)) : null
  return (
    <div className="space-y-2">
      <div className="flex justify-between gap-3 text-sm">
        <span>{(phase && PHASES[phase]) ?? 'Starting'}</span>
        {done !== undefined && total ? (
          <span className="text-muted tabular-nums">
            {formatCount(done)} / {formatCount(total)}
          </span>
        ) : null}
      </div>
      <div className="h-1.5 overflow-hidden rounded-full bg-surface-2">
        <div
          className={`h-full rounded-full bg-accent transition-[width] ${pct === null ? 'w-1/3 animate-pulse' : ''}`}
          style={pct === null ? undefined : { width: `${pct}%` }}
        />
      </div>
    </div>
  )
}

/** How much a library holds: three numbers side by side. */
export function CountTiles({ counts }: { counts: [string, number][] }) {
  return (
    <dl className="grid grid-cols-3 gap-3 text-center">
      {counts.map(([label, value]) => (
        <div key={label} className={`${statTile} px-2 py-3`}>
          <dt className="text-xs text-muted">{label}</dt>
          <dd className="font-display text-lg font-bold tabular-nums">{formatCount(value)}</dd>
        </div>
      ))}
    </dl>
  )
}

/** Sync status for one server, with "sync now" controls. */
export function SyncPanel({ libraryId, compact = false }: { libraryId: number; compact?: boolean }) {
  const status = useSyncStatus(libraryId)
  const start = useStartSync(libraryId)

  if (status.isPending) return <Spinner small />
  if (status.isError) return <Notice tone="error">{errorMessage(status.error)}</Notice>
  const { active, last, last_sync_at, owner_full_sync_at, counts } = status.data
  // On someone else's server, a sync reads your own ratings and plays (the artists, albums and
  // tracks come with the owner's): said so, one button, and your own numbers.
  const own = !status.data.is_owner

  return (
    <div className="space-y-4">
      {active ? (
        <SyncProgress run={active} />
      ) : (
        <p className="text-sm text-muted">{last_sync_at ? `Synced ${formatRelative(last_sync_at)}.` : 'Not synced yet.'}</p>
      )}
      {!active && !compact && own && (
        <p className="text-xs text-muted">
          This server is someone else&rsquo;s: syncing imports your own ratings and scrobbles. The artists, albums, and tracks come with the
          owner&rsquo;s syncs{owner_full_sync_at ? ` (their last full one ${formatRelative(owner_full_sync_at)})` : ''}.
        </p>
      )}
      {!active && last?.status === 'failed' && <Notice tone="error">Last sync failed: {last.error ?? 'unknown error'}</Notice>}
      {counts.tracks > 0 && (
        <CountTiles
          counts={
            own
              ? [
                  ['Tracks', counts.tracks],
                  ['Rated by you', counts.rated_tracks],
                  ['Your scrobbles', counts.plays],
                ]
              : [
                  ['Artists', counts.artists],
                  ['Albums', counts.albums],
                  ['Tracks', counts.tracks],
                ]
          }
        />
      )}
      {!active && own && (
        <Tooltip content="Scan the library again">
          <Button busy={start.isPending} onClick={() => start.mutate('incremental')}>
            Sync your ratings and scrobbles
          </Button>
        </Tooltip>
      )}
      {!active && !own && (
        <div className="flex flex-wrap gap-2">
          <Button busy={start.isPending && start.variables === 'incremental'} onClick={() => start.mutate('incremental')}>
            Sync changes
          </Button>
          <Tooltip content="Re-scan the whole library, including removals">
            <Button variant="ghost" busy={start.isPending && start.variables === 'full'} onClick={() => start.mutate('full')}>
              Full resync
            </Button>
          </Tooltip>
        </div>
      )}
      {start.isError && <Notice tone="error">{errorMessage(start.error)}</Notice>}
    </div>
  )
}
