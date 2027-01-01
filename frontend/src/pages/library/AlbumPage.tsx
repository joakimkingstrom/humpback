import { PageName } from '../../pageName'
import { AlbumArtists } from '../../components/AlbumArtists'
import { MoreButton } from '../../components/QuickMenu'
import { menuProps } from '../../player/quickMenu'
import { start as startPlaying } from '../../player/playingOn'
import { usePlayMode } from '../../player/mode'
import { SongSources } from '../../components/SongSources'
import { VideoCover } from '../../components/VideoCover'
import { AlbumCoverView } from '../../components/AlbumCoverView'
import { AlbumLyricsIcon } from '../../components/LyricsIcon'
import { useLyricsIcons } from '../../api/hooks'
import { Tooltip } from '../../components/Tooltip'
import { useParams } from 'react-router'
import { errorMessage } from '../../api/client'
import { useAlbum, useActiveLibrary } from '../../api/library'
import { Artwork } from '../../components/library'
import { RateStars } from '../../components/RateStars'
import { useLibrary } from '../../components/useLibrary'
import { AlbumFiles } from '../../components/MusicFiles'
import { EditTagsButton } from '../../components/EditTagsDialog'
import { TagChips } from '../../components/TagChip'
import { Card, Notice, Spinner } from '../../components/ui'
import { formatCount } from '../../format'
import { AboutCredit } from '../../components/AboutCredit'
import { SourceRatings } from '../../components/SourceRatings'
import { aboutText } from '../../aboutText'
import { TrackList, Summary, BackLink, YourListens } from './artistParts'
import { AlbumSteps } from './PageSteps'

export function AlbumPage() {
  const { blocker, active } = useLibrary()
  const key = Number(useParams().key)
  const play = usePlayMode()
  if (blocker) return blocker
  return (
    <>
      <AlbumView libraryId={active!.id} albumKey={key} />
      {/* (Explore only: Play is for playing.) */}
      {active!.is_owner && !play && (
        <div className="mt-4">
          <AlbumFiles libraryId={active!.id} albumKey={key} />
        </div>
      )}
    </>
  )
}

/** Play the album (or shuffled), in the player. Desktop only, as the player is. */
function PlayAlbum({
  libraryId,
  albumKey,
  title,
  artist,
  artistKey,
  thumb,
}: {
  libraryId: number
  albumKey: number
  title: string
  artist: string | null
  artistKey: number | null
  thumb: string | null
}) {
  const owner = useActiveLibrary().active?.is_owner === true
  const play = usePlayMode()
  return (
    <div
      className="hidden items-center gap-2 md:flex"
      {...menuProps({ kind: 'album', libraryId, key: albumKey, title, artist, artistKey, thumb })}
    >
      <button
        type="button"
        onClick={() => void startPlaying(libraryId, { kind: 'album', key: albumKey }, title)}
        className="pop-btn inline-flex items-center gap-2 rounded-full bg-accent px-4 py-2 text-sm font-semibold text-on-accent hover:bg-accent-strong"
      >
        <svg viewBox="0 0 12 12" className="size-3" aria-hidden>
          <path d="M3 1.5v9l7.5-4.5z" fill="currentColor" />
        </svg>
        Play
      </button>
      <Tooltip content="Shuffle the album">
        <button
          type="button"
          aria-label={`Shuffle ${title}`}
          onClick={() => void startPlaying(libraryId, { kind: 'album', key: albumKey, shuffle: true }, title)}
          className="pop-outline flex size-9 items-center justify-center rounded-full bg-surface-2 text-text hover:bg-border"
        >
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
            <path d="M16 3h5v5M4 20 21 3M21 16v5h-5M15 15l6 6M4 4l5 5" />
          </svg>
        </button>
      </Tooltip>
      <MoreButton target={{ kind: 'album', libraryId, key: albumKey, title, artist, artistKey, thumb }} />
      {owner && !play && (
        <EditTagsButton
          libraryId={libraryId}
          title={title}
          selection={{ album_keys: [albumKey] }}
          className="flex size-8 items-center justify-center rounded-full text-muted hover:bg-surface-2 hover:text-text"
        />
      )}
    </div>
  )
}

function AlbumView({ libraryId, albumKey }: { libraryId: number; albumKey: number }) {
  const album = useAlbum(libraryId, albumKey)
  const lyricsIcons = useLyricsIcons()
  if (album.isPending) return <Spinner />
  if (album.isError) return <Notice tone="error">{errorMessage(album.error)}</Notice>
  const al = album.data
  const discs = new Set(al.tracks.map((t) => t.disc ?? 1))

  return (
    <>
      {al.artist_item_key ? (
        <>
          <BackLink to={`/library/artists/${al.artist_item_key}`} label={al.artist_title ?? 'Artist'} />
          <AlbumSteps libraryId={libraryId} albumKey={al.item_key} artistKey={al.artist_item_key} />
        </>
      ) : (
        <BackLink to="/library/albums" label="Library" />
      )}
      <div className="mb-8 flex flex-col gap-6 sm:flex-row">
        <AlbumCoverView libraryId={libraryId} album={al} className="w-56 shrink-0 self-center sm:self-start">
          <VideoCover video={al.video}>
            <Artwork libraryId={libraryId} path={al.thumb} title={al.title} size={600} className="w-full" />
          </VideoCover>
        </AlbumCoverView>
        <div className="min-w-0 flex-1 space-y-3">
          <h1 className="text-3xl font-bold tracking-tight">{al.title}</h1>
          <PageName name={al.title} />
          <p className="text-sm text-muted">
            {al.artist_title && <AlbumArtists libraryId={libraryId} album={al} />}
            {al.artist_title && (al.year || al.studio) ? ' · ' : ''}
            {[al.year, al.studio].filter(Boolean).join(' · ')}
          </p>
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-muted">
            <RateStars
              libraryId={libraryId}
              itemKey={al.item_key}
              value={al.user_rating}
              label={`Rate the album ${al.title}`}
              size="size-5"
            />
            {al.critic_rating !== null && <span>Critics {al.critic_rating.toFixed(1)}/10</span>}
            <SourceRatings ratings={al.ratings} />
            <Tooltip content="The library’s count or the scrobbles in your history, whichever is higher">
              <span>{formatCount(al.plays)} scrobbles</span>
            </Tooltip>
            {lyricsIcons && <AlbumLyricsIcon lyrics={al.lyrics} />}
          </div>
          <PlayAlbum
            libraryId={libraryId}
            albumKey={al.item_key}
            title={al.title}
            artist={al.artist_title}
            artistKey={al.artist_item_key}
            thumb={al.thumb}
          />
          <TagChips tags={al.tags} />
          <Summary text={aboutText(al)} />
          <AboutCredit item={al} />
        </div>
      </div>
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
        <Card>
          {[...discs]
            .sort((a, b) => a - b)
            .map((disc) => (
              <div key={disc}>
                {discs.size > 1 && <h3 className="mb-1 mt-3 text-[13px] font-semibold text-muted">Disc {disc}</h3>}
                <TrackList
                  libraryId={libraryId}
                  tracks={al.tracks.filter((t) => (t.disc ?? 1) === disc)}
                  showListens={al.your_listens.listens > 0}
                />
              </div>
            ))}
        </Card>
        <div className="space-y-6">
          <YourListens listens={al.your_listens} showSongs={false} name={al.title} />
          {al.song_sources && (
            <SongSources
              libraryId={libraryId}
              sources={al.song_sources}
              unmatched={al.sources_unmatched ?? 0}
              albumArtist={al.artist_title}
              compilation={al.release_type !== 'Live'}
            />
          )}
        </div>
      </div>
    </>
  )
}
