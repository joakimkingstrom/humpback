import { useIsMutating, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState, type ComponentProps } from 'react'
import { useNavigate } from 'react-router'
import { imageUrl, useAlbum, useArtist, useArtistMembers, useLibrarySearch } from '../api/library'
import { formatCount } from '../format'
import { Stars } from './library'
import { fetchLyrics, searchLyrics, type Lyrics, type QueueItem } from '../api/player'
import { errorMessage } from '../api/client'
import { Tooltip } from './Tooltip'
import { Button } from './ui'
import { countryName } from '../places'
import { FlagBackdrop } from './Flag'
import { current, usePlayer, type PlayerState } from '../player/engine'
import { seek } from '../player/playingOn'
import { closeNowPlaying } from '../player/nowPlaying'
import { menuProps } from '../player/quickMenu'
import { OutsideArtist } from './QuickMenu'
import { pillClass } from './looks'
import { TrackSound } from './TrackSound'
import { AboutCredit } from './AboutCredit'
import { SourceRatings } from './SourceRatings'
import { aboutText } from '../aboutText'
import { heroPosition } from './heroSize'

/** About (the artist, the album) and the lyrics following the song: in now playing's panel,
 * and in the panel beside the page. */

export function useLyrics(libraryId: number, itemKey: number, enabled = true) {
  return useQuery<Lyrics>({
    queryKey: ['player', libraryId, 'lyrics', itemKey],
    queryFn: () => fetchLyrics(libraryId, itemKey),
    enabled,
    staleTime: 60 * 60_000,
  })
}

/** The first name in a credit ("Chet Baker & Strings", "A feat. B": the first). */
const firstCredit = (name: string) => name.split(/\s+(?:feat\.?|ft\.|featuring|&|and|x|with)\s+|\s*[,;/]\s*/i)[0].trim()
const sameName = (a: string, b: string) => a.localeCompare(b, undefined, { sensitivity: 'base' }) === 0

/** The artist About is about: the track's own when it isn't its album's (a compilation's, a
 * Various Artists album's track: Chet Baker, not Various Artists), found in the library by name;
 * else, or when it's not in the library, the album's. */
function useAboutArtist(libraryId: number, item: QueueItem) {
  const albumArtist = useArtist(libraryId, item.artist_item_key ?? 0)
  const own = item.artist?.trim() ?? ''
  const other = Boolean(own && albumArtist.data && !sameName(albumArtist.data.title, own))
  const search = useLibrarySearch(other ? libraryId : null, other ? firstCredit(own) : '')
  const hits = search.data?.artists ?? []
  const found = other ? (hits.find((h) => sameName(h.title, own)) ?? hits.find((h) => sameName(h.title, firstCredit(own)))) : undefined
  // (Still looking: nothing yet, rather than the album's artist for a moment.)
  const key = found?.item_key ?? (other && search.isPending ? 0 : (item.artist_item_key ?? 0))
  const chosen = useArtist(libraryId, found ? found.item_key : 0)
  return { key, data: found ? chosen.data : key ? albumArtist.data : undefined }
}

export function About({ libraryId, item }: { libraryId: number; item: QueueItem }) {
  const artist = useAboutArtist(libraryId, item)
  const album = useAlbum(libraryId, item.album_item_key ?? 0)
  const members = useArtistMembers(libraryId, artist.key)
  const navigate = useNavigate()
  const go = (to: string) => {
    closeNowPlaying()
    navigate(to)
  }
  const a = artist.key ? artist.data : undefined
  const al = item.album_item_key ? album.data : undefined
  const band = members.data?.status === 'done' ? members.data.members : []
  // Formed: when the first of them joined (MusicBrainz).
  const formed = band
    .map((m) => Number(m.begin?.slice(0, 4)))
    .filter((y) => y > 0)
    .sort((x, y) => x - y)[0]
  const genres = (a?.tags ?? [])
    .filter((t) => t.kind === 'genre')
    .slice(0, 2)
    .map((t) => t.name)
  const facts: [string, string][] = [
    ...(formed ? [['Formed', String(formed)] as [string, string]] : []),
    ...(a?.country ? [['From', countryName(a.country)] as [string, string]] : []),
    ...(genres.length ? [[genres.length > 1 ? 'Genres' : 'Genre', genres.join(', ')] as [string, string]] : []),
  ]
  const picture = a ? imageUrl(libraryId, a.art ?? a.thumb, 900) : null
  return (
    <div className="relative space-y-6 text-sm leading-relaxed">
      {a && (
        <section className="relative">
          <ArtistHead
            key={a.item_key}
            libraryId={libraryId}
            artist={a}
            plex={picture}
            open={{
              'data-click': 'open',
              onClick: () => go(`/library/artists/${a.item_key}`),
              ...menuProps({ kind: 'artist', libraryId, key: a.item_key, title: a.title, thumb: a.thumb }),
            }}
          />
          {aboutText(a) ? (
            <>
              <p className="whitespace-pre-line text-muted">{aboutText(a)}</p>
              <AboutCredit item={a} className="mt-2" />
            </>
          ) : (
            <p className="text-muted">Nothing written about this artist yet.</p>
          )}
          {facts.length > 0 && (
            <dl className="mt-4 flex flex-wrap gap-x-6 gap-y-2">
              {facts.map(([k, v]) => (
                <div key={k}>
                  <dt className="text-[11px] font-semibold uppercase tracking-wider text-muted">{k}</dt>
                  <dd className="font-medium">{v}</dd>
                </div>
              ))}
            </dl>
          )}
        </section>
      )}
      {band.length > 0 && (
        <section className="relative">
          <h4 className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-muted">Members</h4>
          <ul className="space-y-1.5">
            {band.slice(0, 8).map((m) => (
              <li key={m.mbid} className={`flex items-center gap-2.5 ${m.current ? '' : 'opacity-60'}`}>
                <Initials name={m.name} />
                <span className="min-w-0 flex-1">
                  <span className="block truncate font-medium">{m.name}</span>
                  {m.instruments.length > 0 && (
                    <span className="block truncate text-xs text-muted">{m.instruments.slice(0, 3).join(', ')}</span>
                  )}
                </span>
                <span className="shrink-0 text-xs text-muted tabular-nums">
                  {m.begin?.slice(0, 4) ?? ''}–{m.end?.slice(0, 4) ?? ''}
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}
      {al && (
        <section className="relative">
          <h4 className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-muted">The album</h4>
          <p className="mb-1.5 flex flex-wrap items-center gap-x-1.5">
            <button
              type="button"
              data-click="open"
              onClick={() => go(`/library/albums/${al.item_key}`)}
              className="font-semibold hover:underline"
              {...menuProps({
                kind: 'album',
                libraryId,
                key: al.item_key,
                title: al.title,
                artist: al.artist_title,
                artistKey: al.artist_item_key,
                thumb: al.thumb,
              })}
            >
              {al.title}
            </button>
            {al.year && <span className="text-muted">· {al.year}</span>}
            {al.critic_rating !== null && al.critic_rating !== undefined && (
              <>
                <span className="text-muted">·</span>
                <Stars rating={al.critic_rating} />
              </>
            )}
            <SourceRatings ratings={al.ratings} dot />
          </p>
          {aboutText(al) ? (
            <>
              <p className="whitespace-pre-line text-muted">{aboutText(al)}</p>
              <AboutCredit item={al} className="mt-2" />
            </>
          ) : (
            <p className="text-muted">No review of this album.</p>
          )}
          <p className="mt-2 text-xs text-muted">
            {[
              al.summary ? 'The review from the album’s metadata' : null,
              `played ${formatCount(al.plays)} ${al.plays === 1 ? 'time' : 'times'} here`,
              al.user_rating ? 'your rating' : null,
            ]
              .filter(Boolean)
              .join(' · ')}
            {al.user_rating ? (
              <>
                {' '}
                <Stars rating={al.user_rating} className="align-middle" />
              </>
            ) : null}
          </p>
        </section>
      )}
      <TrackSound key={item.item_key} libraryId={libraryId} itemKey={item.item_key} />
      {a && a.similar.length > 0 && (
        <section className="relative">
          <h4 className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-muted">Similar</h4>
          <div className="flex flex-wrap gap-1.5">
            {a.similar.slice(0, 10).map((x) =>
              x.item_key ? (
                <button
                  key={x.name}
                  type="button"
                  data-click="open"
                  onClick={() => go(`/library/artists/${x.item_key}`)}
                  className={pillClass()}
                  {...menuProps({ kind: 'artist', libraryId, key: x.item_key, title: x.name })}
                >
                  {x.name}
                </button>
              ) : (
                <OutsideArtist key={x.name} libraryId={libraryId} name={x.name} className={pillClass('plain')} />
              ),
            )}
          </div>
        </section>
      )}
      {a && (
        <p className="relative text-xs text-muted">
          The bio from the library{band.length ? '; the members from MusicBrainz' : ''}; the picture from fanart.tv when the library has
          none.
        </p>
      )}
      {!a && !al && <p className="text-muted">Nothing to tell about this one.</p>}
      {/* Where they're from: its flag across the panel's foot, faded (as in the mockup). */}
      <FlagBackdrop code={a?.country} />
    </div>
  )
}

/** The artist's picture, as their page's header has it: the one the owner chose, else the
 * library's, else fanart.tv's background (nothing when there's none), shown at the spot the owner
 * chose. With their logo on it when there's one (and then not their name under the heading: the
 * logo says it, and opens their page as the name does), and the heading. */
function ArtistHead({
  libraryId,
  artist: a,
  plex,
  open,
}: {
  libraryId: number
  artist: {
    item_key: number
    title: string
    fanart?: { logo: boolean; version?: number; background?: boolean; background_chosen?: boolean; spot?: number | null } | null
  }
  plex: string | null
  open: ComponentProps<'button'> & { 'data-click': string }
}) {
  const fanart = `/api/libraries/${libraryId}/library/artists/${a.item_key}/fanart`
  // (In their addresses: it changes when the owner chooses another picture or logo, so that one shows.)
  const stamp = a.fanart?.version ? `?v=${a.fanart.version}` : ''
  const background = `${fanart}/background${stamp}`
  const chosen = Boolean(a.fanart?.background && a.fanart.background_chosen)
  const [src, setSrc] = useState<string | null>(chosen ? background : (plex ?? background))
  const [noLogo, setNoLogo] = useState(false)
  // The spot the owner chose, once the picture's shape is known.
  const [position, setPosition] = useState<string | undefined>(undefined)
  const logo = Boolean(src && a.fanart?.logo && !noLogo)
  return (
    <>
      {src && (
        <div className="relative -mx-5 -mt-1 mb-4 aspect-[16/9]">
          <img
            src={src}
            alt=""
            onError={() => setSrc(src === background ? (chosen ? plex : null) : chosen ? null : background)}
            onLoad={(e) => {
              const { naturalWidth: w, naturalHeight: h } = e.currentTarget
              if (w > 0 && a.fanart?.spot != null) setPosition(`50% ${heroPosition(h / w, 9 / 16, a.fanart.spot)}%`)
            }}
            style={position ? { objectPosition: position } : undefined}
            className="size-full object-cover object-[50%_30%] [mask-image:linear-gradient(black_60%,transparent)]"
          />
          {/* (At the picture's foot, where it fades: the shadow keeps it clear there.) */}
          {logo && (
            <button type="button" aria-label={a.title} {...open} className="absolute bottom-2 left-5 h-[24%] w-[55%]">
              <img
                src={`${fanart}/logo${stamp}`}
                alt=""
                onError={() => setNoLogo(true)}
                className="size-full object-contain object-left-bottom drop-shadow-[0_2px_8px_rgba(0,0,0,.5)]"
              />
            </button>
          )}
        </div>
      )}
      <p className={`text-[11px] font-semibold uppercase tracking-wider text-accent ${logo ? 'mb-2' : ''}`}>About the artist</p>
      {logo ? (
        <h3 className="sr-only">{a.title}</h3>
      ) : (
        <h3 className="mb-2 flex items-center gap-2 font-display text-2xl font-bold">
          <button type="button" {...open} className="text-left hover:underline">
            {a.title}
          </button>
        </h3>
      )}
    </>
  )
}

function Initials({ name }: { name: string }) {
  const letters = name
    .split(/\s+/)
    .map((w) => w[0])
    .join('')
    .slice(0, 2)
    .toUpperCase()
  const hue = [...name].reduce((h, c) => (h * 31 + c.charCodeAt(0)) % 360, 7)
  return (
    <span
      aria-hidden
      className="flex size-8 shrink-0 items-center justify-center rounded-full text-[11px] font-bold text-white"
      style={{ background: `hsl(${hue} 35% 38%)` }}
    >
      {letters}
    </span>
  )
}

/** No lyrics in the track's files: a button to look them up on LRCLIB. What's found shows
 * straight away, and stays with the track. */
function useSearchLyrics(libraryId: number, itemKey: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationKey: ['lyrics search', libraryId, itemKey],
    mutationFn: () => searchLyrics(libraryId, itemKey),
    onSuccess: (found) => qc.setQueryData(['player', libraryId, 'lyrics', itemKey], found),
  })
}

/** The track playing, with no lyrics: they're looked up on LRCLIB by themselves, when it's
 * worth asking (not asked about it yet, or not lately). Once a track in this tab; whatever
 * comes of it shows wherever its lyrics do. */
export function LookUpLyrics() {
  const player = usePlayer()
  const item = player.libraryId !== null ? current() : null
  const libraryId = player.libraryId ?? 0
  const itemKey = item?.item_key ?? 0
  const lyrics = useLyrics(libraryId, itemKey, item !== null)
  const { mutate } = useSearchLyrics(libraryId, itemKey)
  const asked = useRef(new Set<string>())
  const due = item !== null && lyrics.data?.look_up === true
  useEffect(() => {
    const key = `${libraryId}:${itemKey}`
    if (!due || asked.current.has(key)) return
    asked.current.add(key)
    mutate()
  }, [due, libraryId, itemKey, mutate])
  return null
}

function FindLyrics({ libraryId, itemKey }: { libraryId: number; itemKey: number }) {
  const search = useSearchLyrics(libraryId, itemKey)
  // (Looked up by itself as it plays: the button waits for that.)
  const looking = useIsMutating({ mutationKey: ['lyrics search', libraryId, itemKey] }) > 0
  if (search.isSuccess) return <p className="text-muted">LRCLIB has no lyrics for it either.</p>
  return (
    <div className="space-y-3">
      <p className="text-muted">{looking ? 'Searching LRCLIB for its lyrics…' : 'No lyrics found.'}</p>
      <Tooltip content="Looks for its lyrics on LRCLIB. What’s found stays with the track.">
        <Button busy={looking} onClick={() => search.mutate()}>
          {!looking && <SearchIcon />}
          Search for lyrics
        </Button>
      </Tooltip>
      {search.isError && <p className="text-sm text-danger">{errorMessage(search.error)}</p>}
    </div>
  )
}

function SearchIcon() {
  return (
    <svg viewBox="0 0 24 24" className="size-4" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" aria-hidden>
      <circle cx="11" cy="11" r="6.5" />
      <path d="M16 16l4.5 4.5" />
    </svg>
  )
}

/** The lyrics, following the song: the line being sung lit (and kept in view), its words lit
 * as they're sung when the file has them; a click on a line goes there. */
export function LyricsView({ libraryId, item, player }: { libraryId: number; item: QueueItem; player: PlayerState }) {
  const lyrics = useLyrics(libraryId, item.item_key)
  const box = useRef<HTMLOListElement>(null)
  const ms = player.position * 1000
  const lines = lyrics.data?.lines ?? []
  const timed = lyrics.data?.kind === 'word' || lyrics.data?.kind === 'synced'
  let now = -1
  if (timed) for (let i = 0; i < lines.length; i++) if ((lines[i].time_ms ?? 0) <= ms) now = i
  useEffect(() => {
    // The panel's list scrolls (not the page: scrollIntoView would shift the whole view).
    const el = box.current?.children[now] as HTMLElement | undefined
    const scroller = box.current?.parentElement
    if (now < 0 || !el || !scroller) return
    scroller.scrollTo?.({ top: el.offsetTop - scroller.clientHeight / 2 + el.offsetHeight / 2, behavior: 'smooth' })
  }, [now])
  if (lyrics.isPending) return <p className="text-muted">Searching for lyrics…</p>
  if (!lines.length)
    return lyrics.data?.instrumental ? (
      <p className="text-muted">
        {lyrics.data.credit ? `No lyrics: it’s instrumental. ${lyrics.data.credit}.` : 'No lyrics: LRCLIB lists it as instrumental.'}
      </p>
    ) : (
      <FindLyrics key={item.item_key} libraryId={libraryId} itemKey={item.item_key} />
    )
  return (
    <>
      <ol ref={box} className="space-y-3 py-[30vh] font-display text-xl font-bold leading-snug">
        {lines.map((line, i) => (
          <li key={i}>
            <button
              type="button"
              disabled={!timed}
              onClick={() => line.time_ms !== null && seek(line.time_ms / 1000)}
              className={`text-left transition-colors ${!timed ? 'cursor-default text-text' : i === now ? 'text-text' : i < now ? 'text-muted/70 hover:text-text' : 'text-muted hover:text-text'}`}
            >
              {line.words.length && i === now
                ? line.words.map((w, j) => (
                    <span key={j} className={w.time_ms <= ms ? 'text-accent' : ''}>
                      {w.text}{' '}
                    </span>
                  ))
                : line.text || '♪'}
            </button>
          </li>
        ))}
      </ol>
      {/* (Found by a plugin: who to thank, at the end, as the source asks.) */}
      {lyrics.data?.credit && <p className="-mt-[28vh] pb-6 text-sm text-muted">{lyrics.data.credit}</p>}
    </>
  )
}
