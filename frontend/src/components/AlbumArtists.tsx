import { Fragment } from 'react'
import { Link } from 'react-router'
import { menuProps } from '../player/quickMenu'
import { albumBy, type ByArtists } from '../format'

/** Who an album is by, each a link to their page: its artist, or everyone on a split release. */
export function AlbumArtists({ libraryId, album }: { libraryId: number; album: ByArtists }) {
  const by = album.artists?.length
    ? album.artists
    : album.artist_item_key
      ? [{ item_key: album.artist_item_key, title: album.artist_title ?? 'Artist' }]
      : null
  if (!by) return <>{albumBy(album)}</>
  return (
    <>
      {by.map((a, i) => (
        <Fragment key={a.item_key}>
          {i > 0 && ' / '}
          <Link
            to={`/library/artists/${a.item_key}`}
            className="hover:text-text hover:underline"
            {...menuProps({ kind: 'artist', libraryId, key: a.item_key, title: a.title })}
          >
            {a.title}
          </Link>
        </Fragment>
      ))}
    </>
  )
}

/** The same as buttons, for a window that closes as it goes to the artist's page. */
export function AlbumArtistButtons({
  album,
  onArtist,
  className,
}: {
  album: ByArtists
  /** Told whose page (none: the album's artist). */
  onArtist: (itemKey?: number) => void
  className?: string
}) {
  const by = album.artists?.length ? album.artists : [{ item_key: undefined, title: album.artist_title }]
  return (
    <>
      {by.map((a, i) => (
        <Fragment key={a.item_key ?? 'one'}>
          {i > 0 && ' / '}
          <button type="button" onClick={() => onArtist(a.item_key)} className={className}>
            {a.title}
          </button>
        </Fragment>
      ))}
    </>
  )
}
