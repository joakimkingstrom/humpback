import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { errorMessage } from '../api/client'
import {
  useChangeCollection,
  useCollection,
  useCollections,
  useDeleteCollection,
  useNewCollection,
  type Collection,
  type CollectionItem,
  type CollectionKind,
} from '../api/collections'
import { imageUrl, useActiveLibrary } from '../api/library'
import { useConfirm } from '../components/Confirm'
import { MoreButton } from '../components/QuickMenu'
import { Segmented } from '../components/Segmented'
import { Tooltip } from '../components/Tooltip'
import { fieldClass, iconButton } from '../components/looks'
import { Button, Notice, Spinner } from '../components/ui'
import { formatCount } from '../format'
import { start } from '../player/engine'
import { usePlayMode } from '../player/mode'
import { menuProps, useMenuOpeners, type MenuTarget } from '../player/quickMenu'
import { AlbumTile, PlayRound } from './PlayPages'

/**
 * Collections: albums, artists or tracks of the library picked by hand, in an order. Everyone
 * using the library sees them and plays them; whoever made one, and the library's owner, can
 * change it (outside Play, which only plays). Things are added from their menu (… → Add to a
 * collection).
 */

const KIND_NAMES: Record<CollectionKind, [string, string]> = {
  album: ['album', 'albums'],
  artist: ['artist', 'artists'],
  track: ['track', 'tracks'],
}
const KINDS: [CollectionKind, string][] = [
  ['album', 'Albums'],
  ['artist', 'Artists'],
  ['track', 'Tracks'],
]
const counted = (c: Collection) => `${formatCount(c.count)} ${KIND_NAMES[c.kind][c.count === 1 ? 0 : 1]}`
const targetOf = (libraryId: number, c: Collection): MenuTarget => ({
  kind: 'collection',
  libraryId,
  key: c.id,
  title: c.title,
  thumb: c.thumb,
})

function Picture({ libraryId, c, className }: { libraryId: number; c: Collection; className: string }) {
  const src = imageUrl(libraryId, c.thumb, 400)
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

/** A small button with only an icon, its name in a tooltip. */
function IconButton({ label, path, onClick, disabled }: { label: string; path: string; onClick: () => void; disabled?: boolean }) {
  return (
    <Tooltip content={label}>
      <button type="button" aria-label={label} onClick={onClick} disabled={disabled} className={iconButton}>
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
          <path d={path} />
        </svg>
      </button>
    </Tooltip>
  )
}

const ICONS = {
  up: 'm18 15-6-6-6 6',
  down: 'm6 9 6 6 6-6',
  remove: 'M18 6 6 18M6 6l12 12',
  edit: 'M12 20h9M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z',
  delete: 'M3 6h18M8 6V4h8v2M19 6l-1 14H6L5 6',
}

function CollectionTile({ libraryId, c }: { libraryId: number; c: Collection }) {
  const target = targetOf(libraryId, c)
  const menu = useMenuOpeners(target)
  return (
    <li className="group relative min-w-0" {...menu.props}>
      <Link to={`/library/collections/${c.id}`} className="block" onClick={(e) => menu.tapped(e)}>
        <Picture libraryId={libraryId} c={c} className="aspect-square w-full rounded-lg shadow" />
        <span className="mt-2 block truncate text-sm font-medium">{c.title}</span>
        <span className="block truncate text-xs text-muted">{counted(c)}</span>
      </Link>
      {!menu.twoTap && c.count > 0 && (
        <div className="absolute inset-x-2 top-[calc(100%-4.75rem)] flex items-center justify-between opacity-0 transition-opacity group-hover:opacity-100 focus-within:opacity-100">
          <span className="rounded-full bg-black/55 text-white [&>button]:text-white">
            <MoreButton target={target} />
          </span>
          <PlayRound label={`Play ${c.title}`} onClick={() => void start(libraryId, { kind: 'collection', key: c.id }, c.title)} />
        </div>
      )}
    </li>
  )
}

/** A new collection: its name and what it's of. */
function NewCollection({ libraryId }: { libraryId: number }) {
  const navigate = useNavigate()
  const make = useNewCollection(libraryId)
  const [title, setTitle] = useState('')
  const [kind, setKind] = useState<CollectionKind>('album')
  return (
    <form
      className="flex flex-wrap items-center gap-2"
      onSubmit={(e) => {
        e.preventDefault()
        if (title.trim()) make.mutate({ title: title.trim(), kind }, { onSuccess: (c) => navigate(`/library/collections/${c.id}`) })
      }}
    >
      <input
        value={title}
        onChange={(e) => setTitle(e.target.value)}
        maxLength={200}
        placeholder="A new collection’s name"
        aria-label="A new collection’s name"
        className={`${fieldClass} w-64 max-w-full`}
      />
      <Segmented label="Of" value={kind} options={KINDS} onChange={setKind} />
      <Button type="submit" variant="primary" disabled={!title.trim()} busy={make.isPending}>
        Make it
      </Button>
      {make.isError && <Notice tone="error">{errorMessage(make.error)}</Notice>}
    </form>
  )
}

export function CollectionsPage() {
  const { active } = useActiveLibrary()
  const libraryId = active?.id ?? 0
  const play = usePlayMode()
  const found = useCollections(libraryId)
  return (
    <div className="space-y-6">
      {!play && <NewCollection libraryId={libraryId} />}
      {found.isPending ? (
        <Spinner />
      ) : found.isError ? (
        <Notice tone="error">{errorMessage(found.error)}</Notice>
      ) : found.data.length === 0 ? (
        <p className="max-w-xl text-sm text-muted">
          No collections in this library yet.{' '}
          {!play && 'Create one above, then add albums, artists or tracks from their menu (… → Add to a collection).'}
        </p>
      ) : (
        <ul className="grid grid-cols-[repeat(auto-fill,minmax(10rem,1fr))] gap-5" aria-label="Collections">
          {found.data.map((c) => (
            <CollectionTile key={c.id} libraryId={libraryId} c={c} />
          ))}
        </ul>
      )}
    </div>
  )
}

/** Its name and words, changed in place. */
function Rename({ libraryId, c, onDone }: { libraryId: number; c: Collection; onDone: () => void }) {
  const change = useChangeCollection(libraryId, c.id)
  const [title, setTitle] = useState(c.title)
  const [summary, setSummary] = useState(c.summary ?? '')
  return (
    <form
      className="w-full max-w-xl space-y-2"
      onSubmit={(e) => {
        e.preventDefault()
        if (title.trim()) change.mutate({ title: title.trim(), summary }, { onSuccess: onDone })
      }}
    >
      <input
        value={title}
        onChange={(e) => setTitle(e.target.value)}
        maxLength={200}
        aria-label="Its name"
        className={`${fieldClass} w-full`}
      />
      <textarea
        value={summary}
        onChange={(e) => setSummary(e.target.value)}
        maxLength={2000}
        rows={2}
        placeholder="A few words about it"
        aria-label="A few words about it"
        className={`${fieldClass} w-full`}
      />
      <div className="flex gap-2">
        <Button type="submit" variant="primary" size="sm" disabled={!title.trim()} busy={change.isPending}>
          Save
        </Button>
        <Button variant="ghost" size="sm" onClick={onDone}>
          Cancel
        </Button>
      </div>
      {change.isError && <Notice tone="error">{errorMessage(change.error)}</Notice>}
    </form>
  )
}

/** What's in it, as rows to put in order or take out. */
function Arrange({ libraryId, c, items }: { libraryId: number; c: Collection; items: CollectionItem[] }) {
  const change = useChangeCollection(libraryId, c.id)
  const keys = items.map((i) => i.item_key)
  const save = (next: number[]) => change.mutate({ item_keys: next })
  const move = (i: number, by: number) => {
    const next = [...keys]
    ;[next[i], next[i + by]] = [next[i + by], next[i]]
    save(next)
  }
  return (
    <>
      <ol className="divide-y divide-border" aria-label={`${c.title}, to put in order`}>
        {items.map((item, i) => (
          <li key={item.item_key} className="flex items-center gap-3 py-1.5 text-sm">
            <span className="w-6 shrink-0 text-right text-xs text-muted tabular-nums">{i + 1}</span>
            <img
              src={imageUrl(libraryId, item.thumb, 96) ?? undefined}
              alt=""
              className={`size-9 shrink-0 bg-surface-2 object-cover ${c.kind === 'artist' ? 'rounded-full' : 'rounded'}`}
              loading="lazy"
            />
            <span className="min-w-0 flex-1">
              <span className="block truncate font-medium">{item.title}</span>
              {item.subtitle && <span className="block truncate text-xs text-muted">{item.subtitle}</span>}
            </span>
            <span className="flex shrink-0 items-center">
              <IconButton
                label={`Move ${item.title} up`}
                path={ICONS.up}
                disabled={i === 0 || change.isPending}
                onClick={() => move(i, -1)}
              />
              <IconButton
                label={`Move ${item.title} down`}
                path={ICONS.down}
                disabled={i === items.length - 1 || change.isPending}
                onClick={() => move(i, 1)}
              />
              <IconButton
                label={`Take ${item.title} out`}
                path={ICONS.remove}
                disabled={change.isPending}
                onClick={() => save(keys.filter((k) => k !== item.item_key))}
              />
            </span>
          </li>
        ))}
      </ol>
      {change.isError && <Notice tone="error">{errorMessage(change.error)}</Notice>}
    </>
  )
}

function Items({ libraryId, c, items }: { libraryId: number; c: Collection; items: CollectionItem[] }) {
  if (c.kind === 'album')
    return (
      <ul className="grid grid-cols-[repeat(auto-fill,minmax(10rem,1fr))] gap-5" aria-label={c.title}>
        {items.map((a) => (
          <AlbumTile
            key={a.item_key}
            libraryId={libraryId}
            album={{
              item_key: a.item_key,
              title: a.title,
              thumb: a.thumb,
              artist_title: a.subtitle ?? null,
              artist_item_key: a.artist_item_key ?? null,
            }}
          />
        ))}
      </ul>
    )
  if (c.kind === 'artist')
    return (
      <ul className="grid grid-cols-[repeat(auto-fill,minmax(9rem,1fr))] gap-5" aria-label={c.title}>
        {items.map((a) => (
          <li
            key={a.item_key}
            className="min-w-0 text-center"
            {...menuProps({ kind: 'artist', libraryId, key: a.item_key, title: a.title, thumb: a.thumb })}
          >
            <Link to={`/library/artists/${a.item_key}`} className="block">
              <img
                src={imageUrl(libraryId, a.thumb, 300) ?? undefined}
                alt=""
                className="aspect-square w-full rounded-full bg-surface-2 object-cover shadow"
                loading="lazy"
              />
              <span className="mt-2 block truncate text-sm font-medium">{a.title}</span>
            </Link>
          </li>
        ))}
      </ul>
    )
  const keys = items.map((x) => x.item_key)
  return (
    <ol className="divide-y divide-border" aria-label={c.title}>
      {items.map((t, i) => (
        <li
          key={t.item_key}
          {...menuProps({
            kind: 'song',
            libraryId,
            key: t.item_key,
            title: t.title,
            artist: t.subtitle,
            artistKey: t.artist_item_key,
            albumKey: t.album_item_key,
            thumb: t.thumb,
            songs: keys,
          })}
        >
          <button
            type="button"
            data-click="play"
            onClick={() => void start(libraryId, { kind: 'songs', item_keys: keys, start_item_key: t.item_key }, c.title)}
            className="flex w-full items-center gap-3 py-2 text-left text-sm"
          >
            <span className="w-6 shrink-0 text-right text-xs text-muted tabular-nums">{i + 1}</span>
            <img
              src={imageUrl(libraryId, t.thumb, 96) ?? undefined}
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
  )
}

export function CollectionPage() {
  const { active } = useActiveLibrary()
  const libraryId = active?.id ?? 0
  const id = Number(useParams().id)
  const play = usePlayMode()
  const navigate = useNavigate()
  const found = useCollection(libraryId, id)
  const remove = useDeleteCollection(libraryId)
  const [ask, asking] = useConfirm()
  const [renaming, setRenaming] = useState(false)
  const [arranging, setArranging] = useState(false)
  if (found.isPending) return <Spinner />
  if (found.isError) return <Notice tone="error">{errorMessage(found.error)}</Notice>
  const { collection: c, items } = found.data
  const changeable = c.mine && !play
  const shuffle = () => void start(libraryId, { kind: 'collection', key: c.id, shuffle: true }, c.title)
  return (
    <div className="space-y-6">
      <Link to="/library/collections" className="text-sm text-muted hover:text-text">
        ← Collections
      </Link>
      <div className="flex flex-wrap items-end gap-5" {...menuProps(targetOf(libraryId, c))}>
        <Picture libraryId={libraryId} c={c} className="size-40 shrink-0 rounded-xl shadow-lg" />
        <div className="min-w-0 flex-1 space-y-2">
          <p className="text-xs font-semibold uppercase tracking-wider text-muted">Collection · {counted(c)}</p>
          {renaming ? (
            <Rename libraryId={libraryId} c={c} onDone={() => setRenaming(false)} />
          ) : (
            <>
              <h1 className="font-display text-3xl font-bold tracking-tight">{c.title}</h1>
              {c.summary && <p className="max-w-2xl text-sm text-muted">{c.summary}</p>}
            </>
          )}
        </div>
        <div className="flex items-center gap-2">
          {changeable && !renaming && (
            <>
              <IconButton label="Rename it" path={ICONS.edit} onClick={() => setRenaming(true)} />
              <IconButton
                label="Remove the collection"
                path={ICONS.delete}
                disabled={remove.isPending}
                onClick={() =>
                  ask({
                    title: `Remove ${c.title}?`,
                    body: `What’s in it stays in the library.`,
                    yes: 'Remove it',
                    danger: true,
                    then: () => remove.mutate(c.id, { onSuccess: () => navigate('/library/collections') }),
                  })
                }
              />
            </>
          )}
          {items.length > 0 && (
            <>
              <Tooltip content="Shuffle">
                <button
                  type="button"
                  aria-label={`Shuffle ${c.title}`}
                  onClick={shuffle}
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
              <PlayRound big label={`Play ${c.title}`} onClick={() => void start(libraryId, { kind: 'collection', key: c.id }, c.title)} />
            </>
          )}
        </div>
      </div>
      {asking}
      {remove.isError && <Notice tone="error">{errorMessage(remove.error)}</Notice>}
      {changeable && items.length > 0 && (
        <Segmented
          label="Show"
          size="sm"
          value={arranging ? 'arrange' : 'look'}
          options={[
            ['look', 'As it looks'],
            ['arrange', 'Put in order'],
          ]}
          onChange={(v) => setArranging(v === 'arrange')}
        />
      )}
      {items.length === 0 ? (
        <p className="text-sm text-muted">
          Nothing in it{' '}
          {c.count === 0 && changeable
            ? 'yet: add ' + KIND_NAMES[c.kind][1] + ' from their menu (… → Add to a collection).'
            : 'that you can see.'}
        </p>
      ) : changeable && arranging ? (
        <Arrange libraryId={libraryId} c={c} items={items} />
      ) : (
        <Items libraryId={libraryId} c={c} items={items} />
      )}
    </div>
  )
}
