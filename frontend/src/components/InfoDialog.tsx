import { ArtistNames } from './ArtistNames'
import { AlbumArtistButtons } from './AlbumArtists'
import { useState } from 'react'
import { useNavigate } from 'react-router'
import type { Schemas } from '../api/client'
import { imageUrl, useActiveLibrary, useAlbum } from '../api/library'
import { labelInset, mainColour, NO_COLOUR, recordInches, rgb, vinylLook, vinylOf, type Rgb } from '../albumArt'
import { albumBy, formatCount, formatCountInText, formatDate } from '../format'
import { useConfirm } from './Confirm'
import { Dialog } from './Dialog'
import { InfoAbout } from './InfoAbout'
import { InfoTags } from './InfoTags'
import { Stars } from './library'
import { infoRoundIcon as roundIcon, infoTab as tabClass, pillClass } from './looks'
import { Tooltip } from './Tooltip'
import { Notice, Spinner } from './ui'

type Album = Schemas['AlbumDetail']

/** What the panel is opened on: an album, or one of its tracks. */
export type InfoOf = { libraryId: number; albumKey: number; trackKey: number | null }

/**
 * Info… in a track's or an album's menu: what the liner notes would say, and the sound
 * analysis (Info), and the files' tags to edit, checked against MusicBrainz (Tags: the
 * server's owner). Wide, the sleeve is beside it with its record slid out; a track in the
 * album's list opens that track, and the album's name or sleeve the album. One size whichever
 * tab is open; the page's content is blurred behind it. Tags not saved yet are asked about
 * before they'd be lost (closing, or opening another track or the album); Save closes it.
 */
export function InfoDialog({ of, onClose }: { of: InfoOf; onClose: () => void }) {
  const { libraryId, albumKey } = of
  const [trackKey, setTrackKey] = useState(of.trackKey)
  const [trail, setTrail] = useState<(number | null)[]>([])
  const [tab, setTab] = useState<'info' | 'tags'>('info')
  // (Once opened, the Tags tab stays as it was behind the Info tab: what was checked and changed.)
  const [tagsOpened, setTagsOpened] = useState(false)
  const album = useAlbum(libraryId, albumKey)
  const owner = useActiveLibrary().active?.is_owner === true
  const navigate = useNavigate()
  // (Changes on the Tags tab not saved yet.)
  const [unsaved, setUnsaved] = useState(0)
  const [ask, asking] = useConfirm()
  const guard = (then: () => void) =>
    unsaved
      ? ask({
          title: 'Leave without saving?',
          body: `You have ${formatCountInText(unsaved)} unsaved ${unsaved === 1 ? 'change' : 'changes'} to the tags. Leaving drops ${unsaved === 1 ? 'it' : 'them'}.`,
          yes: 'Leave without saving',
          no: 'Keep editing',
          danger: true,
          then,
        })
      : then()
  const close = () => guard(onClose)
  const a = album.data
  const track = a?.tracks.find((t) => t.item_key === trackKey) ?? null
  const name = track?.title ?? a?.title ?? 'Info'

  const go = (next: number | null) => {
    if (next === trackKey) return
    guard(() => {
      setTrail((t) => [...t, trackKey])
      setTrackKey(next)
    })
  }
  const back = () =>
    guard(() => {
      setTrackKey(trail.at(-1) ?? null)
      setTrail((t) => t.slice(0, -1))
    })
  const before = trail.length ? trail.at(-1) : undefined
  const backTo = before === undefined ? null : before === null ? a?.title : a?.tracks.find((t) => t.item_key === before)?.title
  const toArtist = a?.artist_item_key
    ? (itemKey?: number) =>
        guard(() => {
          onClose()
          void navigate(`/library/artists/${itemKey ?? a.artist_item_key}`)
        })
    : undefined
  const openAlbum = track ? () => go(null) : undefined

  return (
    <Dialog
      bare
      blurPage
      title={track ? `Track info: ${name}` : `Album info: ${name}`}
      onClose={close}
      panelClassName="relative h-[min(820px,92dvh)] w-full max-w-[1040px] overflow-hidden"
    >
      <div className="absolute right-3 top-3 z-10 flex gap-0.5">
        {backTo && (
          <Tooltip content={`Back to ${backTo}`}>
            <button type="button" aria-label={`Back to ${backTo}`} onClick={back} className={roundIcon}>
              <svg
                viewBox="0 0 24 24"
                className="size-[18px]"
                fill="none"
                stroke="currentColor"
                strokeWidth={2}
                strokeLinecap="round"
                strokeLinejoin="round"
                aria-hidden
              >
                <path d="M15 5l-7 7 7 7" />
              </svg>
            </button>
          </Tooltip>
        )}
        <button type="button" autoFocus aria-label="Close" onClick={close} className={roundIcon}>
          <svg
            viewBox="0 0 24 24"
            className="size-[18px]"
            fill="none"
            stroke="currentColor"
            strokeWidth={2}
            strokeLinecap="round"
            aria-hidden
          >
            <path d="M6 6l12 12M18 6L6 18" />
          </svg>
        </button>
      </div>
      {album.isPending ? (
        <div className="flex flex-1 items-center justify-center">
          <Spinner large />
        </div>
      ) : album.isError || !a ? (
        <div className="p-6">
          <Notice tone="error">This album can’t be found.</Notice>
        </div>
      ) : (
        <div className="flex min-h-0 flex-1">
          <aside className="relative hidden w-[360px] shrink-0 flex-col gap-4 overflow-hidden border-r border-border bg-[radial-gradient(120%_80%_at_30%_0%,var(--color-surface-2),var(--color-surface)_70%)] pb-6 pl-7 pt-7 lg:flex">
            <Sleeve libraryId={libraryId} album={a} onOpen={openAlbum} />
            <div className="grid grid-cols-1 gap-2.5 pr-7 text-sm">
              <div>
                <h2 className="font-display text-xl font-semibold leading-tight">{name}</h2>
                <Byline album={a} track={track} onArtist={toArtist} onAlbum={openAlbum} />
              </div>
              <Facts album={a} track={track} />
            </div>
          </aside>
          <div className="flex min-w-0 flex-1 flex-col">
            <div className="flex items-center gap-3.5 px-6 pr-24 pt-5 lg:hidden">
              <MiniSleeve libraryId={libraryId} album={a} onOpen={openAlbum} />
              <div className="min-w-0">
                <h2 className="truncate font-display text-xl font-semibold leading-tight">{name}</h2>
                <Byline album={a} track={track} onArtist={toArtist} onAlbum={openAlbum} />
              </div>
            </div>
            <div role="tablist" aria-label="Info and tags" className="flex gap-6 border-b border-border px-6 pr-24 pt-3 lg:pt-4">
              <button
                type="button"
                role="tab"
                aria-selected={tab === 'info'}
                onClick={() => setTab('info')}
                className={tabClass(tab === 'info')}
              >
                Info
              </button>
              {owner ? (
                <button
                  type="button"
                  role="tab"
                  aria-selected={tab === 'tags'}
                  onClick={() => {
                    setTab('tags')
                    setTagsOpened(true)
                  }}
                  className={tabClass(tab === 'tags')}
                >
                  Tags
                </button>
              ) : (
                <Tooltip content="Only the server’s owner can change the files’ tags.">
                  <button type="button" role="tab" aria-selected={false} aria-disabled className={tabClass(false)}>
                    Tags
                  </button>
                </Tooltip>
              )}
            </div>
            {tab === 'info' && (
              <InfoAbout libraryId={libraryId} album={a} track={track} onTrack={go} onAlbum={openAlbum} onArtist={toArtist} />
            )}
            {owner && tagsOpened && (
              <div className={tab === 'tags' ? 'flex min-h-0 flex-1 flex-col' : 'hidden'}>
                <InfoTags
                  key={trackKey ?? 'album'}
                  libraryId={libraryId}
                  album={a}
                  track={track}
                  onUnsaved={setUnsaved}
                  onSaved={onClose}
                />
              </div>
            )}
          </div>
        </div>
      )}
      {asking}
    </Dialog>
  )
}

/** "The Lantern Choir · Harbour Lights": the artist and (for a track) its album, to open. */
function Byline({
  album,
  track,
  onArtist,
  onAlbum,
}: {
  album: Album
  track: Album['tracks'][number] | null
  onArtist?: (itemKey?: number) => void
  onAlbum?: () => void
}) {
  const artist = track?.original_title ?? albumBy(album)
  const link = 'rounded-sm underline decoration-border underline-offset-2 hover:decoration-accent'
  return (
    <p className="truncate text-sm text-muted">
      {artist &&
        (onArtist && !track?.original_title ? (
          <AlbumArtistButtons album={album} onArtist={onArtist} className={link} />
        ) : (
          <ArtistNames libraryId={null} name={artist} parts={track?.artist_parts} onOpen={onArtist} className={link} />
        ))}
      {artist && ' · '}
      {track && onAlbum ? (
        <button type="button" onClick={onAlbum} className={link}>
          {album.title}
        </button>
      ) : (
        album.year
      )}
    </p>
  )
}

/** The rating, the scrobbles and the genres, under the sleeve. */
function Facts({ album, track }: { album: Album; track: Album['tracks'][number] | null }) {
  const listens = track ? track.listens : album.your_listens.listens
  const last = track ? null : album.your_listens.last_at
  // (Each once: a genre can be a style too.)
  const genres = album.tags
    .filter((t) => t.kind === 'genre' || t.kind === 'style')
    .filter((t, i, all) => all.findIndex((o) => o.name.toLowerCase() === t.name.toLowerCase()) === i)
    .slice(0, 4)
  return (
    <>
      <Stars rating={track ? track.user_rating : album.user_rating} />
      {listens > 0 && (
        <p className="text-muted">
          {formatCount(listens)} {listens === 1 ? 'scrobble' : 'scrobbles'}
          {last ? ` · last on ${formatDate(last)}` : ''}
        </p>
      )}
      {genres.length > 0 && (
        <p className="flex flex-wrap gap-1.5">
          {genres.map((g) => (
            <span key={g.id} className={pillClass('accent')}>
              {g.name}
            </span>
          ))}
        </p>
      )}
    </>
  )
}

/** The album's sleeve, with its record (as it's pressed) sliding out from behind it. */
function Sleeve({ libraryId, album, onOpen }: { libraryId: number; album: Album; onOpen?: () => void }) {
  const [colour, setColour] = useState<Rgb | null>(null)
  const src = imageUrl(libraryId, album.thumb, 512)
  const pressed = vinylOf(album.item_key, album.title, album.year)
  const record = (
    <span className="relative block size-[220px]">
      <span aria-hidden className="info-lp">
        <span style={{ background: vinylLook(album.item_key, pressed.coloured, pressed.kind) }} className="block">
          <span
            className="flow-label block"
            style={{ background: rgb(colour ?? NO_COLOUR), inset: `${labelInset(recordInches(album.release_type))}%` }}
          >
            <span className="absolute inset-[44%] rounded-full bg-black/85" />
          </span>
        </span>
      </span>
      <span className="absolute inset-0 overflow-hidden rounded-[3px] bg-surface-2 shadow-[0_12px_28px_rgb(0_0_0/0.5)]">
        {src && <img src={src} alt="" className="size-full object-cover" onLoad={(e) => setColour(mainColour(e.currentTarget))} />}
      </span>
    </span>
  )
  if (!onOpen) return record
  return (
    <Tooltip content="Open the album" className="self-start">
      <button type="button" aria-label={`Open the album ${album.title}`} onClick={onOpen} className="rounded-[3px]">
        {record}
      </button>
    </Tooltip>
  )
}

/** Narrow: a small sleeve in the header. */
function MiniSleeve({ libraryId, album, onOpen }: { libraryId: number; album: Album; onOpen?: () => void }) {
  const src = imageUrl(libraryId, album.thumb, 128)
  const sleeve = src ? (
    <img src={src} alt="" className="size-16 shrink-0 rounded object-cover shadow-md" />
  ) : (
    <span aria-hidden className="block size-16 shrink-0 rounded bg-surface-2" />
  )
  if (!onOpen) return sleeve
  return (
    <Tooltip content="Open the album">
      <button type="button" aria-label={`Open the album ${album.title}`} onClick={onOpen} className="shrink-0 rounded">
        {sleeve}
      </button>
    </Tooltip>
  )
}
