import { PageName } from '../../pageName'
import { FlagIcon } from '../../components/Flag'
import { MoreButton, OutsideArtist } from '../../components/QuickMenu'
import { menuProps } from '../../player/quickMenu'
import { usePlayMode } from '../../player/mode'
import { useArtistGigs } from '../../api/live'
import { GigMarker } from '../../components/GigMarker'
import { GigRow } from '../../components/GigRow'
import { ArtistCovers } from '../../components/Covers'
import { ArtistPictureView } from '../../components/ArtistPictureView'
import { usePlayerSettings } from '../../api/hooks'
import { ARTIST_VIEWS, type AlbumView as AlbumsShownAs } from '../../albumViews'
import { ArtistHeaderButton } from '../ArtistLogosPage'
import { Tooltip } from '../../components/Tooltip'
import { Link, useParams } from 'react-router'
import { errorMessage } from '../../api/client'
import {
  imageUrl,
  useArtist,
  useArtistAppearsOn,
  useArtistCovers,
  useArtistMembers,
  useArtistNeighbours,
  useArtistSoundsLike,
  useActiveLibrary,
} from '../../api/library'
import { Artwork } from '../../components/library'
import { BandMembers } from '../../components/BandMembers'
import { RateStars } from '../../components/RateStars'
import { useLibrary } from '../../components/useLibrary'
import { ArtistFiles } from '../../components/MusicFiles'
import { ArtistInfoButton } from '../../components/ArtistInfoDialog'
import { ArtistNfo } from '../../components/NfoCards'
import { TagHistory } from '../../components/TagEditor'
import { TagChips } from '../../components/TagChip'
import { Card, Notice, Spinner } from '../../components/ui'
import { pillClass } from '../../components/looks'
import { formatCount, formatYearsActive } from '../../format'
import { countryFlag, countryName } from '../../places'
import { InfoNote } from '../../components/InfoNote'
import { useCoverSize } from '../../coverSize'
import { useStoredChoice } from '../../storedChoice'
import { AboutCredit } from '../../components/AboutCredit'
import { aboutText } from '../../aboutText'
import { PopularityBar } from '../../components/PopularityBar'
import { TrackList, PastGigs, Summary, BackLink, YourListens, Releases, AppearsOn, FeaturedOn } from './artistParts'
import { heroPicture } from './shared'
import { ArtistHero } from './ArtistHero'
import { ArtistSteps } from './PageSteps'
import { AddToMine } from '../../myLibrary/AddToMine'

export function ArtistPage() {
  const { blocker, active } = useLibrary()
  const key = Number(useParams().key)
  const play = usePlayMode()
  if (blocker) return blocker
  return (
    <>
      <ArtistView libraryId={active!.id} artistKey={key} />
      {/* Edits to this artist's files, with undo (server owners; Explore: Play is for playing). */}
      {active!.is_owner && !play && (
        <div className="mt-4 space-y-4">
          <ArtistFiles libraryId={active!.id} artistKey={key} />
          <ArtistNfo libraryId={active!.id} artistKey={key} />
          <TagHistory libraryId={active!.id} artist={key} collapsible="artist-tag-history" />
        </div>
      )}
    </>
  )
}

function ArtistView({ libraryId, artistKey }: { libraryId: number; artistKey: number }) {
  const artist = useArtist(libraryId, artistKey)
  // What the page's parts below ask for, asked for now: alongside the artist, not after.
  useArtistNeighbours(libraryId, artistKey)
  useArtistAppearsOn(libraryId, artistKey)
  useArtistMembers(libraryId, artistKey)
  useArtistCovers(libraryId, artistKey)
  useArtistSoundsLike(libraryId, artistKey)
  // The releases' cover size, for "Appears on" too.
  const [size, setSize] = useCoverSize('artist-cover-size')
  // How the releases are shown: a grid or a crate (no Stage here).
  const [view, setView] = useStoredChoice<AlbumsShownAs>('artist-albums-view', ARTIST_VIEWS, 'grid')
  const gigs = useArtistGigs(libraryId, artistKey)
  const play = usePlayMode()
  const hidePicture = usePlayerSettings().hide_artist_picture
  const owner = useActiveLibrary().active?.is_owner === true
  if (artist.isPending) return <Spinner />
  if (artist.isError) return <Notice tone="error">{errorMessage(artist.error)}</Notice>
  const a = artist.data
  // (Their own flag, for the few with one, is drawn as tall as the emoji.)
  const country = a.country && countryFlag(a.country) ? a.country : null
  const flag = a.flag ? (
    <Tooltip content={country ? countryName(country) : 'Their own flag'}>
      <span className="flex shrink-0">
        <FlagIcon code={country} own={a.flag} className={play ? 'h-[1.15rem]' : 'h-6'} />
      </span>
    </Tooltip>
  ) : (
    country && (
      <Tooltip content={countryName(country)}>
        <span role="img" aria-label={`From ${countryName(country)}`} className={`shrink-0 leading-tight ${play ? 'text-2xl' : 'text-3xl'}`}>
          {countryFlag(country)}
        </span>
      </Tooltip>
    )
  )
  // The years they've been active ("1968–75, 1981–"), beside the flag.
  const years = a.years_active && a.years_active.periods.length > 0 && (
    <Tooltip content={`Years active, from ${a.years_active.source}`}>
      <span className={`shrink-0 tabular-nums text-muted ${play ? '' : 'text-base'}`}>{formatYearsActive(a.years_active.periods)}</span>
    </Tooltip>
  )
  const place = (flag || years) && (
    <span className="flex shrink-0 items-center gap-2">
      {years}
      {flag}
    </span>
  )
  const releases = (
    <Releases
      libraryId={libraryId}
      remember={`artist:${libraryId}:${artistKey}`}
      artist={a.title}
      albums={a.albums}
      size={size}
      setSize={setSize}
      view={view}
      setView={setView}
    />
  )

  // The picture, the rating, the tags and the bio; what's under it in the wide column, and in
  // the narrow one beside it.
  const header = (
    <div className={`flex flex-col gap-6 sm:flex-row ${play ? '' : 'mb-8'}`}>
      {/* (Play, when asked for in Settings: no round picture under a header that has the
          artist's picture already, and their logo or name on it.) */}
      {!(play && hidePicture && heroPicture(a)) && (
        <div className="relative w-40 shrink-0 self-center sm:self-start">
          <ArtistPictureView libraryId={libraryId} artist={a} className="w-full">
            <Artwork libraryId={libraryId} path={a.thumb} title={a.title} size={400} round className="w-full" />
          </ArtistPictureView>
          {(gigs.data?.length ?? 0) > 0 && <GigMarker className="bottom-[6%] right-[6%] size-9" />}
        </div>
      )}
      <div className="min-w-0 flex-1 space-y-3">
        {/* (Play: with a picture header, the name's in it, not here too; no … beside it; the
            flag sits on the rating's row.) */}
        <div className={`flex items-start justify-between gap-3 ${play && heroPicture(a) ? 'sr-only' : ''}`}>
          <div className="flex min-w-0 items-center gap-2">
            <h1 className="min-w-0 text-3xl font-bold tracking-tight">{a.title}</h1>
            <PageName name={a.title} />
            {!play && (
              <MoreButton
                target={{ kind: 'artist', libraryId, key: a.item_key, title: a.title, thumb: a.thumb }}
                className="hidden md:flex"
              />
            )}
            {/* (Explore: the picture and logo that Play's header shows are chosen from here too.
                Play: here when there's no picture header to hold the pencil.) */}
            {(!play || !heroPicture(a)) && owner && (
              <ArtistHeaderButton
                libraryId={libraryId}
                artist={a.item_key}
                title={a.title}
                libraryPicture={a.art ? imageUrl(libraryId, a.art, 1600) : null}
                className="flex size-8 items-center justify-center rounded-full text-muted hover:bg-surface-2 hover:text-text"
              />
            )}
            {!play && (
              <ArtistInfoButton
                libraryId={libraryId}
                artistKey={a.item_key}
                name={a.title}
                className="flex size-8 items-center justify-center rounded-full text-muted hover:bg-surface-2 hover:text-text"
              />
            )}
          </div>
          {!play && place}
        </div>
        {/* (Play: the years and the flag at the row's right end, as Explore has them by the name.) */}
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-muted">
          <RateStars libraryId={libraryId} itemKey={a.item_key} value={a.user_rating} label={`Rate the artist ${a.title}`} size="size-5" />
          {a.in_my_library === false && (
            <span className="flex items-center gap-1">
              Not in my library
              <AddToMine libraryId={libraryId} artist={a.item_key} name={a.title} />
            </span>
          )}
          <Tooltip content="The library’s count or the scrobbles in your history, whichever is higher">
            <span>{formatCount(a.plays)} scrobbles</span>
          </Tooltip>
          {a.popularity_score != null && (
            <span className="flex items-center gap-2">
              Popularity
              <PopularityBar value={a.popularity_score} among="person" lastfm={a.popularity} />
            </span>
          )}
          {play && place && <span className="ml-auto">{place}</span>}
        </div>
        <TagChips tags={a.tags} />
        <Summary text={aboutText(a)} />
        <AboutCredit item={a} />
      </div>
    </div>
  )
  const main = (
    <>
      {gigs.data && gigs.data.length > 0 && (
        <Card
          title="Upcoming gigs"
          action={
            <Link to="/gigs" className="text-sm text-accent hover:underline">
              All gigs
            </Link>
          }
        >
          <ul className="-mx-3 divide-y divide-border">
            {gigs.data.map((show) => (
              <GigRow key={show.id} show={show} libraryId={libraryId} />
            ))}
          </ul>
        </Card>
      )}
      <PastGigs libraryId={libraryId} artistKey={artistKey} name={a.title} />
      {a.top_tracks.length > 0 && (
        <Card title="Most popular tracks">
          <TrackList libraryId={libraryId} tracks={a.top_tracks} showAlbum showListens={a.your_listens.listens > 0} />
        </Card>
      )}
      {releases}
      <FeaturedOn libraryId={libraryId} artistKey={artistKey} />
      <AppearsOn libraryId={libraryId} artistKey={artistKey} size={size} />
    </>
  )
  const side = (
    <>
      <YourListens listens={a.your_listens} showSongs name={a.title} />
      <BandMembers libraryId={libraryId} artistKey={a.item_key} />
      <ArtistCovers libraryId={libraryId} artistKey={a.item_key} />
      <SoundsLike libraryId={libraryId} artistKey={a.item_key} />
      {a.similar.length > 0 && (
        <Card
          title="Similar artists"
          action={
            <InfoNote label="About similar artists">
              Similar artists are less reliable for lesser-known artists, especially from smaller countries. They’re often matched by where
              they’re from or the language they sing in, rather than what they sound like.
            </InfoNote>
          }
        >
          <ul className="flex flex-wrap gap-2">
            {a.similar.map((s) =>
              s.item_key ? (
                <li key={s.name}>
                  <Link
                    to={`/library/artists/${s.item_key}`}
                    className={`block ${pillClass('accent', 'md')}`}
                    {...menuProps({ kind: 'artist', libraryId, key: s.item_key, title: s.name })}
                  >
                    {s.name}
                  </Link>
                </li>
              ) : (
                <li key={s.name}>
                  <Tooltip content="Not in your library">
                    <OutsideArtist libraryId={libraryId} name={s.name} className={`block ${pillClass('muted', 'md')}`} />
                  </Tooltip>
                </li>
              ),
            )}
          </ul>
        </Card>
      )}
    </>
  )

  return (
    // (Play: the page is the window's width, but never wider than the bio's three columns
    // with the widgets beside them.)
    <div className={play ? 'mx-auto max-w-[165rem]' : undefined}>
      <BackLink to="/library/artists" label="Library" over={play && heroPicture(a) !== null} />
      <ArtistSteps libraryId={libraryId} artistKey={artistKey} />
      {/* (Made afresh when the owner changes its picture or logo: it starts from what there is.) */}
      {play && <ArtistHero key={`${a.item_key}:${JSON.stringify(a.fanart ?? null)}`} libraryId={libraryId} artist={a} />}
      {play ? (
        // Play: the widgets beside the header too, so the bio isn't as wide as the window.
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
          <div className="min-w-0 space-y-6">
            {header}
            {main}
          </div>
          <div className="space-y-6">{side}</div>
        </div>
      ) : (
        <>
          {header}
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
            <div className="space-y-6">{main}</div>
            <div className="space-y-6">{side}</div>
          </div>
        </>
      )}
    </div>
  )
}

/** Artists in the library that sound like this one (Humpback's own analysis), beside the
 * similar ones (by listeners): none without the analysis, no card. */
function SoundsLike({ libraryId, artistKey }: { libraryId: number; artistKey: number }) {
  const found = useArtistSoundsLike(libraryId, artistKey)
  if (!found.data?.length) return null
  return (
    <Card
      title="Sounds like"
      action={
        <InfoNote label="About Sounds like">
          Artists in your library that sound like this one, based on the sonic analysis. Similar artists are based on who listens to them.
        </InfoNote>
      }
    >
      <ul className="flex flex-wrap gap-2">
        {found.data.map((s) => (
          <li key={s.item_key}>
            <Link
              to={`/library/artists/${s.item_key}`}
              className={`block ${pillClass('accent', 'md')}`}
              {...(s.item_key ? menuProps({ kind: 'artist', libraryId, key: s.item_key, title: s.name }) : {})}
            >
              {s.name}
            </Link>
          </li>
        ))}
      </ul>
    </Card>
  )
}
