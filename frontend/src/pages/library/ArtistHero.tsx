import { menuProps } from '../../player/quickMenu'
import {
  HERO_LOGO,
  HERO_PART,
  HERO_REACH,
  HERO_SHADE,
  heroFoot,
  heroBase,
  heroPosition,
  heroSizeOf,
  heroStart,
  heroSteps,
} from '../../components/heroSize'
import { start as startPlaying } from '../../player/playingOn'
import { usePlayerSettings, useSetPreferences } from '../../api/hooks'
import { useLayoutEffect, useEffect, useMemo, useState } from 'react'
import { HeroPhoto } from '../../components/HeroPhoto'
import { ArtistHeaderButton } from '../ArtistLogosPage'
import { Tooltip } from '../../components/Tooltip'
import { TrimmedLogo } from '../../components/TrimmedLogo'
import { imageUrl, useActiveLibrary } from '../../api/library'
import { type HeroArtist, heroCovers, collageOf, heroPicture } from './shared'

/** The hero's size button: what the next size is. */
const HERO_SIZING = {
  larger: { label: 'Show more of the picture', icon: 'M7 9l5-5 5 5M7 15l5 5 5-5' },
  whole: { label: 'Show the whole picture', icon: 'M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5' },
  collapse: { label: 'Back to standard size', icon: 'M7 4l5 5 5-5M7 20l5-5 5 5' },
}

/** Play mode's artist header: the artist's picture (else fanart.tv's background), the
 * logo (else the name), and play and shuffle. The picture is as wide as the page and starts at
 * its top, behind the link back. Nothing to show: no header. */
export function ArtistHero({ libraryId, artist: a }: { libraryId: number; artist: HeroArtist }) {
  const fanart = `/api/libraries/${libraryId}/library/artists/${a.item_key}/fanart`
  // (In the pictures' addresses: it changes when the owner chooses another, so that one shows.)
  const stamp = a.fanart?.version ? `?v=${a.fanart.version}` : ''
  const [background, setBackground] = useState<'fanart' | 'plex' | 'collage' | null>(() => heroPicture(a))
  // The collage's order: kept in this browser, so it's the same picture until it's shuffled.
  const seedKey = `hero-collage:${libraryId}:${a.item_key}`
  const [seed, setSeed] = useState(() => Number(localStorage.getItem(seedKey)) || 1)
  const covers = useMemo(() => (background === 'collage' ? collageOf(heroCovers(a), seed) : []), [background, a, seed])
  const [logo, setLogo] = useState(a.fanart ? a.fanart.logo : true)
  const [shown, setShown] = useState(false)
  // Its size: the usual one, half as tall again, or the whole picture (as far as the picture
  // allows), starting at the one last chosen; the button at its top right goes to the next.
  // (The size chosen with the button is remembered, on the account: artist pages start there.)
  const playerSettings = usePlayerSettings()
  const savePreferences = useSetPreferences()
  const start = playerSettings.artist_hero
  const owner = useActiveLibrary().active?.is_owner === true
  // (An element in state: it's there only once there's a picture.)
  const [box, setBox] = useState<HTMLDivElement | null>(null)
  const [natural, setNatural] = useState<{ w: number; h: number } | null>(null)
  // The page's width, and where this is in it: the picture reaches out to its sides and its top.
  const [room, setRoom] = useState({ width: 0, left: 0, top: 0, window: window.innerWidth })
  useLayoutEffect(() => {
    const page = box?.closest('main')
    if (!box || !page) return
    const measure = () => {
      // (By offsets, which leave out the page's own movement as it comes in.)
      let [left, top] = [-page.offsetLeft, -page.offsetTop]
      for (let at: HTMLElement | null = box; at && at !== page.offsetParent; at = at.offsetParent as HTMLElement | null) {
        left += at.offsetLeft
        top += at.offsetTop
      }
      setRoom({ width: page.clientWidth, left, top, window: window.innerWidth })
    }
    measure()
    if (typeof ResizeObserver === 'undefined') return
    const seen = new ResizeObserver(measure)
    seen.observe(page)
    seen.observe(box)
    return () => seen.disconnect()
  }, [box])
  const base = heroBase(room.window)
  const steps = natural && room.width ? heroSteps(room.width, base, natural) : [base]
  const [chosen, setChosen] = useState<number | null>(null)
  const at = Math.min(chosen ?? heroStart(steps, start), steps.length - 1)
  const next = (at + 1) % steps.length
  const sizing = steps.length > 1 ? (next === 0 ? 'collapse' : next === steps.length - 1 ? 'whole' : 'larger') : null
  // Not asked about yet (fanart.tv): ask now, for next time (and show it, if there's no other).
  useEffect(() => {
    if (a.fanart !== null && a.fanart !== undefined) return
    const probe = new Image()
    probe.onload = () => setBackground((b) => b ?? 'fanart')
    probe.src = `${fanart}/background`
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])
  const src = background === 'fanart' ? `${fanart}/background${stamp}` : background === 'plex' ? imageUrl(libraryId, a.art, 1600) : null
  if (!src && covers.length === 0) return null
  const round = 'flex items-center justify-center rounded-full shadow-lg transition-transform hover:scale-105'
  const height = steps[at]
  const menu = menuProps({ kind: 'artist', libraryId, key: a.item_key, title: a.title })
  return (
    <div
      ref={setBox}
      {...menu}
      className={`relative mb-6.5 ${chosen !== null ? 'transition-[height] duration-350 ease-[cubic-bezier(0.2,0.8,0.2,1)] motion-reduce:transition-none' : ''}`}
      style={{ ...menu.style, height: Math.max(height - room.top, 128) }}
    >
      <div
        aria-hidden
        data-testid="hero-picture"
        className="pointer-events-none absolute -z-[4] overflow-hidden"
        // (2 px more: the closed panels' own edges, beside the page.)
        style={{ left: -room.left, top: -room.top, width: room.width ? room.width + 2 : '100%', height: height + HERO_REACH }}
      >
        {!src && (
          <div
            data-testid="hero-collage"
            className="absolute inset-x-0 top-0 grid grid-cols-[repeat(auto-fill,minmax(6.5rem,1fr))] content-center overflow-hidden"
            style={{ height, ...heroFoot }}
          >
            {covers.map((cover, at) => (
              <img
                key={`${at}:${cover}`}
                src={imageUrl(libraryId, cover, 256) ?? undefined}
                alt=""
                loading="lazy"
                decoding="async"
                className="aspect-square w-full bg-surface-2 object-cover"
              />
            ))}
          </div>
        )}
        {src && (
          <HeroPhoto
            key={src}
            src={src}
            height={height}
            // (The part the owner chose to show; a taller header grows from it both ways.)
            position={
              natural && room.width && a.fanart?.spot != null
                ? `50% ${heroPosition((room.width * natural.h) / natural.w, height, a.fanart.spot)}%`
                : `50% ${HERO_PART}%`
            }
            shown={shown}
            moving={chosen !== null}
            onLoad={(size) => {
              setShown(true)
              if (size.w && size.h) setNatural(size)
            }}
            onError={() => setBackground(background === 'plex' && a.fanart?.background !== false ? 'fanart' : null)}
          />
        )}
        {/* (Below the picture the page's own colour, more and more of it; and a little shade at the
            very top.) */}
        <div
          className="absolute inset-0"
          style={{
            background: `linear-gradient(to bottom, transparent ${height - 45}px, color-mix(in srgb, var(--color-bg) 10%, transparent) ${height + 60}px, var(--color-bg))`,
          }}
        />
        <div className="absolute inset-x-0 top-0 h-35 bg-gradient-to-b from-black/10 to-transparent" />
      </div>
      {!src && (
        <Tooltip content="Shuffle the picture" className={`absolute -top-12 ${owner ? 'right-11' : 'right-0'}`}>
          <button
            type="button"
            aria-label="Shuffle the picture"
            onClick={() => {
              const next = Math.floor(Math.random() * 2 ** 31) + 1
              localStorage.setItem(seedKey, String(next))
              setSeed(next)
            }}
            className="flex size-9 items-center justify-center rounded-full bg-black/35 text-white shadow-lg backdrop-blur transition-transform hover:scale-105"
          >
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
              <rect x="3" y="3" width="18" height="18" rx="3" />
              <path d="M8 8h.01M16 8h.01M12 12h.01M8 16h.01M16 16h.01" />
            </svg>
          </button>
        </Tooltip>
      )}
      {owner && (
        <span className={`absolute -top-12 ${sizing ? 'right-11' : 'right-0'}`}>
          <ArtistHeaderButton
            libraryId={libraryId}
            artist={a.item_key}
            title={a.title}
            libraryPicture={a.art ? imageUrl(libraryId, a.art, 1600) : null}
            className="flex size-9 items-center justify-center rounded-full bg-black/35 text-white shadow-lg backdrop-blur transition-transform hover:scale-105"
          />
        </span>
      )}
      {sizing && (
        <Tooltip content={HERO_SIZING[sizing].label} className="absolute -top-12 right-0">
          <button
            type="button"
            aria-label={HERO_SIZING[sizing].label}
            onClick={() => {
              setChosen(next)
              const size = heroSizeOf(steps, next)
              if (size !== start) savePreferences.mutate({ player: { ...playerSettings, artist_hero: size } })
            }}
            className="flex size-9 items-center justify-center rounded-full bg-black/35 text-white shadow-lg backdrop-blur transition-transform hover:scale-105"
          >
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
              <path d={HERO_SIZING[sizing].icon} />
            </svg>
          </button>
        </Tooltip>
      )}
      {/* (A container, so the logo's share of the width is of all of it, not of its own box.) */}
      <div className="absolute inset-x-0 bottom-0 flex items-end justify-between gap-4 [container-type:inline-size]">
        <div className="relative isolate flex min-w-0">
          <span aria-hidden className={HERO_SHADE} />
          {logo ? (
            <TrimmedLogo
              src={`${fanart}/logo${stamp}`}
              alt={a.title}
              onError={() => setLogo(false)}
              className="min-w-0 object-contain object-left-bottom drop-shadow-[0_2px_8px_rgba(0,0,0,.5)]"
              maxWidth="60cqw"
              // (As big as the person set in Settings → Play → Layout.)
              maxHeight={HERO_LOGO[playerSettings.artist_logo ?? 'standard']}
            />
          ) : (
            // (Room above and below, taken back by the margins: truncate hides what's outside the
            // line, and in many of the fonts people can choose a g's tail or an Å's ring is.)
            <span className="-my-[0.3em] min-w-0 truncate py-[0.3em] font-display text-4xl font-bold text-white drop-shadow-[0_2px_8px_rgba(0,0,0,.5)]">
              {a.title}
            </span>
          )}
        </div>
        <div className="relative isolate flex shrink-0 items-center gap-2">
          <span aria-hidden className={HERO_SHADE} />
          <Tooltip content="Shuffle">
            <button
              type="button"
              aria-label={`Shuffle ${a.title}`}
              onClick={() => void startPlaying(libraryId, { kind: 'artist', key: a.item_key, shuffle: true }, a.title)}
              className={`${round} size-11 bg-black/35 text-white backdrop-blur`}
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
          <Tooltip content="Play">
            <button
              type="button"
              aria-label={`Play ${a.title}`}
              onClick={() => void startPlaying(libraryId, { kind: 'artist', key: a.item_key }, a.title)}
              className={`${round} size-14 bg-accent text-on-accent`}
            >
              <svg viewBox="0 0 12 12" className="ml-0.5 size-5" aria-hidden>
                <path d="M3 1.5v9l7.5-4.5z" fill="currentColor" />
              </svg>
            </button>
          </Tooltip>
        </div>
      </div>
    </div>
  )
}
