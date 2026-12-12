import { useEffect, useMemo, useState } from 'react'
import {
  useHeaderChoices,
  useHeaderSearch,
  useSaveHeader,
  type HeaderChoice,
  type HeaderPicture,
  type HeaderView,
} from '../api/artistLogos'
import { errorMessage } from '../api/client'
import { usePlayerSettings } from '../api/hooks'
import { useActiveServer, useArtists } from '../api/library'
import { HERO_LOGO, heroBase, heroMostZoom, heroPosition, heroStart, heroSteps, heroWindow, type HeroSize } from '../components/heroSize'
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

/** One of the header's two pictures for an artist: the ones to choose from, a search of the
 * web (a header picture), an upload, and back to the most liked. Nothing is kept here:
 * `picked` is what's been chosen in the editor and not saved yet (undefined: nothing). */
function Choices({
  serverId,
  artist,
  kind,
  title,
  picked,
  onPick,
}: {
  serverId: number
  artist: number
  kind: HeaderPicture
  title: string
  picked: HeaderChoice | undefined
  onPick: (choice: HeaderChoice) => void
}) {
  const found = useHeaderChoices(serverId, artist, kind)
  const base = `/api/servers/${serverId}/library/artists/${artist}/fanart/${kind}`
  const words = WORDS[kind]
  const fit = kind === 'logo' ? 'max-h-full max-w-full object-contain p-3' : 'size-full object-cover'
  if (found.isPending) return <Spinner />
  if (found.isError) return <Notice tone="error">{errorMessage(found.error)}</Notice>
  const now = found.data
  // (What the header will have once saved: what's picked here, else what it has.)
  const chosen = picked === undefined ? now.chosen : typeof picked === 'string' ? picked : null
  return (
    <div className="space-y-4 text-sm">
      <p className="text-muted">
        {picked === null
          ? 'Back to the one chosen by itself, once saved.'
          : picked instanceof File
            ? `${picked.name}, once saved.`
            : picked !== undefined
              ? 'The one you picked, once saved.'
              : now.chosen === 'upload'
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
                  aria-pressed={chosen === one.id}
                  aria-label={`${kind === 'logo' ? 'Logo' : 'Picture'} ${one.id}, ${formatCount(one.likes)} ${one.likes === 1 ? 'like' : 'likes'}`}
                  onClick={() => onPick(one.id)}
                  className={`${tile} w-full border-2 transition-colors ${chosen === one.id ? 'border-accent' : 'border-transparent hover:border-border'}`}
                >
                  <img src={`${base}/choices/${one.id}`} alt="" className={fit} />
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
      {!now.note && now.choices.length === 0 && <p className="text-muted">{words.none}</p>}
      {kind === 'background' && (
        <div className="space-y-2">
          <p className="font-medium">From the web</p>
          {now.search ? (
            <Found
              serverId={serverId}
              artist={artist}
              title={title}
              picked={picked !== null && typeof picked === 'object' && !(picked instanceof File) ? picked.token : null}
              onChoose={onPick}
            />
          ) : (
            <p className="text-muted">
              Searching the web for pictures needs the image search (SearXNG), which isn’t set up on this server or is switched off.
            </p>
          )}
        </div>
      )}
      <FilePicker accept={words.accept} label={words.upload} hint={words.hint} onFile={onPick} />
      {(now.chosen || (picked !== undefined && picked !== null)) && picked !== null && (
        <Button onClick={() => onPick(null)}>Back to the most liked</Button>
      )}
    </div>
  )
}

/** In the real header (px): the room around what's in it. */
const INSET = 20

const clamp = (v: number, low = 0, high = 1) => Math.min(Math.max(v, low), high)

/**
 * The header as it will look, in small: the picture at the header's shape (as wide as the
 * page is now, as tall as the size chosen makes it), the logo over it where it will sit
 * (else the name). The size starts at the one the person has set; changing it here is
 * only for looking. The picture is dragged to choose which part shows (up and down; and
 * sideways once zoomed in), and zoomed into as far as it's big enough for; the sliders
 * under it do the same. The part is chosen for the usual size: taller sizes grow from it.
 */
function HeaderPreview({
  title,
  src,
  logo,
  view,
  onView,
}: {
  title: string
  /** The whole picture the header has, or would have (null: none). */
  src: string | null
  logo: string | null
  view: HeaderView
  onView: (view: HeaderView) => void
}) {
  const player = usePlayerSettings()
  const [size, setSize] = useState<HeroSize>(player.artist_hero)
  const [natural, setNatural] = useState<{ src: string; w: number; h: number } | null>(null)
  const [gone, setGone] = useState<{ picture?: string; logo?: string }>({})
  const [drag, setDrag] = useState<{ x: number; y: number; view: HeaderView; spot: number } | null>(null)
  const there = src !== null && gone.picture !== src
  const seen = there && natural?.src === src ? natural : null
  const page = document.querySelector('main')?.clientWidth || window.innerWidth
  const base = heroBase(window.innerWidth)
  // The part the header is cut from, and the band of it this size shows (px of the picture).
  const cut = seen ? heroWindow(seen.w, seen.h, view.spot, view.zoom, view.across) : null
  const steps = cut ? heroSteps(page, base, { w: cut.width, h: cut.height }) : [base]
  const height = steps[heroStart(steps, size)]
  const whole = cut ? (page * cut.height) / cut.width : height
  const band = (shown: number) => {
    if (!seen || !cut) return 0
    const onShown = view.spot === null ? null : clamp((view.spot * seen.h - cut.top) / cut.height)
    return cut.top + (((heroPosition(whole, shown, onShown) / 100) * Math.max(whole - shown, 0)) / page) * cut.width
  }
  // Where the middle of the usual size is with nothing chosen: where a drag starts from.
  const usual = seen && cut ? clamp((band(base) + ((base / 2) * cut.width) / page) / seen.h) : 0.5
  const most = seen ? heroMostZoom(seen.w) : 1
  const movable = Boolean(seen && cut && whole > base + 8)
  // (Of the preview's own width: everything in it is as much smaller as the preview is.)
  const scaled = (px: number) => `${((px / page) * 100).toFixed(3)}cqw`
  return (
    <div className="space-y-3">
      <div className="flex items-stretch gap-3">
        {seen && most > 1 && (
          <Tooltip content={view.zoom <= 1 ? 'Zoom: the whole width' : `Zoom: ${Math.min(view.zoom, most).toFixed(2)}×`}>
            {/* (As tall as the preview: the slider is laid on its side, as wide as that.) */}
            <div className="relative w-5 shrink-0 self-stretch" style={{ containerType: 'size' }}>
              <input
                type="range"
                min={1}
                max={most}
                step={0.01}
                value={Math.min(view.zoom, most)}
                aria-label="Zoom"
                aria-orientation="vertical"
                aria-valuetext={view.zoom <= 1 ? 'The whole width' : `${Math.min(view.zoom, most).toFixed(2)}×`}
                onChange={(e) => onView({ ...view, zoom: Number(e.target.value) })}
                className="absolute left-1/2 top-1/2 w-[100cqh] -translate-x-1/2 -translate-y-1/2 -rotate-90 touch-none"
                style={{ ['--fill' as string]: `${((Math.min(view.zoom, most) - 1) / (most - 1)) * 100}%` }}
              />
            </div>
          </Tooltip>
        )}
        <div
          data-testid="header-preview"
          className={`relative min-w-0 flex-1 touch-none select-none overflow-hidden rounded-xl bg-neutral-800 transition-[aspect-ratio] duration-300 motion-reduce:transition-none ${movable || view.zoom > 1 ? (drag ? 'cursor-grabbing' : 'cursor-grab') : ''}`}
          style={{ containerType: 'inline-size', aspectRatio: `${page} / ${height}` }}
          onPointerDown={(e) => {
            if (!seen || (!movable && view.zoom <= 1)) return
            e.currentTarget.setPointerCapture?.(e.pointerId)
            setDrag({ x: e.clientX, y: e.clientY, view, spot: view.spot ?? usual })
          }}
          onPointerMove={(e) => {
            if (!drag || !seen || !cut) return
            // (A pixel of the preview is this much of the picture.)
            const each = cut.width / e.currentTarget.clientWidth
            const half = cut.width / seen.w / 2
            onView({
              zoom: drag.view.zoom,
              // (From where the picture really stands: at an edge, the middle is half a width in.)
              across:
                drag.view.zoom > 1
                  ? clamp(clamp(drag.view.across, half, 1 - half) - ((e.clientX - drag.x) * each) / seen.w, half, 1 - half)
                  : drag.view.across,
              spot: movable ? clamp(drag.spot - ((e.clientY - drag.y) * each) / seen.h) : drag.view.spot,
            })
          }}
          onPointerUp={() => setDrag(null)}
          onPointerCancel={() => setDrag(null)}
        >
          {there && (
            <img
              key={src}
              src={src}
              alt={`${title}’s header picture`}
              draggable={false}
              onLoad={(e) => {
                const { naturalWidth: w, naturalHeight: h } = e.currentTarget
                if (w && h) setNatural({ src, w, h })
              }}
              onError={() => setGone((g) => ({ ...g, picture: src }))}
              className={seen && cut ? 'absolute max-w-none' : 'absolute inset-0 size-full object-cover'}
              style={
                seen && cut
                  ? {
                      width: `${(seen.w / cut.width) * 100}%`,
                      left: `${(-cut.left / cut.width) * 100}%`,
                      top: `${((-band(height) / cut.width) * 100).toFixed(3)}cqw`,
                    }
                  : undefined
              }
            />
          )}
          <div aria-hidden className="pointer-events-none absolute inset-0 bg-gradient-to-t from-black/75 via-black/15 to-transparent" />
          <div
            className="pointer-events-none absolute flex items-end"
            style={{ left: scaled(INSET), right: scaled(INSET), bottom: scaled(INSET) }}
          >
            {logo && gone.logo !== logo ? (
              <img
                key={logo}
                src={logo}
                alt={`${title}’s logo`}
                onError={() => setGone((g) => ({ ...g, logo }))}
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
      {seen && (movable || most > 1) && (
        <div className="space-y-2 text-sm">
          {view.zoom > 1 && (
            <Slider
              label="Left to right"
              value={Math.round(view.across * 100)}
              min={0}
              max={100}
              step={1}
              format={(v) => (v <= 0 ? 'The left' : v >= 100 ? 'The right' : v === 50 ? 'The middle' : `${v}% across`)}
              onChange={(v) => onView({ ...view, across: v / 100 })}
            />
          )}
          <p className="text-xs text-muted">
            Drag the picture to choose the part that shows. It’s chosen for the standard size: the taller sizes grow from there, equally up
            and down, and past an edge of the picture only the other way.
          </p>
          {(view.spot !== null || view.zoom > 1) && (
            <Button size="sm" onClick={() => onView({ spot: null, zoom: 1, across: 0.5 })}>
              As it is by itself
            </Button>
          )}
        </div>
      )}
    </div>
  )
}

/** Pictures the image search found, wide and big ones first, and only ones wide enough for
 * a header: of the artist, or what's typed. A click picks one (kept once saved). */
function Found({
  serverId,
  artist,
  title,
  picked,
  onChoose,
}: {
  serverId: number
  artist: number
  title: string
  picked: string | null
  onChoose: (found: { token: string; thumb: string }) => void
}) {
  const [typed, setTyped] = useState('')
  const [asked, setAsked] = useState<string | null>(null)
  const found = useHeaderSearch(serverId, artist, asked ?? '', asked !== null)
  return (
    <div className="space-y-3">
      <form
        className="flex gap-2"
        onSubmit={(e) => {
          e.preventDefault()
          setAsked(typed.trim())
        }}
      >
        <input
          type="search"
          value={typed}
          onChange={(e) => setTyped(e.target.value)}
          placeholder={`${title} band`}
          aria-label="Search the web for pictures"
          className={`${fieldClass} min-w-0 flex-1`}
        />
        <Button type="submit">Search</Button>
      </form>
      {asked === null ? null : found.isPending ? (
        <Spinner />
      ) : found.isError ? (
        <Notice tone="error">{errorMessage(found.error)}</Notice>
      ) : found.data.candidates.length === 0 ? (
        <p className="text-muted">{found.data.note ?? 'The search found nothing.'}</p>
      ) : (
        <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3">
          {found.data.candidates.map((one, at) => {
            const size = one.width && one.height ? `${formatCount(one.width)} × ${formatCount(one.height)}` : null
            return (
              <li key={one.token}>
                <button
                  type="button"
                  aria-pressed={picked === one.token}
                  aria-label={`Found picture ${at + 1}${one.label ? `, from ${one.label}` : ''}${size ? `, ${size}` : ''}`}
                  onClick={() => onChoose({ token: one.token, thumb: one.thumb })}
                  className={`${tile} w-full border-2 transition-colors ${picked === one.token ? 'border-accent' : 'border-transparent hover:border-border'}`}
                >
                  <img src={one.thumb} alt="" loading="lazy" className="size-full object-cover" />
                </button>
                <span className="mt-1 block truncate text-xs text-muted">{[one.label, size].filter(Boolean).join(' · ')}</span>
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}

/** A picked file as an address to show it from, let go of when another is picked. */
function useFileUrl(file: File | null): string | null {
  const url = useMemo(() => (file && typeof URL.createObjectURL === 'function' ? URL.createObjectURL(file) : null), [file])
  useEffect(() => () => void (url && URL.revokeObjectURL(url)), [url])
  return url
}

const AS_IT_IS: HeaderView = { spot: null, zoom: 1, across: 0.5 }

/**
 * An artist's header: how it will look, then its logo and its picture, one at a time.
 * Nothing changes until Save: what's picked is shown in the preview first. `libraryPicture`:
 * the library's own picture of the artist, which the header has until another is chosen.
 */
export function ArtistHeaderChooser({
  serverId,
  artist,
  title,
  libraryPicture,
  onDone,
}: {
  serverId: number
  artist: number
  title: string
  libraryPicture?: string | null
  /** Saved, or given up: a dialog closes. */
  onDone?: () => void
}) {
  const [kind, setKind] = useState<HeaderPicture>('logo')
  // What's picked and not saved yet (undefined: as it is).
  const [logo, setLogo] = useState<HeaderChoice | undefined>(undefined)
  const [picture, setPicture] = useState<HeaderChoice | undefined>(undefined)
  const [view, setView] = useState<HeaderView | undefined>(undefined)
  const background = useHeaderChoices(serverId, artist, 'background')
  const logos = useHeaderChoices(serverId, artist, 'logo')
  const save = useSaveHeader(serverId, artist)
  const fanart = `/api/servers/${serverId}/library/artists/${artist}/fanart`
  const pictureFile = useFileUrl(picture instanceof File ? picture : null)
  const logoFile = useFileUrl(logo instanceof File ? logo : null)
  // The picture the header has, whole: one chosen for it, else the library's own, else
  // fanart.tv's. One picked here comes first. (Back to the most liked: seen once saved.)
  const own = libraryPicture && !background.data?.chosen ? libraryPicture : null
  const src =
    picture instanceof File
      ? pictureFile
      : typeof picture === 'string'
        ? `${fanart}/background/draft?id=${picture}`
        : picture
          ? `${fanart}/background/draft?token=${encodeURIComponent(picture.token)}`
          : picture === null
            ? (libraryPicture ?? null)
            : (own ?? (background.dataUpdatedAt > 0 ? `${fanart}/background/whole?v=${background.dataUpdatedAt}` : null))
  const logoSrc =
    logo instanceof File
      ? logoFile
      : typeof logo === 'string'
        ? `${fanart}/logo/choices/${logo}`
        : logo === null
          ? null
          : logos.dataUpdatedAt > 0
            ? `${fanart}/logo?v=${logos.dataUpdatedAt}`
            : null
  // (Another picture: the part chosen of the last one says nothing about it.)
  const kept: HeaderView =
    picture !== undefined || !background.data
      ? AS_IT_IS
      : { spot: background.data.spot ?? null, zoom: background.data.zoom ?? 1, across: background.data.across ?? 0.5 }
  const changed = logo !== undefined || picture !== undefined || view !== undefined
  // (In a dialog the buttons stay under what scrolls; on a page they stick to its foot.)
  return (
    <div className={onDone ? 'flex min-h-0 flex-1 flex-col' : 'space-y-4'}>
      <div className={onDone ? '-mx-1 min-h-0 flex-1 space-y-4 overflow-y-auto px-1 pb-4' : 'contents'}>
        <HeaderPreview title={title} src={src} logo={logoSrc} view={view ?? kept} onView={setView} />
        <Segmented
          label="Which picture"
          value={kind}
          options={[
            ['logo', 'Logo'],
            ['background', 'Header picture'],
          ]}
          onChange={setKind}
        />
        <Choices
          key={kind}
          serverId={serverId}
          artist={artist}
          kind={kind}
          title={title}
          picked={kind === 'logo' ? logo : picture}
          onPick={(choice) => {
            if (kind === 'logo') return setLogo(choice)
            setPicture(choice)
            setView(undefined)
          }}
        />
        {save.isError && <Notice tone="error">{errorMessage(save.error)}</Notice>}
      </div>
      <div
        className={`-mx-1 flex shrink-0 items-center justify-end gap-2 border-t border-border bg-surface px-1 pt-3 ${onDone ? '' : 'sticky bottom-0 pb-3'}`}
      >
        {changed && !save.isPending && <span className="mr-auto text-sm text-muted">Not saved yet.</span>}
        {(onDone || changed) && (
          <Button
            variant="ghost"
            disabled={save.isPending}
            onClick={() => {
              setLogo(undefined)
              setPicture(undefined)
              setView(undefined)
              onDone?.()
            }}
          >
            {onDone ? 'Cancel' : 'Undo changes'}
          </Button>
        )}
        <Button
          variant="primary"
          disabled={!changed || save.isPending}
          onClick={() =>
            save.mutate(
              // (A picture's part is kept after the picture: a new picture starts with none.)
              { logo, background: picture, view },
              {
                onSuccess: () => {
                  setLogo(undefined)
                  setPicture(undefined)
                  setView(undefined)
                  onDone?.()
                },
              },
            )
          }
        >
          {save.isPending ? 'Saving…' : 'Save'}
        </Button>
      </div>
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
          panelClassName="max-h-[94dvh] w-full max-w-4xl"
          fill
        >
          <ArtistHeaderChooser
            serverId={serverId}
            artist={artist}
            title={title}
            libraryPicture={libraryPicture}
            onDone={() => setOpen(false)}
          />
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
