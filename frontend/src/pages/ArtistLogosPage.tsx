import { useEffect, useMemo, useState, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import {
  useHeaderChoices,
  useHeaderPlugin,
  useHeaderSearch,
  useHeaderVersions,
  usePickHeaderAgain,
  useSaveHeader,
  useTextLogoUrl,
  type HeaderChoice,
  type HeaderPicture,
  type HeaderView,
  type LogoAdjust,
} from '../api/artistLogos'
import { useArtworkArtist, usePickRoundAgain, useSaveRound, useUploadImage, type RoundPick, type Transform } from '../api/artwork'
import { errorMessage, type Schemas } from '../api/client'
import { isPluginTab, usePicturePlugins, type PluginTab } from '../api/plugins'
import type { UseQueryResult } from '@tanstack/react-query'
import { useMe, useOwnLibrary, usePlayerSettings } from '../api/hooks'
import { useHeaderLogoAsSource, useRoundLogoForHeader } from '../api/sameLogo'
import {
  HERO_LOGO,
  heroBase,
  heroFoot,
  heroMostZoom,
  heroPosition,
  heroStart,
  heroSteps,
  heroWindow,
  type HeroSize,
} from '../components/heroSize'
import { FilePicker } from '../components/controls'
import { Dialog } from '../components/Dialog'
import { LockIcon, PickAgainIcon } from '../components/LockIcon'
import { LogoAdjustments } from '../components/LogoAdjustments'
import { DEFAULT_TRANSFORM, isPlain, PLAIN_LOGO, useAdjustedLogo } from '../components/logoAdjust'
import { Segmented } from '../components/Segmented'
import { Tabs } from '../components/TabNav'
import { Switch } from '../components/Switch'
import { TextLogoForm } from '../components/TextLogoForm'
import { Tooltip } from '../components/Tooltip'
import { fieldClass } from '../components/looks'
import { Button, Help, Notice, Spinner } from '../components/ui'
import { formatCount, formatDate } from '../format'
import { ArtistEditor, type RoundDraft } from './ArtworkPage'

/** A picture on the dark tile it's seen against in an artist's header. */
const tile = 'flex h-24 items-center justify-center overflow-hidden rounded-lg bg-neutral-800'

/** How a picture nobody here chose is picked, as the library's setting says. */
const PICKED: Record<string, string> = {
  popular: 'the most popular one on fanart.tv',
  random: 'one of the five most popular on fanart.tv, chosen at random and kept until the next pick',
  shuffle: 'any of fanart.tv’s, chosen again as often as the library setting says',
}

/** What the header has where nobody here chose, as the library's setting picks it. */
function pickedByItself(kind: HeaderPicture, pick: string | undefined): string {
  const how = PICKED[pick ?? 'popular'] ?? PICKED.popular
  return kind === 'background'
    ? `The library’s own picture of the artist, otherwise ${how}, chosen automatically.`
    : `${how.charAt(0).toUpperCase()}${how.slice(1)}, chosen automatically. Without one, the header shows the artist’s name.`
}

const WORDS: Record<HeaderPicture, { none: string; upload: string; hint: string; accept: string }> = {
  background: {
    none: 'fanart.tv has no header picture for this artist. You can upload one.',
    upload: 'Upload a picture',
    hint: 'A wide picture, or drop one here. A taller picture is cropped to fit, around the part you choose.',
    accept: 'image/jpeg,image/png,image/webp',
  },
  logo: {
    none: 'fanart.tv has no logo with a see-through background for this artist. You can upload one.',
    upload: 'Upload a logo',
    hint: 'A picture with a see-through background, or drop one here',
    accept: 'image/png,image/webp,image/gif',
  },
}

/** Where a logo or header picture comes from, one tab each under the choice of which. */
type Source = 'fanart' | 'search' | 'custom' | 'upload' | 'previous' | PluginTab
const SOURCES: Record<HeaderPicture, { value: Source; label: string; help?: string }[]> = {
  logo: [
    { value: 'fanart', label: 'fanart.tv' },
    {
      value: 'search',
      label: 'Search',
      help: 'Only logos with a see-through background are shown. Each one is checked, so the first search takes a little while.',
    },
    {
      value: 'custom',
      label: 'Custom',
      help: 'Create a logo from the artist’s name in one of the server’s fonts. Created logos aren’t shared with other servers: only fanart.tv’s are.',
    },
    { value: 'upload', label: 'Upload' },
    { value: 'previous', label: 'Previous', help: 'Every logo chosen here is kept, so you can go back to any of them.' },
  ],
  background: [
    { value: 'fanart', label: 'fanart.tv' },
    { value: 'search', label: 'Search' },
    { value: 'upload', label: 'Upload' },
    { value: 'previous', label: 'Previous', help: 'Every picture chosen here is kept, so you can go back to any of them.' },
  ],
}
const WHAT: Record<HeaderPicture, string> = { logo: 'logo', background: 'header picture' }

/** The tabs for a logo or a header picture: the plugins of those that are on after the
 * image search, each by its name. */
function useSources(kind: HeaderPicture): { value: Source; label: string; help?: string }[] {
  const plugins = usePicturePlugins(kind === 'logo' ? 'logo' : 'header')
  return useMemo(() => {
    const tabs = SOURCES[kind]
    const after = tabs.findIndex((t) => t.value === 'search') + 1
    return [...tabs.slice(0, after), ...plugins.map((p) => ({ value: p.tab, label: p.name })), ...tabs.slice(after)]
  }, [kind, plugins])
}

/** A picture found by the image search or a plugin, chosen as itself. */
const foundToken = (picked: HeaderChoice | undefined) =>
  picked && typeof picked === 'object' && !(picked instanceof File) && 'token' in picked ? picked.token : null

/** A choice picked in the editor that's one of the versions kept (its id), else null. */
const versionOf = (picked: HeaderChoice | undefined): number | null =>
  picked && typeof picked === 'object' && !(picked instanceof File) && 'version' in picked ? picked.version : null

/** What the lock says (in its tooltip): whether the picture is locked (chosen here) or
 * picked by itself, as it is or as it will be once saved. */
function lockWords(
  kind: HeaderPicture,
  locked: boolean,
  picked: HeaderChoice | undefined,
  source: string | null,
  pick: string | undefined,
  lockable: boolean,
): string {
  const what = kind === 'logo' ? 'logo' : 'picture'
  const own = pickedByItself(kind, pick)
  if (picked === null) return `Unlocked when saved: ${own.charAt(0).toLowerCase()}${own.slice(1)}`
  if (picked !== undefined) return picked instanceof File ? `${picked.name}, locked when saved.` : 'Your choice, locked when saved.'
  if (!locked) return lockable ? `${own} Lock it to keep the current one.` : own
  const who =
    source === 'upload' ? 'One you uploaded' : source === 'search' ? 'One you found' : source === 'text' ? 'One you wrote' : 'One you chose'
  return `${who}, locked until you unlock it. When unlocked, the ${what} is chosen automatically again, and this one is kept under Previous versions.`
}

/** The lock, as a switch: on, the picture chosen here stays until it's switched off; off,
 * it's picked by itself (and, picked at random, can be picked again). */
function LockSwitch({
  kind,
  locked,
  picked,
  source,
  pick,
  shown,
  onPick,
  onPickAgain,
}: {
  kind: HeaderPicture
  locked: boolean
  picked: HeaderChoice | undefined
  source: string | null
  pick: string | undefined
  /** fanart.tv's one the header has now, which locking it keeps (null: none to lock). */
  shown: string | null
  onPick: (choice: HeaderChoice | undefined) => void
  onPickAgain: () => void
}) {
  const on = picked === null ? false : picked !== undefined ? true : locked
  const what = kind === 'logo' ? 'logo' : 'picture'
  return (
    <>
      {!on && picked === undefined && pick && pick !== 'popular' && (
        <Tooltip content="Choose another at random">
          <button
            type="button"
            aria-label="Choose another"
            onClick={onPickAgain}
            className="flex size-8 shrink-0 items-center justify-center rounded-full text-muted hover:bg-surface-2 hover:text-text"
          >
            <PickAgainIcon />
          </button>
        </Tooltip>
      )}
      <Tooltip content={lockWords(kind, locked, picked, source, pick, Boolean(shown))}>
        <span className="flex items-center gap-2 text-muted">
          <LockIcon open={!on} />
          <Switch
            label={`Lock the ${what}`}
            on={on}
            disabled={!on && picked !== null && !shown}
            onChange={(next) => {
              if (!next) onPick(locked ? null : undefined)
              else onPick(picked === null ? undefined : (shown ?? undefined))
            }}
          />
        </span>
      </Tooltip>
    </>
  )
}

/** The pictures or logos chosen for the artist before, to use again (as it was, with the
 * part of it that showed). */
function Versions({
  libraryId,
  artist,
  kind,
  picked,
  onPick,
  none,
}: {
  libraryId: number
  artist: number
  kind: HeaderPicture
  picked: number | null
  onPick: (choice: HeaderChoice) => void
  /** Said when there are none (once known). */
  none?: string
}) {
  const found = useHeaderVersions(libraryId, artist, kind)
  const versions = found.data?.versions ?? []
  if (found.isPending && none) return <Spinner />
  if (versions.length === 0) return none ? <p className="text-sm text-muted">{none}</p> : null
  const base = `/api/libraries/${libraryId}/library/artists/${artist}/fanart/${kind}/versions`
  const fit = kind === 'logo' ? 'max-h-full max-w-full object-contain p-3' : 'size-full object-cover'
  return (
    <div>
      <p className="mb-2 font-medium">
        <Help text="Every picture chosen here is kept, so you can go back to any of them.">Previous versions</Help>
      </p>
      <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3">
        {versions.map((one) => {
          const now = found.data?.current === one.id
          const by = one.by ? `, by ${one.by}` : ''
          return (
            <li key={one.id}>
              <Tooltip className="w-full" content={`${formatDate(one.at)}${by}${now ? ' (now)' : ''}`}>
                <button
                  type="button"
                  disabled={!one.kept}
                  aria-pressed={picked === one.id}
                  aria-label={`Chosen ${formatDate(one.at)}${by}${now ? ', now' : ''}`}
                  onClick={() =>
                    onPick({
                      version: one.id,
                      view: one.view ? { spot: one.view.spot, zoom: one.view.zoom ?? 1, across: one.view.across ?? 0.5 } : null,
                    })
                  }
                  className={`${tile} relative w-full border-2 transition-colors disabled:opacity-40 ${picked === one.id ? 'border-accent' : 'border-transparent hover:border-border'}`}
                >
                  <img src={`${base}/${one.id}?small=true`} alt="" className={fit} />
                  {now && (
                    <span className="absolute top-1.5 right-1.5 flex size-6 items-center justify-center rounded-full bg-black/60 text-white">
                      <LockIcon className="size-3.5" />
                    </span>
                  )}
                </button>
              </Tooltip>
            </li>
          )
        })}
      </ul>
    </div>
  )
}

/** One of the header's two pictures for an artist: the ones to choose from, a search of the
 * web (a header picture), an upload, and back to the most liked. Nothing is kept here:
 * `picked` is what's been chosen in the editor and not saved yet (undefined: nothing). */
function Choices({
  libraryId,
  artist,
  kind,
  source,
  asked,
  picked,
  onPick,
  beside = false,
}: {
  libraryId: number
  artist: number
  kind: HeaderPicture
  source: Source
  /** What was searched for (null: nothing yet). */
  asked: string | null
  picked: HeaderChoice | undefined
  onPick: (choice: HeaderChoice) => void
  /** fanart.tv's or the web's, laid out in the editor's three columns with the logo's
   * adjustments in the third: the first two beside them, under the tabs, and three to a row
   * after that. */
  beside?: boolean
}) {
  const found = useHeaderChoices(libraryId, artist, kind)
  if (source === 'previous')
    return (
      <Versions
        libraryId={libraryId}
        artist={artist}
        kind={kind}
        picked={versionOf(picked)}
        onPick={onPick}
        none={`Nothing has been chosen here for this artist’s ${WHAT[kind]} yet.`}
      />
    )
  if (source === 'search')
    return asked === null ? null : (
      <SearchFound
        libraryId={libraryId}
        artist={artist}
        kind={kind}
        asked={asked}
        picked={foundToken(picked)}
        onChoose={onPick}
        beside={beside}
      />
    )
  if (isPluginTab(source))
    return (
      <PluginFound
        libraryId={libraryId}
        artist={artist}
        kind={kind}
        tab={source}
        picked={foundToken(picked)}
        onChoose={onPick}
        beside={beside}
      />
    )
  if (source !== 'fanart') return null
  const base = `/api/libraries/${libraryId}/library/artists/${artist}/fanart/${kind}`
  const words = WORDS[kind]
  const fit = kind === 'logo' ? 'max-h-full max-w-full object-contain p-3' : 'size-full object-cover'
  // (Beside the adjustments, what isn't a picture keeps to the two columns under the tabs.)
  const left = beside ? 'col-span-2' : ''
  if (found.isPending)
    return (
      <div className={left}>
        <Spinner />
      </div>
    )
  if (found.isError)
    return (
      <div className={left}>
        <Notice tone="error">{errorMessage(found.error)}</Notice>
      </div>
    )
  const now = found.data
  // (What the header will have once saved: what's picked here, else what it has.)
  const chosen = picked === undefined ? now.chosen : typeof picked === 'string' ? picked : null
  return (
    <div className={beside ? 'contents text-sm' : 'space-y-4 text-sm'}>
      {now.note && (
        <div className={left}>
          <Notice>{now.note}</Notice>
        </div>
      )}
      {[
        {
          heading: 'Most popular',
          help: 'The ones chosen most on other servers, then the most liked on fanart.tv.',
          list: now.choices.slice(0, POPULAR),
        },
        { heading: 'More from fanart.tv', help: null, list: now.choices.slice(POPULAR) },
      ].map(
        ({ heading, help, list }, i) =>
          list.length > 0 && (
            <div key={heading} className={beside ? 'contents' : ''}>
              <p className={`font-medium ${beside ? (i === 0 ? 'col-span-2' : 'col-span-full mt-2') : 'mb-2'}`}>
                {help ? <Help text={help}>{heading}</Help> : heading}
              </p>
              <ul role="list" className={beside ? 'contents' : 'grid grid-cols-2 gap-3 sm:grid-cols-3'}>
                {list.map((one) => {
                  const servers = one.servers ?? 0
                  const likes = `${formatCount(one.likes)} ${one.likes === 1 ? 'like' : 'likes'}`
                  const on = servers > 0 ? `chosen on ${formatCount(servers)} ${servers === 1 ? 'server' : 'servers'}, ` : ''
                  return (
                    <li key={one.id}>
                      <button
                        type="button"
                        aria-pressed={chosen === one.id}
                        aria-label={`${kind === 'logo' ? 'Logo' : 'Picture'} ${one.id}, ${on}${likes}`}
                        onClick={() => onPick(one.id)}
                        className={`${tile} relative w-full border-2 transition-colors ${chosen === one.id ? 'border-accent' : 'border-transparent hover:border-border'}`}
                      >
                        <img src={`${base}/choices/${one.id}`} alt="" className={fit} />
                        {servers > 0 && (
                          <span aria-hidden className="absolute bottom-1.5 left-1.5 rounded-full bg-black/60 px-1.5 text-xs text-white">
                            {formatCount(servers)}
                          </span>
                        )}
                      </button>
                    </li>
                  )
                })}
              </ul>
            </div>
          ),
      )}
      {!now.note && now.choices.length === 0 && <p className={`text-muted ${left}`}>{words.none}</p>}
    </div>
  )
}

/** How many of the most popular are listed first (and "random popular" picks from). */
const POPULAR = 5

/** In the real header (px): the room beside what's in it, and under it. */
const INSET = 20
const FOOT = 0

const clamp = (v: number, low = 0, high = 1) => Math.min(Math.max(v, low), high)

/**
 * The header as it will look, in small: the picture at the header's shape (as wide as the
 * page is now, as tall as the size chosen makes it), its foot fading into a blur as it does
 * there, and the logo over it where it will sit (else the name). The size starts at the one the person has set; changing it here is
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
  start,
}: {
  title: string
  /** The whole picture the header has, or would have (null: none). */
  src: string | null
  logo: string | null
  view: HeaderView
  onView: (view: HeaderView) => void
  /** On the left of the row above it (the header size and Reset are on the right). */
  start?: ReactNode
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
  const placed = {
    className: seen && cut ? 'absolute max-w-none' : 'absolute inset-0 size-full object-cover',
    style:
      seen && cut
        ? {
            width: `${(seen.w / cut.width) * 100}%`,
            left: `${(-cut.left / cut.width) * 100}%`,
            top: `${((-band(height) / cut.width) * 100).toFixed(3)}cqw`,
          }
        : undefined,
  }
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">{start}</div>
        <div className="flex items-center gap-3">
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
          {seen && (movable || most > 1) && (view.spot !== null || view.zoom > 1) && (
            <Tooltip content="Back to the whole width, as the picture is by itself">
              <Button size="sm" onClick={() => onView({ spot: null, zoom: 1, across: 0.5 })}>
                Reset
              </Button>
            </Tooltip>
          )}
        </div>
      </div>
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
          {seen && <img src={seen.src} alt="" draggable={false} {...placed} className={`${placed.className} blur-md`} />}
          {there && (
            <div className="absolute inset-0" style={heroFoot}>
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
                className={placed.className}
                style={placed.style}
              />
            </div>
          )}
          <div
            className="pointer-events-none absolute flex items-end"
            style={{ left: scaled(INSET), right: scaled(INSET), bottom: scaled(FOOT) }}
          >
            <div className="relative isolate flex min-w-0">
              <span
                aria-hidden
                className="absolute -z-10 bg-black/34"
                style={{ inset: `-${scaled(12)} -${scaled(12)} 0`, borderRadius: scaled(32), filter: `blur(${scaled(39)})` }}
              />
              {logo && gone.logo !== logo ? (
                <img
                  key={logo}
                  src={logo}
                  alt={`${title}’s logo`}
                  onError={() => setGone((g) => ({ ...g, logo }))}
                  className="min-w-0 max-w-[60cqw] object-contain object-left drop-shadow-[0_2px_8px_rgba(0,0,0,.5)]"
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
      </div>
      {seen && (movable || most > 1) && (
        <p className="text-xs text-muted">
          Drag the picture to choose which part shows. Taller header sizes grow from that part, equally up and down.
        </p>
      )}
    </div>
  )
}

/** What to search the web for, with the server's own search already in it. */
function SearchForm({
  kind,
  typed,
  onType,
  onSearch,
}: {
  kind: HeaderPicture
  typed: string
  onType: (typed: string) => void
  onSearch: () => void
}) {
  return (
    <form
      className="flex gap-2"
      onSubmit={(e) => {
        e.preventDefault()
        onSearch()
      }}
    >
      <Button type="submit">Search</Button>
      <input
        type="search"
        value={typed}
        onChange={(e) => onType(e.target.value)}
        aria-label={`Search the web for ${kind === 'logo' ? 'logos' : 'pictures'}`}
        className={`${fieldClass} min-w-0 flex-1`}
      />
    </form>
  )
}

/** Pictures the image search found for `asked`, wide and big ones first, and only ones wide
 * enough for a header. A click picks one (kept once saved). */
type FoundProps = {
  libraryId: number
  artist: number
  kind: HeaderPicture
  picked: string | null
  onChoose: (found: { token: string; thumb: string }) => void
  /** Laid out in the editor's three columns, as fanart.tv's are (Choices). */
  beside?: boolean
}

function SearchFound({ asked, ...props }: FoundProps & { asked: string }) {
  const found = useHeaderSearch(props.libraryId, props.artist, props.kind, asked, true)
  return <Found found={found} checking={props.kind === 'logo'} {...props} />
}

function PluginFound({ tab, ...props }: FoundProps & { tab: PluginTab }) {
  const found = useHeaderPlugin(props.libraryId, props.artist, props.kind, tab)
  return <Found found={found} {...props} />
}

/** Pictures found (by the image search or a plugin) to choose from. */
function Found({
  found,
  kind,
  picked,
  onChoose,
  beside = false,
  checking = false,
}: FoundProps & {
  found: UseQueryResult<Schemas['CandidatesOut']>
  /** Each is looked at for a see-through background while it's asked. */
  checking?: boolean
}) {
  const what = kind === 'logo' ? 'logos' : 'pictures'
  // (Beside the adjustments, what isn't a picture keeps to the two columns under the tabs.)
  const left = beside ? 'col-span-2' : ''
  return (
    <div className={beside ? 'contents text-sm' : 'text-sm'}>
      {found.isPending ? (
        checking ? (
          <p className={`flex items-center gap-2 text-muted ${left}`}>
            <Spinner /> Checking which have a see-through background…
          </p>
        ) : (
          <div className={left}>
            <Spinner />
          </div>
        )
      ) : found.isError ? (
        <div className={left}>
          <Notice tone="error">{errorMessage(found.error)}</Notice>
        </div>
      ) : found.data.candidates.length === 0 ? (
        <p className={`text-muted ${left}`}>{found.data.note ?? `No ${what} found.`}</p>
      ) : (
        <ul role="list" className={beside ? 'contents' : 'grid grid-cols-2 gap-3 sm:grid-cols-3'}>
          {found.data.candidates.map((one, at) => {
            const size = one.width && one.height ? `${formatCount(one.width)} × ${formatCount(one.height)}` : null
            return (
              <li key={one.token}>
                <button
                  type="button"
                  aria-pressed={picked === one.token}
                  aria-label={`Found ${kind === 'logo' ? 'logo' : 'picture'} ${at + 1}${one.label ? `, from ${one.label}` : ''}${size ? `, ${size}` : ''}`}
                  onClick={() => onChoose({ token: one.token, thumb: one.thumb })}
                  className={`${tile} w-full border-2 transition-colors ${picked === one.token ? 'border-accent' : 'border-transparent hover:border-border'}`}
                >
                  <img
                    src={one.thumb}
                    alt=""
                    loading="lazy"
                    className={kind === 'logo' ? 'max-h-full max-w-full object-contain p-3' : 'size-full object-cover'}
                  />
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

/** A picked file as an address to show it from, let go of when another is picked. (Made
 * from a Blob of the file, which shares its bytes: code scanning reads an address made from
 * the file itself as the page's own text.) */
function useFileUrl(file: File | null): string | null {
  const url = useMemo(
    () => (file && typeof URL.createObjectURL === 'function' ? URL.createObjectURL(new Blob([file], { type: file.type })) : null),
    [file],
  )
  useEffect(() => () => void (url && URL.revokeObjectURL(url)), [url])
  return url
}

const AS_IT_IS: HeaderView = { spot: null, zoom: 1, across: 0.5 }

/** The artist's round picture, as Library → Edit → Artist logos has it: what's picked is saved
 * with the header's. Its lock goes where the header's does. */
function RoundLogo({
  libraryId,
  artist,
  draft,
  lockSlot,
  beside,
}: {
  libraryId: number
  artist: number
  draft: RoundDraft
  lockSlot?: HTMLElement | null
  beside: ReactNode
}) {
  const me = useMe()
  const found = useArtworkArtist(libraryId, artist)
  const again = usePickRoundAgain(libraryId)
  const random = (useOwnLibrary(true).data?.picture_pick ?? 'popular') !== 'popular'
  if (found.isPending) return <Spinner />
  if (found.isError) return <Notice tone="error">{errorMessage(found.error)}</Notice>
  const { locked = false, picked = false } = found.data
  const { pick, onPick } = draft
  const on = pick === undefined ? locked : !('unlock' in pick)
  const words =
    pick === undefined
      ? locked
        ? 'Created here, locked until you unlock it. When unlocked, the library’s own picture is shown again, and this one is kept under Previous versions.'
        : picked
          ? 'Chosen automatically, created the way most other servers created it, as set in the library’s settings.'
          : 'The library’s own picture of the artist.'
      : on
        ? 'Your choice, locked when saved.'
        : 'Unlocked when saved: the library’s own picture is shown again.'
  const lock = (
    <>
      {!on && pick === undefined && picked && random && (
        <Tooltip content="Choose another at random">
          <button
            type="button"
            aria-label="Choose another"
            disabled={again.isPending}
            onClick={() => again.mutate(artist)}
            className="flex size-8 shrink-0 items-center justify-center rounded-full text-muted hover:bg-surface-2 hover:text-text"
          >
            <PickAgainIcon />
          </button>
        </Tooltip>
      )}
      <Tooltip content={words}>
        <span className="flex items-center gap-2 text-muted">
          <LockIcon open={!on} />
          <Switch
            label="Lock the artist logo"
            on={on}
            disabled={!on && pick === undefined}
            onChange={(next) => onPick(next || !locked ? undefined : { unlock: true })}
          />
        </span>
      </Tooltip>
    </>
  )
  return (
    <>
      {lockSlot === undefined ? <div className="flex items-center gap-2">{lock}</div> : lockSlot && createPortal(lock, lockSlot)}
      {again.isError && <Notice tone="error">{errorMessage(again.error)}</Notice>}
      <ArtistEditor libraryId={libraryId} artist={found.data} isAdmin={Boolean(me.data?.is_admin)} draft={draft} beside={beside} />
    </>
  )
}

/**
 * An artist's header: how it will look, then its logo and its picture, one at a time; and the
 * artist's round logo. The two logos can be the same one: each can be taken from the other.
 * Nothing changes until Save: what's picked is shown in the preview first. `libraryPicture`:
 * the library's own picture of the artist, which the header has until another is chosen.
 */
export function ArtistHeaderChooser({
  libraryId,
  artist,
  title,
  libraryPicture,
  onDone,
  lockSlot,
}: {
  libraryId: number
  artist: number
  title: string
  libraryPicture?: string | null
  /** Saved, or given up: a dialog closes. */
  onDone?: () => void
  /** Where the lock goes (a dialog's header); without one, it's above the choices. */
  lockSlot?: HTMLElement | null
}) {
  // (The header picture first: it's most of the header.)
  const [part, setPart] = useState<HeaderPicture | 'round'>('background')
  const kind = part === 'round' ? 'logo' : part
  // What's picked and not saved yet (undefined: as it is).
  const [logo, setLogo] = useState<HeaderChoice | undefined>(undefined)
  const [picture, setPicture] = useState<HeaderChoice | undefined>(undefined)
  const [view, setView] = useState<HeaderView | undefined>(undefined)
  const [adjust, setAdjust] = useState<LogoAdjust | undefined>(undefined)
  const [round, setRound] = useState<RoundPick | undefined>(undefined)
  const [transform, setTransform] = useState<Transform>(DEFAULT_TRANSFORM)
  // Where each one comes from, and what's searched for (the server's own search, to start).
  const [sources, setSources] = useState<Record<HeaderPicture, Source>>({ logo: 'fanart', background: 'fanart' })
  const [search, setSearch] = useState<Record<HeaderPicture, { typed: string; asked: string | null }>>({
    logo: { typed: `${title} logo`, asked: null },
    background: { typed: `${title} band`, asked: null },
  })
  const tabs = useSources(kind)
  // (A plugin's tab, once the plugin is off: back to the first.)
  const source = tabs.some((t) => t.value === sources[kind]) ? sources[kind] : tabs[0].value
  const background = useHeaderChoices(libraryId, artist, 'background')
  const logos = useHeaderChoices(libraryId, artist, 'logo')
  // How the logo is adjusted: as changed here, else as it was saved (another logo isn't).
  const adjusted = logo === undefined ? (logos.data?.adjust ?? null) : null
  const adjustNow = adjust ?? adjusted ?? PLAIN_LOGO
  const save = useSaveHeader(libraryId, artist)
  const saveRound = useSaveRound(libraryId, artist)
  const saving = save.isPending || saveRound.isPending
  const upload = useUploadImage(libraryId)
  const fromHeader = useHeaderLogoAsSource(libraryId, artist)
  const fromRound = useRoundLogoForHeader(libraryId, artist)
  const fanart = `/api/libraries/${libraryId}/library/artists/${artist}/fanart`
  const pictureFile = useFileUrl(picture instanceof File ? picture : null)
  const logoFile = useFileUrl(logo instanceof File ? logo : null)
  const logoText = useTextLogoUrl(
    libraryId,
    artist,
    logo && typeof logo === 'object' && !(logo instanceof File) && 'text' in logo ? logo.text : null,
  )
  const again = usePickHeaderAgain(libraryId, artist)
  // The picture the header has, whole: one chosen for it, else the library's own, else
  // fanart.tv's. One picked here comes first. (Back to the most liked: seen once saved.)
  const own = libraryPicture && !background.data?.chosen ? libraryPicture : null
  const pictureVersion = versionOf(picture)
  const logoVersion = versionOf(logo)
  const src =
    picture instanceof File
      ? pictureFile
      : typeof picture === 'string'
        ? `${fanart}/background/draft?id=${encodeURIComponent(picture)}`
        : pictureVersion !== null
          ? `${fanart}/background/versions/${pictureVersion}`
          : picture && 'token' in picture
            ? `${fanart}/background/draft?token=${encodeURIComponent(picture.token)}`
            : picture === null
              ? (libraryPicture ?? null)
              : (own ?? (background.dataUpdatedAt > 0 ? `${fanart}/background/whole?v=${background.dataUpdatedAt}` : null))
  const logoSrc =
    logo instanceof File
      ? logoFile
      : typeof logo === 'string'
        ? `${fanart}/logo/choices/${encodeURIComponent(logo)}`
        : logoVersion !== null
          ? `${fanart}/logo/versions/${logoVersion}`
          : logo && typeof logo === 'object' && !(logo instanceof File) && 'text' in logo
            ? logoText
            : logo && typeof logo === 'object' && 'token' in logo
              ? `${fanart}/logo/draft?token=${encodeURIComponent(logo.token)}`
              : logo === null
                ? null
                : logos.dataUpdatedAt > 0
                  ? // (Adjusted: the logo as it was chosen, with the adjustments drawn over it.)
                    `${fanart}/logo${adjusted ? '/plain' : ''}?v=${logos.dataUpdatedAt}`
                  : null
  const logoShown = useAdjustedLogo(logoSrc, adjustNow)
  // (Another picture: the part chosen of the last one says nothing about it.)
  const kept: HeaderView =
    picture !== undefined || !background.data
      ? AS_IT_IS
      : { spot: background.data.spot ?? null, zoom: background.data.zoom ?? 1, across: background.data.across ?? 0.5 }
  const headerChanged = logo !== undefined || picture !== undefined || view !== undefined || adjust !== undefined
  const changed = headerChanged || round !== undefined
  const undoHeader = () => {
    setLogo(undefined)
    setPicture(undefined)
    setView(undefined)
    setAdjust(undefined)
  }
  const undoRound = () => {
    setRound(undefined)
    setTransform(DEFAULT_TRANSFORM)
  }
  /** The header's first, then the round one: what's saved isn't saved again after an error. */
  const saveAll = async () => {
    try {
      if (headerChanged) {
        // (A picture's part is kept after the picture: a new picture starts with none.)
        await save.mutateAsync({
          logo: logo !== undefined ? logo : lockFirst,
          background: picture,
          view,
          adjust: logo === null ? undefined : adjust,
        })
        undoHeader()
      }
      if (round) {
        await saveRound.mutateAsync({ pick: round, transform })
        undoRound()
      }
      onDone?.()
    } catch {
      // (Shown from the mutations.)
    }
  }
  const takeHeaders = () =>
    fromHeader.mutate(
      {
        // (Unlocked here: the one it goes back to.)
        logo: logo === null ? (logos.data?.shown ?? undefined) : logo,
        upload: async (file) => (await upload.mutateAsync(file)).upload_id,
      },
      {
        onSuccess: ({ source, file, adjust: saved }) => {
          setRound({ source, file, id: typeof logo === 'string' ? logo : null })
          setTransform({ ...transform, ...PLAIN_LOGO, ...(adjust ?? saved ?? {}) })
        },
      },
    )
  const takeRounds = () =>
    fromRound.mutate(
      { pick: round, transform },
      {
        onSuccess: ({ logo, adjust }) => {
          setLogo(logo)
          setAdjust(isPlain(adjust) ? undefined : adjust)
        },
      },
    )
  // (Adjusting a logo picked by itself keeps it: it's chosen first.)
  const lockFirst = adjust !== undefined && logo === undefined && !logos.data?.chosen ? (logos.data?.shown ?? undefined) : undefined
  const pick = (choice: HeaderChoice | undefined) => {
    if (kind === 'logo') return setLogo(choice)
    setPicture(choice)
    // (A picture chosen before comes back with the part of it that showed.)
    setView(
      choice && typeof choice === 'object' && !(choice instanceof File) && 'version' in choice ? (choice.view ?? undefined) : undefined,
    )
  }
  const these = (kind === 'logo' ? logos : background).data
  // (The adjustments show only with a logo from fanart.tv, the web, a plugin, or an upload.)
  const found = source === 'search' || isPluginTab(source)
  const adjusting = kind === 'logo' && (source === 'fanart' || found || source === 'upload') && Boolean(logoSrc)
  // fanart.tv's logos, the web's, or a plugin's fill the room under the tabs, beside the
  // adjustments, and go on below. (fanart.tv's have a heading first: the adjustments go down
  // one row more.)
  const beside = adjusting && (source === 'fanart' || found)
  const lock = these && !these.note && (
    <LockSwitch
      key={kind}
      kind={kind}
      locked={Boolean(these.chosen)}
      picked={kind === 'logo' ? logo : picture}
      source={these.chosen ?? null}
      pick={these.pick}
      // (The library's own picture, which the header has before fanart.tv's, can't be locked.)
      shown={kind === 'background' && own ? null : (these.shown ?? null)}
      onPick={pick}
      onPickAgain={() => again.mutate()}
    />
  )
  const which = (
    <Segmented
      label="Which picture"
      value={part}
      options={[
        ['background', 'Header picture'],
        ['logo', 'Header logo'],
        ['round', 'Artist logo'],
      ]}
      onChange={setPart}
    />
  )
  // (In a dialog the buttons stay under what scrolls; on a page they stick to its foot.)
  return (
    <div className={onDone ? 'flex min-h-0 flex-1 flex-col' : 'space-y-4'}>
      <div className={onDone ? '-mx-1 min-h-0 flex-1 space-y-4 overflow-y-auto px-1 pb-4' : 'contents'}>
        {part === 'round' ? (
          <>
            {which}
            <RoundLogo
              libraryId={libraryId}
              artist={artist}
              lockSlot={lockSlot}
              draft={{ pick: round, onPick: setRound, transform, onTransform: setTransform }}
              beside={
                <SameLogo
                  label="Use the header’s logo"
                  tip="The same logo as in the header, with its adjustments"
                  busy={fromHeader.isPending}
                  onClick={takeHeaders}
                />
              }
            />
            {fromHeader.isError && <Notice tone="error">{errorMessage(fromHeader.error)}</Notice>}
          </>
        ) : (
          <>
            <HeaderPreview
              title={title}
              src={src}
              logo={logoShown}
              view={view ?? kept}
              onView={setView}
              start={
                <>
                  {which}
                  {lockSlot === undefined && lock}
                </>
              }
            />
            {lockSlot && lock && createPortal(lock, lockSlot)}
            {/* (Which, where from, and searching or uploading on the left; the logo’s adjustments on the right.) */}
            <div
              className={`grid items-start ${beside ? 'grid-cols-2 gap-3 sm:grid-cols-3' : adjusting ? 'gap-4 sm:grid-cols-[minmax(0,1fr)_17rem]' : 'gap-4'}`}
            >
              <div className={`min-w-0 space-y-3 ${beside ? 'col-span-2' : ''}`}>
                {kind === 'logo' && (
                  <div className="flex">
                    <SameLogo
                      label="Use the artist logo"
                      tip="The same logo as on the artist’s round picture, with its adjustments"
                      busy={fromRound.isPending}
                      onClick={takeRounds}
                    />
                  </div>
                )}
                {kind === 'logo' && fromRound.isError && <Notice tone="error">{errorMessage(fromRound.error)}</Notice>}
                <Tabs label="Where from" tabs={tabs} value={source} onChange={(to) => setSources({ ...sources, [kind]: to })} />
                {source === 'search' &&
                  (these?.search ? (
                    <SearchForm
                      kind={kind}
                      typed={search[kind].typed}
                      onType={(typed) => setSearch({ ...search, [kind]: { ...search[kind], typed } })}
                      onSearch={() => setSearch({ ...search, [kind]: { ...search[kind], asked: search[kind].typed.trim() } })}
                    />
                  ) : (
                    these && (
                      <p className="text-sm text-muted">
                        Searching the web for {kind === 'logo' ? 'logos' : 'pictures'} needs the image search (SearXNG), which isn’t set up
                        or is turned off.
                      </p>
                    )
                  ))}
                {source === 'upload' && (
                  <FilePicker accept={WORDS[kind].accept} label={WORDS[kind].upload} hint={WORDS[kind].hint} onFile={pick} />
                )}
              </div>
              {adjusting && (
                <div
                  className={`rounded-xl border border-border p-3 ${beside ? `col-span-2 sm:col-span-1 sm:col-start-3 sm:row-start-1 ${source === 'fanart' ? 'sm:row-span-3' : 'sm:row-span-2'}` : ''}`}
                >
                  <LogoAdjustments
                    value={adjustNow}
                    onChange={(p) => setAdjust({ ...adjustNow, ...p })}
                    onReset={() => setAdjust(PLAIN_LOGO)}
                  />
                </div>
              )}
              {beside && (
                <Choices
                  key={kind}
                  libraryId={libraryId}
                  artist={artist}
                  kind={kind}
                  source={source}
                  asked={search[kind].asked}
                  picked={logo}
                  onPick={pick}
                  beside
                />
              )}
            </div>
            {kind === 'logo' && source === 'custom' && <TextLogoForm title={title} onChange={(text) => pick({ text })} />}
            {!beside && (
              <Choices
                key={kind}
                libraryId={libraryId}
                artist={artist}
                kind={kind}
                source={source}
                asked={search[kind].asked}
                picked={kind === 'logo' ? logo : picture}
                onPick={pick}
              />
            )}
          </>
        )}
        {save.isError && <Notice tone="error">{errorMessage(save.error)}</Notice>}
        {saveRound.isError && <Notice tone="error">{errorMessage(saveRound.error)}</Notice>}
      </div>
      {/* (In the dialog: across it, as its header's line is, on the dialog's own glass. On
          its own page: floats at the foot of the screen, above the tab bar or the
          now-playing bar, on a background of its own.) */}
      <div
        className={`flex shrink-0 items-center justify-end gap-2 border-t border-border pt-3 ${onDone ? '-mx-5 px-5' : 'sticky bottom-20 z-20 -mx-1 bg-surface px-1 pb-3 md:bottom-[var(--np-bottom,0px)]'}`}
      >
        {changed && !saving && <span className="mr-auto text-sm text-muted">Not saved yet.</span>}
        {(onDone || changed) && (
          <Button
            variant="ghost"
            disabled={saving}
            onClick={() => {
              undoHeader()
              undoRound()
              onDone?.()
            }}
          >
            {onDone ? 'Cancel' : 'Undo changes'}
          </Button>
        )}
        <Button variant="primary" disabled={!changed || saving} onClick={() => void saveAll()}>
          {saving ? 'Saving…' : 'Save'}
        </Button>
      </div>
    </div>
  )
}

/** Takes the other logo (the header's, or the round one's), to have the same in both. */
function SameLogo({ label, tip, busy, onClick }: { label: string; tip: string; busy: boolean; onClick: () => void }) {
  return (
    <Tooltip content={tip}>
      <Button variant="secondary" busy={busy} onClick={onClick}>
        {label}
      </Button>
    </Tooltip>
  )
}

/** On an artist's page, for the server's owner (Play: in the header, beside its size button,
 * or by the name when the artist has no header picture; Explore: by the name): opens the chooser of the header's picture and logo for that artist. */
export function ArtistHeaderButton({
  libraryId,
  artist,
  title,
  className,
  libraryPicture,
}: {
  libraryId: number
  artist: number
  title: string
  className: string
  libraryPicture?: string | null
}) {
  const [open, setOpen] = useState(false)
  const [slot, setSlot] = useState<HTMLDivElement | null>(null)
  return (
    <>
      <Tooltip content="Choose the header picture, its logo, and the artist logo">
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
          subtitle="The picture and logo at the top of the artist’s page in Play, and the round artist logo, for everyone on this server."
          onClose={() => setOpen(false)}
          panelClassName="max-h-[94dvh] w-full max-w-4xl"
          fill
          actions={<div ref={setSlot} className="flex items-center gap-2" />}
        >
          <ArtistHeaderChooser
            libraryId={libraryId}
            artist={artist}
            title={title}
            libraryPicture={libraryPicture}
            onDone={() => setOpen(false)}
            lockSlot={slot}
          />
        </Dialog>
      )}
    </>
  )
}
