import { useEffect, useState } from 'react'
import { useHeaderChoices, useHeaderSearch, useSetHeaderPicture, useSetHeaderSpot, type HeaderPicture } from '../api/artistLogos'
import { errorMessage } from '../api/client'
import { usePlayerSettings } from '../api/hooks'
import { useActiveServer, useArtists } from '../api/library'
import { HERO_LOGO, HERO_WIDE, heroBase, heroPosition, heroStart, heroSteps, type HeroSize } from '../components/heroSize'
import { FilePicker, Slider } from '../components/controls'
import { Dialog } from '../components/Dialog'
import { Segmented } from '../components/Segmented'
import { Tooltip } from '../components/Tooltip'
import { fieldClass } from '../components/looks'
import { Button, Card, Notice, Spinner } from '../components/ui'
import { formatCount } from '../format'

/** A picture on the dark tile it's seen against in an artist's header. */
const tile = 'flex h-24 items-center justify-center overflow-hidden rounded-lg bg-neutral-800'

const WORDS: Record<HeaderPicture, { own: string; none: string; upload: string; hint: string; accept: string }> = {
  background: {
    own: 'The library’s own picture of the artist, else the most liked one on fanart.tv, chosen by itself.',
    none: 'fanart.tv has no header picture for this artist. You can upload one.',
    upload: 'Upload a picture',
    hint: 'A wide picture, or drop one here. One taller than a header’s is cut to its shape, round the part you choose.',
    accept: 'image/jpeg,image/png,image/webp',
  },
  logo: {
    own: 'The most liked one on fanart.tv, chosen by itself. Without one, the header shows the name.',
    none: 'fanart.tv has no logo with a see-through background for this artist. You can upload one.',
    upload: 'Upload a logo',
    hint: 'A picture with a see-through background, or drop one here',
    accept: 'image/png,image/webp,image/gif',
  },
}

/** One of the header's two pictures for an artist: what's shown now, the ones to choose
 * from, an upload, and back to the most liked. */
function Choices({ serverId, artist, kind }: { serverId: number; artist: number; kind: HeaderPicture }) {
  const found = useHeaderChoices(serverId, artist, kind)
  const set = useSetHeaderPicture(serverId, artist, kind)
  const base = `/api/servers/${serverId}/library/artists/${artist}/fanart/${kind}`
  const words = WORDS[kind]
  const [searching, setSearching] = useState(false)
  const fit = kind === 'logo' ? 'max-h-full max-w-full object-contain p-3' : 'size-full object-cover'
  if (found.isPending) return <Spinner />
  if (found.isError) return <Notice tone="error">{errorMessage(found.error)}</Notice>
  const now = found.data
  return (
    <div className="space-y-4 text-sm">
      <p className="text-muted">
        {now.chosen === 'upload'
          ? 'One you uploaded.'
          : now.chosen === 'search'
            ? 'One you found.'
            : now.chosen
              ? 'One you chose.'
              : words.own}
      </p>
      {now.note && <Notice>{now.note}</Notice>}
      {now.choices.length > 0 && (
        <div>
          <p className="mb-2 font-medium">From fanart.tv</p>
          <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3">
            {now.choices.map((one) => (
              <li key={one.id}>
                <button
                  type="button"
                  aria-pressed={now.chosen === one.id}
                  aria-label={`${kind === 'logo' ? 'Logo' : 'Picture'} ${one.id}, ${formatCount(one.likes)} ${one.likes === 1 ? 'like' : 'likes'}`}
                  disabled={set.isPending}
                  onClick={() => set.mutate(one.id)}
                  className={`${tile} w-full border-2 transition-colors ${now.chosen === one.id ? 'border-accent' : 'border-transparent hover:border-border'}`}
                >
                  <img src={`${base}/choices/${one.id}`} alt="" className={fit} />
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
      {!now.note && now.choices.length === 0 && <p className="text-muted">{words.none}</p>}
      {now.search && (
        <div className="space-y-2">
          <p className="font-medium">From the web</p>
          {searching ? (
            <Found serverId={serverId} artist={artist} busy={set.isPending} onChoose={(token) => set.mutate({ token })} />
          ) : (
            <Button onClick={() => setSearching(true)}>Search for pictures</Button>
          )}
        </div>
      )}
      <FilePicker accept={words.accept} label={words.upload} hint={words.hint} onFile={(file) => set.mutate(file)} />
      {set.isError && <Notice tone="error">{errorMessage(set.error)}</Notice>}
      {now.chosen && (
        <Button onClick={() => set.mutate(null)} disabled={set.isPending}>
          Back to the most liked
        </Button>
      )}
    </div>
  )
}

/** In the real header (px): the room around what's in it. */
const INSET = 20

/**
 * The header as it will look, in small: the picture at the header's shape (as wide as the
 * page is now, as tall as the size chosen makes it), the logo over it where it will sit
 * (else the name). The size starts at the one the person has set; changing it here is
 * only for looking. Under it, which part of the picture shows: chosen for the usual size,
 * and the taller sizes grow from there.
 */
function HeaderPreview({
  serverId,
  artist,
  title,
  libraryPicture,
}: {
  serverId: number
  artist: number
  title: string
  libraryPicture?: string | null
}) {
  const background = useHeaderChoices(serverId, artist, 'background')
  const logo = useHeaderChoices(serverId, artist, 'logo')
  const setSpot = useSetHeaderSpot(serverId, artist)
  const player = usePlayerSettings()
  const [size, setSize] = useState<HeroSize>(player.artist_hero)
  const [natural, setNatural] = useState<{ w: number; h: number } | null>(null)
  // (A picture that didn't load, by when it was asked for: asked again after a change.)
  const [gone, setGone] = useState<Partial<Record<HeaderPicture, number>>>({})
  // The part being chosen, until the server has it (undefined: as the server says).
  const [moved, setMoved] = useState<number | null | undefined>(undefined)
  const fanart = `/api/servers/${serverId}/library/artists/${artist}/fanart`
  // The picture the header has: one chosen for it, else the library's own, else fanart.tv's.
  // (Whole: one too tall for a header is cut round the part chosen, so that's chosen on all of it.)
  const own = libraryPicture && !background.data?.chosen ? libraryPicture : null
  const src = own ?? `${fanart}/background/whole?v=${background.dataUpdatedAt}`
  const there = (own !== null || background.dataUpdatedAt > 0) && gone.background !== background.dataUpdatedAt
  const page = document.querySelector('main')?.clientWidth || window.innerWidth
  const base = heroBase(window.innerWidth)
  // (As the header gets it: no taller for its width than 16:9.)
  const steps = natural && there ? heroSteps(page, base, { w: natural.w, h: Math.min(natural.h, natural.w / HERO_WIDE) }) : [base]
  const height = steps[heroStart(steps, size)]
  const whole = natural ? (page * natural.h) / natural.w : height
  const spot = moved !== undefined ? moved : (background.data?.spot ?? null)
  const position = heroPosition(whole, height, spot)
  // Where the slider stands with nothing chosen: the middle of what the usual size shows.
  const usual = whole > base ? ((heroPosition(whole, base, null) / 100) * (whole - base) + base / 2) / whole : 0.5
  // (Of the preview's own width: everything in it is as much smaller as the preview is.)
  const scaled = (px: number) => `${((px / page) * 100).toFixed(3)}cqw`
  // Kept once the slider has been still a moment, not at every step of a drag.
  const saveSpot = setSpot.mutate
  useEffect(() => {
    if (moved === undefined) return
    const timer = window.setTimeout(() => saveSpot(moved, { onSuccess: () => setMoved(undefined) }), 500)
    return () => window.clearTimeout(timer)
  }, [moved, saveSpot])
  return (
    <div className="space-y-3">
      <div
        data-testid="header-preview"
        className="relative w-full overflow-hidden rounded-xl bg-neutral-800 transition-[aspect-ratio] duration-300 motion-reduce:transition-none"
        style={{ containerType: 'inline-size', aspectRatio: `${page} / ${height}` }}
      >
        {there && (
          <img
            key={src}
            src={src}
            alt={`${title}’s header picture`}
            onLoad={(e) => {
              const { naturalWidth: w, naturalHeight: h } = e.currentTarget
              if (w && h) setNatural({ w, h })
            }}
            onError={() => setGone((g) => ({ ...g, background: background.dataUpdatedAt }))}
            className="absolute inset-0 size-full object-cover"
            style={{ objectPosition: `50% ${position}%` }}
          />
        )}
        <div aria-hidden className="absolute inset-0 bg-gradient-to-t from-black/75 via-black/15 to-transparent" />
        <div className="absolute flex items-end" style={{ left: scaled(INSET), right: scaled(INSET), bottom: scaled(INSET) }}>
          {logo.dataUpdatedAt > 0 && gone.logo !== logo.dataUpdatedAt ? (
            <img
              key={logo.dataUpdatedAt}
              src={`${fanart}/logo?v=${logo.dataUpdatedAt}`}
              alt={`${title}’s logo`}
              onError={() => setGone((g) => ({ ...g, logo: logo.dataUpdatedAt }))}
              className="min-w-0 max-w-[60%] object-contain object-left drop-shadow-[0_2px_8px_rgba(0,0,0,.5)]"
              style={{ maxHeight: scaled(HERO_LOGO[player.artist_logo ?? 'standard']) }}
            />
          ) : (
            <span className="min-w-0 truncate font-display font-bold text-white" style={{ fontSize: scaled(36) }}>
              {title}
            </span>
          )}
        </div>
      </div>
      <Segmented
        label="Header size"
        value={size}
        options={[
          ['standard', 'Standard'],
          ['large', '1½ times'],
          ['whole', 'Whole'],
        ]}
        onChange={setSize}
      />
      {there && natural && whole > base + 8 && (
        <div className="space-y-1 text-sm">
          <Slider
            label="Which part of the picture shows"
            value={Math.round((spot ?? usual) * 100)}
            min={0}
            max={100}
            step={1}
            format={(v) => (spot === null ? 'As it is by itself' : v <= 0 ? 'The top' : v >= 100 ? 'The bottom' : `${v}% down`)}
            onChange={(v) => setMoved(v / 100)}
          />
          <p className="text-xs text-muted">
            Chosen for the standard size. The taller sizes grow from there, equally up and down, and past an edge of the picture only the
            other way.
          </p>
          {spot !== null && (
            <Button size="sm" onClick={() => setMoved(null)} disabled={setSpot.isPending}>
              As it is by itself
            </Button>
          )}
          {setSpot.isError && <Notice tone="error">{errorMessage(setSpot.error)}</Notice>}
        </div>
      )}
    </div>
  )
}

/** Pictures of the artist the image search found, wide and big ones first: one click makes
 * one the header picture. */
function Found({
  serverId,
  artist,
  onChoose,
  busy,
}: {
  serverId: number
  artist: number
  onChoose: (token: string) => void
  busy: boolean
}) {
  const found = useHeaderSearch(serverId, artist, true)
  if (found.isPending) return <Spinner />
  if (found.isError) return <Notice tone="error">{errorMessage(found.error)}</Notice>
  if (found.data.candidates.length === 0) return <p className="text-muted">{found.data.note ?? 'The search found nothing.'}</p>
  return (
    <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3">
      {found.data.candidates.map((one, at) => {
        const size = one.width && one.height ? `${formatCount(one.width)} × ${formatCount(one.height)}` : null
        return (
          <li key={one.token}>
            <button
              type="button"
              aria-label={`Found picture ${at + 1}${one.label ? `, from ${one.label}` : ''}${size ? `, ${size}` : ''}`}
              disabled={busy}
              onClick={() => onChoose(one.token)}
              className={`${tile} w-full border-2 border-transparent transition-colors hover:border-border`}
            >
              <img src={one.thumb} alt="" loading="lazy" className="size-full object-cover" />
            </button>
            <span className="mt-1 block truncate text-xs text-muted">{[one.label, size].filter(Boolean).join(' · ')}</span>
          </li>
        )
      })}
    </ul>
  )
}

/** An artist's header: how it will look, then its logo and its picture, one at a time.
 * `libraryPicture`: the library's own picture of the artist, which the header has until
 * another is chosen. */
export function ArtistHeaderChooser({
  serverId,
  artist,
  title,
  libraryPicture,
}: {
  serverId: number
  artist: number
  title: string
  libraryPicture?: string | null
}) {
  const [kind, setKind] = useState<HeaderPicture>('logo')
  return (
    <div className="space-y-4">
      <HeaderPreview serverId={serverId} artist={artist} title={title} libraryPicture={libraryPicture} />
      <Segmented
        label="Which picture"
        value={kind}
        options={[
          ['logo', 'Logo'],
          ['background', 'Header picture'],
        ]}
        onChange={setKind}
      />
      <Choices key={kind} serverId={serverId} artist={artist} kind={kind} />
    </div>
  )
}

/** On an artist's page, for the server's owner (Play: in the header, beside its size button,
 * or by the name when the artist has no header picture; Explore: by the name): opens the chooser of the header's picture and logo for that artist. */
export function ArtistHeaderButton({
  serverId,
  artist,
  title,
  className,
  libraryPicture,
}: {
  serverId: number
  artist: number
  title: string
  className: string
  libraryPicture?: string | null
}) {
  const [open, setOpen] = useState(false)
  return (
    <>
      <Tooltip content="Choose the header’s picture and logo">
        <button type="button" aria-label={`Choose ${title}’s header`} onClick={() => setOpen(true)} className={className}>
          <svg
            viewBox="0 0 24 24"
            className="size-4.5"
            fill="none"
            stroke="currentColor"
            strokeWidth={2}
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden
          >
            <path d="M12 20h9M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z" />
          </svg>
        </button>
      </Tooltip>
      {open && (
        <Dialog
          title={`${title}’s header`}
          subtitle="The picture and the logo at the top of their page in Play, for everyone on this server."
          onClose={() => setOpen(false)}
        >
          <ArtistHeaderChooser serverId={serverId} artist={artist} title={title} libraryPicture={libraryPicture} />
        </Dialog>
      )}
    </>
  )
}

/**
 * Settings → Play → Artists' headers (the server's owner): the picture and the logo in an
 * artist's header. Each is fanart.tv's most liked unless another is chosen: any of
 * fanart.tv's, or an upload (a logo: with a see-through background).
 */
export function ArtistLogosPage() {
  const { active } = useActiveServer()
  const [q, setQ] = useState('')
  const [artist, setArtist] = useState<{ key: number; title: string } | null>(null)
  const serverId = active?.id ?? 0
  const artists = useArtists(serverId, q.trim(), 'title', null)
  if (!active) return <Spinner />
  if (!active.is_owner) return <Notice>Only the server’s owner chooses the artists’ headers.</Notice>
  const matches = q.trim().length >= 2 ? (artists.data?.pages[0]?.items ?? []).slice(0, 8) : []
  return (
    <Card title="Artists’ headers">
      <div className="space-y-4 text-sm">
        <p className="text-muted">
          The picture and the logo at the top of an artist’s page in Play. Each is the most liked one on fanart.tv (the picture: after the
          library’s own) unless you choose another, here or with the pencil on the artist’s page: any of fanart.tv’s, or an upload. A logo
          needs a see-through background. The choice is for everyone on this server.
        </p>
        <label className="block">
          <span className="mb-1 block font-medium">Artist</span>
          <input
            type="search"
            value={q}
            onChange={(e) => {
              setQ(e.target.value)
              setArtist(null)
            }}
            placeholder="Search your artists"
            className={`${fieldClass} w-full max-w-sm`}
          />
        </label>
        {!artist && matches.length > 0 && (
          <ul className="max-w-sm divide-y divide-border rounded-lg border border-border">
            {matches.map((a) => (
              <li key={a.rating_key}>
                <button
                  type="button"
                  onClick={() => setArtist({ key: a.rating_key, title: a.title })}
                  className="block w-full truncate px-3 py-2 text-left hover:bg-surface-2"
                >
                  {a.title}
                </button>
              </li>
            ))}
          </ul>
        )}
        {!artist && q.trim().length >= 2 && !artists.isPending && matches.length === 0 && (
          <p className="text-muted">No artist by that name.</p>
        )}
        {artist && <ArtistHeaderChooser key={artist.key} serverId={serverId} artist={artist.key} title={artist.title} />}
      </div>
    </Card>
  )
}
