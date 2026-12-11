import { useState } from 'react'
import { useHeaderChoices, useSetHeaderPicture, type HeaderPicture } from '../api/artistLogos'
import { errorMessage } from '../api/client'
import { usePlayerSettings } from '../api/hooks'
import { useActiveServer, useArtists } from '../api/library'
import { heroBase, heroStart, heroSteps, type HeroSize } from '../components/heroSize'
import { FilePicker } from '../components/controls'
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
    hint: 'A wide picture, or drop one here',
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
  const fit = kind === 'logo' ? 'max-h-full max-w-full object-contain p-3' : 'size-full object-cover'
  if (found.isPending) return <Spinner />
  if (found.isError) return <Notice tone="error">{errorMessage(found.error)}</Notice>
  const now = found.data
  return (
    <div className="space-y-4 text-sm">
      <p className="text-muted">{now.chosen === 'upload' ? 'One you uploaded.' : now.chosen ? 'One you chose.' : words.own}</p>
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

/** In the real header (px): the logo's greatest height, and the room around what's in it. */
const LOGO_HEIGHT = 96
const INSET = 20

/**
 * The header as it will look, in small: the picture at the header's shape (as wide as the
 * page is now, as tall as the size chosen makes it), the logo over it where it will sit
 * (else the name). The size starts at the one the person has set; changing it here is
 * only for looking.
 */
function HeaderPreview({ serverId, artist, title }: { serverId: number; artist: number; title: string }) {
  const background = useHeaderChoices(serverId, artist, 'background')
  const logo = useHeaderChoices(serverId, artist, 'logo')
  const [size, setSize] = useState<HeroSize>(usePlayerSettings().artist_hero)
  const [natural, setNatural] = useState<{ w: number; h: number } | null>(null)
  // (A picture that didn't load, by when it was asked for: asked again after a change.)
  const [gone, setGone] = useState<Partial<Record<HeaderPicture, number>>>({})
  const fanart = `/api/servers/${serverId}/library/artists/${artist}/fanart`
  const page = document.querySelector('main')?.clientWidth || window.innerWidth
  const steps =
    natural && gone.background !== background.dataUpdatedAt
      ? heroSteps(page, heroBase(window.innerWidth), natural)
      : [heroBase(window.innerWidth)]
  const height = steps[heroStart(steps, size)]
  // (Of the preview's own width: everything in it is as much smaller as the preview is.)
  const scaled = (px: number) => `${((px / page) * 100).toFixed(3)}cqw`
  return (
    <div className="space-y-3">
      <div
        data-testid="header-preview"
        className="relative w-full overflow-hidden rounded-xl bg-neutral-800 transition-[aspect-ratio] duration-300 motion-reduce:transition-none"
        style={{ containerType: 'inline-size', aspectRatio: `${page} / ${height}` }}
      >
        {background.dataUpdatedAt > 0 && gone.background !== background.dataUpdatedAt && (
          <img
            key={background.dataUpdatedAt}
            src={`${fanart}/background?v=${background.dataUpdatedAt}`}
            alt={`${title}’s header picture`}
            onLoad={(e) => {
              const { naturalWidth: w, naturalHeight: h } = e.currentTarget
              if (w && h) setNatural({ w, h })
            }}
            onError={() => setGone((g) => ({ ...g, background: background.dataUpdatedAt }))}
            className="absolute inset-0 size-full object-cover object-[50%_30%]"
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
              style={{ maxHeight: scaled(LOGO_HEIGHT) }}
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
    </div>
  )
}

/** An artist's header: how it will look, then its logo and its picture, one at a time. */
export function ArtistHeaderChooser({ serverId, artist, title }: { serverId: number; artist: number; title: string }) {
  const [kind, setKind] = useState<HeaderPicture>('logo')
  return (
    <div className="space-y-4">
      <HeaderPreview serverId={serverId} artist={artist} title={title} />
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
}: {
  serverId: number
  artist: number
  title: string
  className: string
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
          <ArtistHeaderChooser serverId={serverId} artist={artist} title={title} />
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
