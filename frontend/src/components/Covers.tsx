import { useState } from 'react'
import { Link } from 'react-router'
import { errorMessage, type Schemas } from '../api/client'
import { useArtistCovers, useChooseOriginal, useCoverOriginals, useMarkCover } from '../api/library'
import { formatCount } from '../format'
import { SongVersions } from './SongVersions'
import { Tooltip } from './Tooltip'
import { Dialog } from './Dialog'
import { Artwork } from './library'
import { Badge, Button, Card, Notice, Spinner } from './ui'
import { menuProps } from '../player/quickMenu'

type Cover = Schemas['CoverOf']

const SITES: Record<string, string> = { secondhandsongs: 'SecondHandSongs', musicbrainz: 'MusicBrainz' }

/** A song in the library: its album, or every release of it when there's more than one. */
function SongLink({
  libraryId,
  title,
  ratingKey,
  albumKey,
  versions,
}: {
  libraryId: number
  title: string
  ratingKey: number | null | undefined
  albumKey: number | null | undefined
  versions: number
}) {
  const [open, setOpen] = useState(false)
  if (ratingKey && versions > 1)
    return (
      <>
        <button type="button" onClick={() => setOpen(true)} className="hover:text-text hover:underline" title="Every version of this track">
          {title}
        </button>
        {open && <SongVersions libraryId={libraryId} ratingKey={ratingKey} title={title} onClose={() => setOpen(false)} />}
      </>
    )
  if (albumKey)
    return (
      <Link
        to={`/library/albums/${albumKey}`}
        className="hover:text-text hover:underline"
        {...(ratingKey ? menuProps({ kind: 'song', libraryId, key: ratingKey, title, albumKey }) : {})}
      >
        {title}
      </Link>
    )
  return <>{title}</>
}

/** An artist's page when they're in the library. */
function ArtistLink({ libraryId, name, ratingKey }: { libraryId: number; name: string; ratingKey: number | null | undefined }) {
  return ratingKey ? (
    <Link
      to={`/library/artists/${ratingKey}`}
      className="hover:text-text hover:underline"
      {...menuProps({ kind: 'artist', libraryId, key: ratingKey, title: name })}
    >
      {name}
    </Link>
  ) : (
    <>{name}</>
  )
}

/** The cover itself on the site that said it's one. */
function SourceLink({ url, source }: { url: string | null | undefined; source: string }) {
  if (!url) return null
  const label = `This cover on ${SITES[source] ?? source}`
  return (
    <Tooltip content={label} className="shrink-0">
      <a
        href={url}
        target="_blank"
        rel="noreferrer"
        aria-label={label}
        data-no-out
        className="block rounded p-0.5 text-muted hover:text-text"
      >
        <svg
          viewBox="0 0 24 24"
          className="size-3.5"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden
        >
          <path d="M14 4h6v6" />
          <path d="M20 4l-9 9" />
          <path d="M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5" />
        </svg>
      </a>
    </Tooltip>
  )
}

/** "Cover of Nine Inch Nails · Hurt", artist first: the artist's page and the song (its album,
 * or its versions) when they're in the library, and an icon to the cover on its source. With
 * no original artist (MusicBrainz doesn't name one), the song's title opens the library's
 * songs of that title, to choose the original from. */
export function CoverOf({ libraryId, trackKey, cover }: { libraryId: number; trackKey: number; cover: Cover }) {
  const [choosing, setChoosing] = useState(false)
  return (
    <span className="flex min-w-0 items-center gap-1 text-xs text-muted">
      <span className="truncate">
        Cover of {cover.artist && <ArtistLink libraryId={libraryId} name={cover.artist} ratingKey={cover.artist_rating_key} />}
        {cover.artist && cover.title && ' · '}
        {cover.title &&
          (cover.artist ? (
            <SongLink
              libraryId={libraryId}
              title={cover.title}
              ratingKey={cover.original_rating_key}
              albumKey={cover.original_album_rating_key}
              versions={cover.original_versions ?? 0}
            />
          ) : (
            <button
              type="button"
              onClick={() => setChoosing(true)}
              className="hover:text-text hover:underline"
              title="Tracks with this title in the library"
            >
              {cover.title}
            </button>
          ))}
      </span>
      <SourceLink url={cover.cover_url ?? cover.url} source={cover.source} />
      {choosing && <CoverDialog libraryId={libraryId} trackKey={trackKey} onClose={() => setChoosing(false)} />}
    </span>
  )
}

const SAID: Record<string, string> = {
  cover: 'Cover songs say it’s a cover.',
  original: 'Cover songs say it isn’t a cover.',
  unknown: 'Cover songs don’t know whether it’s a cover.',
}

/** The library's songs with a cover's song title, by other artists: each links to its album,
 * and admins can mark the one it's a cover of (for everyone). Admins get it for any track
 * (the track's menu: Mark as a cover…): a cover of one of them, a cover all the same, not a
 * cover, or what they said forgotten (Cover songs look it up again). */
export function CoverDialog({ libraryId, trackKey, onClose }: { libraryId: number; trackKey: number; onClose: () => void }) {
  const found = useCoverOriginals(libraryId, trackKey)
  const choose = useChooseOriginal(libraryId, trackKey)
  const mark = useMarkCover(libraryId, trackKey)
  const title = found.data?.title ?? ''
  const songs = found.data?.songs ?? []
  const chosen = songs.some((s) => s.original)
  const admin = Boolean(found.data?.can_choose)
  const status = found.data?.status ?? 'cover'
  const marking = admin && status !== 'cover'
  const busy = (what: 'cover' | 'not' | 'forget') => mark.isPending && mark.variables === what
  return (
    <Dialog
      title={marking ? 'Mark as a cover' : title ? `Tracks called “${title}”` : 'Tracks with this title'}
      subtitle={
        marking
          ? `“${title}”: choose the track it’s a cover of, by another artist. It’s for everyone, and Cover songs leave it be.`
          : admin
            ? 'In the library, by other artists: choose the one this is a cover of.'
            : 'In the library, by other artists.'
      }
      onClose={onClose}
    >
      {found.isPending ? (
        <Spinner />
      ) : found.isError ? (
        <Notice tone="error">{errorMessage(found.error)}</Notice>
      ) : (
        <div className="space-y-3">
          {songs.length === 0 ? (
            <p className="text-sm text-muted">No other artist’s track with this title in the library.</p>
          ) : (
            <ul className="divide-y divide-border" aria-label="Tracks with this title">
              {songs.map((s) => (
                <li key={s.rating_key} className="flex items-center gap-3 py-2 text-sm">
                  <Artwork
                    libraryId={libraryId}
                    path={s.album_thumb}
                    title={s.album_title ?? s.title}
                    size={96}
                    className="size-10 shrink-0 rounded"
                  />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate">
                      {s.artist && (
                        <>
                          <ArtistLink libraryId={libraryId} name={s.artist} ratingKey={s.artist_rating_key} />
                          {' · '}
                        </>
                      )}
                      {s.title}
                    </span>
                    {s.album_rating_key && (
                      <Link
                        to={`/library/albums/${s.album_rating_key}`}
                        className="block truncate text-xs text-muted hover:text-text hover:underline"
                        {...menuProps({
                          kind: 'album',
                          libraryId,
                          key: s.album_rating_key,
                          title: s.album_title ?? 'Album',
                          artist: s.artist,
                          artistKey: s.artist_rating_key,
                          thumb: s.album_thumb,
                        })}
                      >
                        {[s.album_title, s.year].filter(Boolean).join(' · ')}
                      </Link>
                    )}
                  </span>
                  {s.original ? (
                    <Badge tone="accent" className="shrink-0">
                      The original
                    </Badge>
                  ) : (
                    admin && (
                      <Button
                        size="xs"
                        variant="ghost"
                        busy={choose.isPending && choose.variables === s.rating_key}
                        onClick={() => choose.mutate(s.rating_key)}
                      >
                        This is the original
                      </Button>
                    )
                  )}
                </li>
              ))}
            </ul>
          )}
          {admin && (
            <div className="space-y-2 border-t border-border pt-3">
              <p className="text-xs text-muted">{found.data.by_hand ? 'Marked by hand.' : SAID[status]}</p>
              <div className="flex flex-wrap gap-2">
                {status === 'cover' && chosen && (
                  <Button
                    size="xs"
                    variant="ghost"
                    busy={choose.isPending && choose.variables === null}
                    onClick={() => choose.mutate(null)}
                  >
                    None of these
                  </Button>
                )}
                {status !== 'cover' && (
                  <Button size="xs" variant="ghost" busy={busy('cover')} onClick={() => mark.mutate('cover')}>
                    A cover, of none of these
                  </Button>
                )}
                {!(status === 'original' && found.data.by_hand) && (
                  <Button size="xs" variant="ghost" busy={busy('not')} onClick={() => mark.mutate('not')}>
                    Not a cover
                  </Button>
                )}
                {found.data.by_hand && (
                  <Button size="xs" variant="ghost" busy={busy('forget')} onClick={() => mark.mutate('forget')}>
                    Forget it: let Cover songs say
                  </Button>
                )}
              </div>
            </div>
          )}
          {(choose.isError || mark.isError) && <Notice tone="error">{errorMessage(choose.error ?? mark.error)}</Notice>}
        </div>
      )}
    </Dialog>
  )
}

const SHOWN = 8

/** On an artist's page: the covers they recorded, and their songs others covered, as Cover
 * songs found them in the library. Nothing when there are none. */
export function ArtistCovers({ libraryId, artistKey }: { libraryId: number; artistKey: number }) {
  const found = useArtistCovers(libraryId, artistKey)
  const [all, setAll] = useState(false)
  const covers = found.data?.covers ?? []
  const covered = found.data?.covered ?? []
  if (covers.length === 0 && covered.length === 0) return null
  const year = (y: number | null | undefined) => (y ? <span className="text-xs text-muted"> · {y}</span> : null)
  // On Various Artists' page (or a song credited to a guest) they aren't all "theirs".
  const title = covers.some((c) => c.artist) ? 'Covers' : 'Their covers'
  const more = covers.length > SHOWN || covered.length > SHOWN
  return (
    <Card title="Covers">
      <div className="space-y-4 text-sm">
        {covers.length > 0 && (
          <section>
            <h3 className="mb-1.5 text-xs font-semibold uppercase tracking-wider text-muted">
              {title} ({formatCount(covers.length)})
            </h3>
            <ul className="space-y-1.5" aria-label={title}>
              {(all ? covers : covers.slice(0, SHOWN)).map((c) => (
                <li key={c.rating_key} className="min-w-0">
                  <span className="block truncate">
                    {c.artist && (
                      <>
                        <ArtistLink libraryId={libraryId} name={c.artist} ratingKey={c.artist_rating_key} />
                        {' · '}
                      </>
                    )}
                    <SongLink libraryId={libraryId} title={c.title} ratingKey={c.rating_key} albumKey={c.album_rating_key} versions={1} />
                    {year(c.year)}
                  </span>
                  <CoverOf libraryId={libraryId} trackKey={c.rating_key} cover={c.cover_of} />
                </li>
              ))}
            </ul>
          </section>
        )}
        {covered.length > 0 && (
          <section>
            <h3 className="mb-1.5 text-xs font-semibold uppercase tracking-wider text-muted">
              Covered by others ({formatCount(covered.length)})
            </h3>
            <ul className="space-y-1.5" aria-label="Covered by others">
              {(all ? covered : covered.slice(0, SHOWN)).map((c) => (
                <li key={c.rating_key} className="min-w-0">
                  <span className="flex min-w-0 items-center gap-1">
                    <span className="truncate">
                      {c.artist && (
                        <>
                          <ArtistLink libraryId={libraryId} name={c.artist} ratingKey={c.artist_rating_key} />
                          {' · '}
                        </>
                      )}
                      <SongLink libraryId={libraryId} title={c.title} ratingKey={c.rating_key} albumKey={c.album_rating_key} versions={1} />
                      {year(c.year)}
                    </span>
                    <SourceLink url={c.cover_url} source={c.source} />
                  </span>
                  {c.original_title && (
                    <span className="block truncate text-xs text-muted">
                      Their version:{' '}
                      <SongLink
                        libraryId={libraryId}
                        title={c.original_title}
                        ratingKey={c.original_rating_key}
                        albumKey={c.original_album_rating_key}
                        versions={c.original_versions ?? 0}
                      />
                    </span>
                  )}
                </li>
              ))}
            </ul>
          </section>
        )}
        {more && (
          <button type="button" onClick={() => setAll((a) => !a)} className="text-xs text-accent hover:underline">
            {all ? 'Show fewer' : 'Show all'}
          </button>
        )}
      </div>
    </Card>
  )
}
