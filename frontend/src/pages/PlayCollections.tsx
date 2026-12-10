import { Link, useParams } from 'react-router'
import { errorMessage } from '../api/client'
import { usePlexCollection, usePlexCollections, type PlexCollection } from '../api/collections'
import { imageUrl } from '../api/library'
import { MoreButton } from '../components/QuickMenu'
import { Tooltip } from '../components/Tooltip'
import { Notice, Spinner } from '../components/ui'
import { useLibraryServer } from '../components/useLibraryServer'
import { formatCount } from '../format'
import { start } from '../player/engine'
import { menuProps, useMenuOpeners, type MenuTarget } from '../player/quickMenu'
import { AlbumTile } from './PlayPages'

/**
 * Play → Mixes → Collections: Plex's own collections in the library (made and changed in
 * Plex), each opening as a playlist does: what's in it, with play and shuffle.
 */

const KIND_NAMES: Record<PlexCollection['kind'], [string, string]> = {
  album: ['album', 'albums'],
  artist: ['artist', 'artists'],
  track: ['track', 'tracks'],
}
const counted = (c: PlexCollection) => `${formatCount(c.count)} ${KIND_NAMES[c.kind][c.count === 1 ? 0 : 1]}`
const targetOf = (serverId: number, c: PlexCollection): MenuTarget => ({
  kind: 'collection',
  serverId,
  key: c.rating_key,
  title: c.title,
  thumb: c.thumb,
})

function Picture({ serverId, c, className }: { serverId: number; c: PlexCollection; className: string }) {
  const src = imageUrl(serverId, c.thumb, 400)
  return src ? (
    <img src={src} alt="" className={`${className} bg-surface-2 object-cover`} loading="lazy" draggable={false} />
  ) : (
    <span className={`${className} flex items-center justify-center bg-surface-2 text-muted`} aria-hidden>
      <svg
        viewBox="0 0 24 24"
        className="size-1/3"
        fill="none"
        stroke="currentColor"
        strokeWidth={1.6}
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        <path d="M4 7h16M6 4h12M3 10h18v10H3z" />
      </svg>
    </span>
  )
}

export function PlayRound({ onClick, label, big = false }: { onClick: () => void; label: string; big?: boolean }) {
  return (
    <Tooltip content={label}>
      <button
        type="button"
        aria-label={label}
        onClick={onClick}
        className={`flex items-center justify-center rounded-full bg-accent text-on-accent shadow-lg transition-transform hover:scale-105 ${big ? 'size-12' : 'size-10'}`}
      >
        <svg viewBox="0 0 12 12" className="ml-0.5 size-4" aria-hidden>
          <path d="M3 1.5v9l7.5-4.5z" fill="currentColor" />
        </svg>
      </button>
    </Tooltip>
  )
}

function CollectionTile({ serverId, c }: { serverId: number; c: PlexCollection }) {
  const target = targetOf(serverId, c)
  const menu = useMenuOpeners(target)
  return (
    <li className="group relative min-w-0" {...menu.props}>
      <Link to={`/play/collections/${c.rating_key}`} className="block" onClick={(e) => menu.tapped(e)}>
        <Picture serverId={serverId} c={c} className="aspect-square w-full rounded-lg shadow" />
        <span className="mt-2 block truncate text-sm font-medium">{c.title}</span>
        <span className="block truncate text-xs text-muted">{counted(c)}</span>
      </Link>
      {!menu.twoTap && (
        <div className="absolute inset-x-2 top-[calc(100%-4.75rem)] flex items-center justify-between opacity-0 transition-opacity group-hover:opacity-100 focus-within:opacity-100">
          <span className="rounded-full bg-black/55 text-white [&>button]:text-white">
            <MoreButton target={target} />
          </span>
          <PlayRound label={`Play ${c.title}`} onClick={() => void start(serverId, { kind: 'collection', key: c.rating_key }, c.title)} />
        </div>
      )}
    </li>
  )
}

export function PlayCollectionsPage() {
  const { active, blocker } = useLibraryServer()
  const serverId = active?.id ?? 0
  const found = usePlexCollections(serverId)
  if (blocker) return blocker
  return (
    <div className="space-y-6">
      <h1 className="font-display text-3xl font-bold tracking-tight">Collections</h1>
      {found.isPending ? (
        <Spinner />
      ) : found.isError ? (
        <Notice tone="error">{errorMessage(found.error)}</Notice>
      ) : found.data.length === 0 ? (
        <p className="max-w-xl text-sm text-muted">
          No collections in this library yet. They&rsquo;re made in Plex (select albums or artists, then Add to collection), for a Plex
          library, and show up here.
        </p>
      ) : (
        <ul className="grid grid-cols-[repeat(auto-fill,minmax(10rem,1fr))] gap-5" aria-label="Collections">
          {found.data.map((c) => (
            <CollectionTile key={c.rating_key} serverId={serverId} c={c} />
          ))}
        </ul>
      )}
    </div>
  )
}

export function PlayCollectionPage() {
  const { active, blocker } = useLibraryServer()
  const serverId = active?.id ?? 0
  const key = Number(useParams().key)
  const found = usePlexCollection(serverId, key)
  if (blocker) return blocker
  if (found.isPending) return <Spinner />
  if (found.isError) return <Notice tone="error">{errorMessage(found.error)}</Notice>
  const { collection: c, items } = found.data
  const play = (shuffle: boolean) => void start(serverId, { kind: 'collection', key: c.rating_key, shuffle }, c.title)
  return (
    <div className="space-y-6">
      <Link to="/play/collections" className="text-sm text-muted hover:text-text">
        ← Collections
      </Link>
      <div className="flex flex-wrap items-end gap-5" {...menuProps(targetOf(serverId, c))}>
        <Picture serverId={serverId} c={c} className="size-40 shrink-0 rounded-xl shadow-lg" />
        <div className="min-w-0 flex-1 space-y-2">
          <p className="text-xs font-semibold uppercase tracking-wider text-muted">Collection · {counted(c)}</p>
          <h1 className="font-display text-3xl font-bold tracking-tight">{c.title}</h1>
          {c.summary && <p className="max-w-2xl text-sm text-muted">{c.summary}</p>}
        </div>
        <div className="flex items-center gap-2">
          <Tooltip content="Shuffle">
            <button
              type="button"
              aria-label={`Shuffle ${c.title}`}
              onClick={() => play(true)}
              className="flex size-11 items-center justify-center rounded-full bg-surface-2 text-text transition-transform hover:scale-105"
            >
              <svg
                viewBox="0 0 24 24"
                className="size-5"
                fill="none"
                stroke="currentColor"
                strokeWidth={2}
                strokeLinecap="round"
                strokeLinejoin="round"
                aria-hidden
              >
                <path d="M16 3h5v5M4 20 21 3M21 16v5h-5M15 15l6 6M4 4l5 5" />
              </svg>
            </button>
          </Tooltip>
          <PlayRound big label={`Play ${c.title}`} onClick={() => play(false)} />
        </div>
      </div>
      {items.length === 0 ? (
        <p className="text-sm text-muted">Nothing in it that you can see.</p>
      ) : c.kind === 'album' ? (
        <ul className="grid grid-cols-[repeat(auto-fill,minmax(10rem,1fr))] gap-5" aria-label={c.title}>
          {items.map((a) => (
            <AlbumTile
              key={a.rating_key}
              serverId={serverId}
              album={{
                rating_key: a.rating_key,
                title: a.title,
                thumb: a.thumb,
                artist_title: a.subtitle ?? null,
                artist_rating_key: a.artist_rating_key ?? null,
              }}
            />
          ))}
        </ul>
      ) : c.kind === 'artist' ? (
        <ul className="grid grid-cols-[repeat(auto-fill,minmax(9rem,1fr))] gap-5" aria-label={c.title}>
          {items.map((a) => (
            <li
              key={a.rating_key}
              className="min-w-0 text-center"
              {...menuProps({ kind: 'artist', serverId, key: a.rating_key, title: a.title, thumb: a.thumb })}
            >
              <Link to={`/library/artists/${a.rating_key}`} className="block">
                <img
                  src={imageUrl(serverId, a.thumb, 300) ?? undefined}
                  alt=""
                  className="aspect-square w-full rounded-full bg-surface-2 object-cover shadow"
                  loading="lazy"
                />
                <span className="mt-2 block truncate text-sm font-medium">{a.title}</span>
              </Link>
            </li>
          ))}
        </ul>
      ) : (
        <ol className="divide-y divide-border" aria-label={c.title}>
          {items.map((t, i) => (
            <li
              key={t.rating_key}
              {...menuProps({
                kind: 'song',
                serverId,
                key: t.rating_key,
                title: t.title,
                artist: t.subtitle,
                artistKey: t.artist_rating_key,
                thumb: t.thumb,
                songs: items.map((x) => x.rating_key),
              })}
            >
              <button
                type="button"
                data-click="play"
                onClick={() =>
                  void start(
                    serverId,
                    { kind: 'songs', rating_keys: items.map((x) => x.rating_key), start_rating_key: t.rating_key },
                    c.title,
                  )
                }
                className="flex w-full items-center gap-3 py-2 text-left text-sm"
              >
                <span className="w-6 shrink-0 text-right text-xs text-muted tabular-nums">{i + 1}</span>
                <img
                  src={imageUrl(serverId, t.thumb, 96) ?? undefined}
                  alt=""
                  className="size-10 shrink-0 rounded bg-surface-2 object-cover"
                  loading="lazy"
                />
                <span className="min-w-0">
                  <span className="block truncate font-medium">{t.title}</span>
                  {t.subtitle && <span className="block truncate text-xs text-muted">{t.subtitle}</span>}
                </span>
              </button>
            </li>
          ))}
        </ol>
      )}
    </div>
  )
}
