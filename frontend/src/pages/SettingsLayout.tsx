import { PageName } from '../pageName'
import { ScrobbleImports } from '../components/ScrobbleImports'
import { MergedCard } from '../components/MergeDialog'
import { useState, type ReactNode } from 'react'
import { Link, Navigate, NavLink, useLocation, useNavigate, useSearchParams } from 'react-router'
import { useMe } from '../api/hooks'
import { useListenBrainz } from '../api/listens'
import { useActiveLibrary, usePlexConnected } from '../api/library'
import { useMyNews } from '../api/news'
import { AcoustIdKeyCard } from '../components/AcoustIdKeyCard'
import { MarkedNav } from '../components/MarkedNav'
import { PageEnter } from '../components/PageEnter'
import { TAB_ON } from '../components/looks'
import { ApiTokensCard } from '../components/ApiTokensCard'
import { AppPasswordsCard } from '../components/AppPasswordsCard'
import { PluginsPage } from '../components/PluginsPage'
import { CastSettings } from '../components/CastSettings'
import { CoverSongsCard } from '../components/CoverSongsCard'
import { AboutSourcesCard } from '../components/AboutSourcesCard'
import { CoverSourcesCard } from '../components/CoverSourcesCard'
import { ListenBrainzTokenCard } from '../components/ListenBrainzTokenCard'
import { LyricsSourcesCard } from '../components/LyricsSourcesCard'
import { DataThistleCard } from '../components/DataThistleCard'
import { GigExportCard, GigImportCard } from '../components/GigTransfer'
import { InvitesCard } from '../components/InvitesCard'
import { JamBaseKeyCard } from '../components/JamBaseKeyCard'
import { HomeAddressCard } from '../components/HomeAddressCard'
import { LastFmKeyCard } from '../components/LastFmKeyCard'
import { LidarrCard } from '../components/LidarrCard'
import { LogoPackExport, LogoPackImport } from '../components/LogoPacks'
import { cardGrid } from '../components/looks'
import { MusicBrainzContactCard } from '../components/MusicBrainzContactCard'
import { useMusicBrainzContact } from '../api/musicbrainz'
import { MusicPermissionsCard } from '../components/MusicPermissionsCard'
import { NewsAdminCard, YourNewsFeedsCard } from '../components/News'
import { PasskeysCard } from '../components/PasskeysCard'
import { LinkedSignInsCard, SignInProviders } from '../components/AccessCards'
import { PasswordCard } from '../components/PasswordCard'
import { SignedInCard } from '../components/SignedInCard'
import { AddScrobbleServiceCard, ScrobbleTargetsCard, type ScrobbleAgain } from '../components/ScrobbleServicesCard'
import { Select } from '../components/Select'
import { SetlistFmKeyCard } from '../components/SetlistFmKeyCard'
import { Sources } from '../components/ServiceSwitch'
import { SettingsSearch } from '../components/SettingsNav'
import { SharingSettings } from '../components/SharingSettings'
import { ShortcutSettings } from '../components/ShortcutSettings'
import { SpotifyAppCard } from '../components/SpotifyAppCard'
import { TicketmasterKeyCard } from '../components/TicketmasterKeyCard'
import { TidalCard } from '../components/TidalCard'
import { Card, Columns, Notice, PageTitle, Spinner } from '../components/ui'
import { useLidarrAdmin } from '../api/lidarr'
import { UnsplashKeyCard } from '../components/UnsplashKeyCard'
import {
  findSettings,
  searchable,
  searchGroups,
  SETTINGS_LINK_ON,
  settingsLink,
  settingsSubLink,
  settingsTabs,
  settingsTo,
  tabGroups,
  type Group,
  type Section,
} from '../settingsSearch'
import { AboutPage } from './AboutPage'
import { AchievementsCard, UsersCard } from './AdminPage'
import { HistoryExportCard, LibraryExportCard } from './ExportPage'
import { GameSettingsPage } from './GameSettingsPage'
import { JobsPage } from './JobsPage'
import { DeleteHistoryCard, ListenBrainzCard, PlexPlaysCard, SkipsCard } from './ListeningSettingsPage'
import { MetadataSettingsPage } from './MetadataSettingsPage'
import { NewMusicCard } from './NewMusicSettingsPage'
import { NetworkLogo } from '../components/NetworkLogo'
import { OtherServersPage, SharingPage } from './OtherServersPage'
import { PlaylistImagesPage } from './PlaylistImagesPage'
import { ProfilePage } from './ProfilePage'
import { FoldersCard, PicturesCard } from './FoldersPage'
import { FromPlexCard, OwnFolderCard, PlexImportCard } from './LibrariesPage'
import { AddFonts, ArtworkCard, FanartKeyCard, LibrarySettings, OfferedFonts } from './SettingsPage'
import { Appearance, Fades, Playing, PlayLayout, Radios } from './SettingsTabs'
import { SonicPart } from './SonicPage'
import { TailscalePage } from './TailscalePage'
import { BackupPage } from './BackupPage'
import { useCoverSongsSettings } from '../api/coverSongs'

/** What came back from connecting Last.fm (`?lastfm=` on return from last.fm). */
const LASTFM_RESULT: Record<string, { tone?: 'error'; text: string }> = {
  connected: { text: 'Last.fm is connected. Your new scrobbles will be sent there.' },
  refused: { tone: 'error', text: 'Last.fm didn’t confirm the sign-in. Try connecting again.' },
  expired: { tone: 'error', text: 'That Last.fm sign-in expired or wasn’t started here. Try connecting again.' },
  unavailable: {
    tone: 'error',
    text: 'Last.fm scrobbling isn’t set up on this server (an admin needs to add the API key and shared secret).',
  },
  failed: { tone: 'error', text: 'Last.fm couldn’t be reached. Try again.' },
  full: { tone: 'error', text: 'You already have the maximum number of scrobble services. Remove one to add Last.fm.' },
}

/** One column of cards, top to bottom. */
function Stack({ children }: { children: ReactNode }) {
  return <div className="space-y-4">{children}</div>
}

/** Common → Library → Folders: the music folders (each read, set and taken out there), then
 * how often the library's looked at again and its pictures, beside what's done with new
 * music. */
function Folders() {
  const { active } = useActiveLibrary()
  const admin = Boolean(useMe().data?.is_admin)
  if (!active) return null
  return (
    <Stack>
      {admin ? <FoldersCard libraryId={active.id} /> : <OwnFolderCard server={active} title="Folders" />}
      <Columns left={admin && <PicturesCard libraryId={active.id} />} right={<NewMusicCard libraryId={active.id} />} />
    </Stack>
  )
}

/** Common → Library → Merges: the artists and albums merged by hand, each to take back. */
function Merges() {
  const { active } = useActiveLibrary()
  if (!active) return null
  return <MergedCard libraryId={active.id} />
}

/** Common → Library → Tools: the covers in the files, and logo packs; for admins, importing
 * from Plex. (What changes the files' tags, pictures to disk and the history are in the tag editor:
 * Library → Edit → Tags.) */
function Tools() {
  const { active } = useActiveLibrary()
  const admin = Boolean(useMe().data?.is_admin)
  if (!active) return null
  return (
    <Stack>
      <Columns
        left={
          <>
            <ArtworkCard libraryId={active.id} />
            {admin && <PlexImportCard />}
          </>
        }
        right={
          <Card help="The artist logos you’ve chosen, to move to another server or to share." title="Logo packs">
            <div className="space-y-6">
              <LogoPackImport libraryId={active.id} plain />
              <LogoPackExport libraryId={active.id} plain />
            </div>
          </Card>
        }
      />
    </Stack>
  )
}

/** Common → Users & access → General: the people here, then what they may ask for, whether
 * achievements are on, and (with Plex servers connected) which servers they may use. (Signing
 * in from outside is on Users & access → OIDC.) */
function Users() {
  const me = useMe().data
  if (!me) return null
  return (
    <Stack>
      <div className={cardGrid}>
        <UsersCard selfId={me.id} />
        <InvitesCard />
      </div>
      <Columns left={<MusicPermissionsCard />} right={<AchievementsCard />} />
    </Stack>
  )
}

/** You → Account → Scrobbling: where your new plays are sent, and adding somewhere else. */
function Scrobbling() {
  const [params] = useSearchParams()
  const result = LASTFM_RESULT[params.get('lastfm') ?? '']
  const plex = usePlexConnected()
  const [again, setAgain] = useState<ScrobbleAgain['again']>(null)
  // ListenBrainz's card is there once it's connected, or picked under "Add scrobble service".
  const listenBrainz = useListenBrainz().data
  const [added, setAdded] = useState(false)
  const shown = added || Boolean(listenBrainz?.connected)
  return (
    <Stack>
      {result && <Notice tone={result.tone}>{result.text}</Notice>}
      <Columns
        left={
          <>
            {shown && <ListenBrainzCard />}
            <ScrobbleTargetsCard again={again} setAgain={setAgain} />
            {/* (Telling skips from plays is only for what Plex played: a music folder's plays are recorded as they play.) */}
            {plex && <SkipsCard />}
          </>
        }
        right={<AddScrobbleServiceCard again={again} setAgain={setAgain} onListenBrainz={shown ? undefined : () => setAdded(true)} />}
      />
    </Stack>
  )
}

function Scrobbles() {
  const plex = usePlexConnected()
  return (
    <Columns
      left={
        <>
          {plex && <PlexPlaysCard />}
          <Card
            title="Import scrobbles"
            help="Import your listening history from another service. Nothing is changed there, and you can import again later to get new scrobbles."
          >
            <ScrobbleImports />
          </Card>
        </>
      }
      right={
        <>
          <HistoryExportCard />
          <DeleteHistoryCard />
        </>
      }
    />
  )
}

/** Common → Services → Other: music news (folded), then Last.fm and Lidarr, each added when
 * wanted, and beside them where this server is. */
function OtherServices() {
  const { active } = useActiveLibrary()
  const lidarr = useLidarrAdmin()
  if (lidarr.isPending) return <Spinner />
  return (
    <Stack>
      <NewsAdminCard />
      <Sources
        what="for scrobbling, popularity, and adding music"
        below={<HomeAddressCard />}
        sources={[
          {
            id: 'lastfm',
            name: 'Last.fm API',
            about: 'Everyone’s Last.fm imports and scrobbling, and how popular tracks are.',
            card: <LastFmKeyCard />,
          },
          ...(active?.is_owner
            ? [
                {
                  id: 'lidarr',
                  name: 'Lidarr',
                  about: 'Adding new artists and their albums, through Lidarr.',
                  card: <LidarrCard />,
                  configured: Boolean(lidarr.data?.configured),
                },
              ]
            : []),
        ]}
      />
    </Stack>
  )
}

/** Common → Services → Music: the sources the library is looked up with, each added when
 * wanted, the ones that need no key (LRCLIB), and where biographies and reviews come from. */
function MusicServices() {
  const musicBrainz = useMusicBrainzContact()
  const covers = useCoverSongsSettings()
  if (musicBrainz.isPending || covers.isPending) return <Spinner />
  return (
    <Sources
      what="to look the library up with"
      fixed={<LyricsSourcesCard />}
      below={<AboutSourcesCard />}
      sources={[
        {
          id: 'musicbrainz',
          name: 'MusicBrainz',
          about:
            'Releases, artists, and band members. Needed for covers, new releases, and identifying files: it’s asked nothing until it has a contact for you.',
          card: <MusicBrainzContactCard />,
          configured: Boolean(musicBrainz.data?.source),
        },
        { id: 'acoustid', name: 'AcoustID', about: 'Identifying files by what they sound like.', card: <AcoustIdKeyCard /> },
        {
          id: 'listenbrainz',
          name: 'ListenBrainz',
          about: 'How popular tracks are, where the library doesn’t know. It needs an account’s token.',
          card: <ListenBrainzTokenCard />,
        },
        {
          id: 'secondhandsongs',
          name: 'SecondHandSongs',
          about: 'Which tracks are covers, and of whose tracks.',
          card: <CoverSongsCard />,
          configured: Boolean(covers.data?.enabled),
        },
      ]}
    />
  )
}

/** Each page's content, by its address after /settings/. */
/** A humpback.network page: the network's logo over it. */
const network = (page: ReactNode) => (
  <div className="space-y-4">
    <NetworkLogo />
    {page}
  </div>
)

const VIEWS: Record<string, () => ReactNode> = {
  'common/library/folders': () => <Folders />,
  'common/library/merges': () => <Merges />,
  'common/library/tuning': () => <LibrarySettings />,
  'common/library/tools': () => <Tools />,
  'common/sonic/general': () => <SonicPart part="general" />,
  'common/sonic/training': () => <SonicPart part="training" />,
  'common/sonic/dials': () => <SonicPart part="dials" />,
  'common/sonic/instruments': () => <SonicPart part="instruments" />,
  'common/users/general': () => <Users />,
  'common/users/oidc': () => <SignInProviders />,
  'common/network/general': () => network(<OtherServersPage />),
  'common/network/metadata': () => network(<MetadataSettingsPage />),
  'common/network/sharing': () => network(<SharingPage />),
  'common/services/music': () => <MusicServices />,
  'common/services/artwork': () => (
    <Sources
      what="to find artist logos and album covers"
      fixed={<CoverSourcesCard />}
      sources={[
        { id: 'fanart', name: 'fanart.tv', about: 'Artist logos, pictures, and album covers, by MusicBrainz ID.', card: <FanartKeyCard /> },
        { id: 'tidal', name: 'Tidal', about: 'Album covers from Tidal’s catalogue.', card: <TidalCard /> },
      ]}
    />
  ),
  'common/services/playlists': () => (
    <Sources
      what="to import playlists from"
      sources={[
        { id: 'spotify', name: 'Spotify', about: 'Public playlists, from their links.', card: <SpotifyAppCard /> },
        { id: 'tidal', name: 'Tidal', about: 'Public playlists, from their links.', card: <TidalCard /> },
      ]}
    />
  ),
  'common/services/gigs': () => (
    <Sources
      what="to find upcoming gigs, and gigs people have been to"
      sources={[
        { id: 'setlistfm', name: 'setlist.fm', about: 'Gigs people have been to, and their setlists.', card: <SetlistFmKeyCard /> },
        { id: 'ticketmaster', name: 'Ticketmaster', about: 'Upcoming gigs, worldwide.', card: <TicketmasterKeyCard /> },
        { id: 'jambase', name: 'JamBase', about: 'Upcoming gigs, mostly North America and Europe.', card: <JamBaseKeyCard /> },
        {
          id: 'datathistle',
          name: 'Data Thistle',
          about: 'UK listings, with the small local gigs the others miss.',
          card: <DataThistleCard />,
        },
      ]}
    />
  ),
  'common/services/plugins': () => <PluginsPage />,
  'common/services/other': () => <OtherServices />,
  'common/backup': () => <BackupPage />,
  'common/tailscale': () => <TailscalePage />,
  'explore/playlist-images/general': () => <PlaylistImagesPage />,
  'explore/playlist-images/services': () => <Columns left={<UnsplashKeyCard />} right={null} />,
  'explore/fonts/installed': () => <OfferedFonts />,
  'explore/fonts/google': () => <AddFonts />,
  'explore/games/intro': () => <GameSettingsPage />,
  'play/player/taps': () => <Playing part="taps" />,
  'play/player/audio': () => <Playing part="sound" />,
  'play/player/radios': () => <Radios />,
  'play/player/fades': () => <Fades />,
  'play/player/autoplay': () => <Playing part="autoplay" />,
  'play/layout': () => <PlayLayout />,
  'play/casting': () => <CastSettings />,
  'play/links': () => <SharingSettings />,
  'play/shortcuts': () => <ShortcutSettings />,
  'about/about': () => <AboutPage />,
  'about/jobs': () => <JobsPage />,
  'you/profile': () => <ProfilePage />,
  'you/appearance': () => <Appearance />,
  'you/account/general': () => (
    <Columns
      left={
        <>
          <PasswordCard />
          <SignedInCard />
        </>
      }
      right={
        <>
          <PasskeysCard />
          <LinkedSignInsCard />
        </>
      }
    />
  ),
  'you/account/scrobbling': () => <Scrobbling />,
  'you/account/tokens': () => <Columns left={<AppPasswordsCard />} right={<ApiTokensCard />} />,
  'you/account/news': () => <YourNewsFeedsCard />,
  'you/data/scrobbles': () => <Scrobbles />,
  'you/data/gigs': () => <Columns left={<GigImportCard />} right={<GigExportCard />} />,
  'you/data/library': () => (
    <Stack>
      <LibraryExportCard />
      <FromPlexCard />
    </Stack>
  ),
}

/** A tab's sidebar: its groups of pages, each under its name if it has one, and the parts of
 * the page that's open (of every page, while searching) under it. */
function Sidebar({ groups, at, all }: { groups: Group[]; at: string; all: boolean }) {
  const within = (s: Section) => at === s.to || at.startsWith(`${s.to}/`)
  return groups.map((g) => (
    <div key={g.name} className="mb-5">
      {g.name && <p className="mb-1 px-3 text-xs font-semibold text-muted">{g.name}</p>}
      {g.sections.map((s) => (
        <div key={s.to}>
          <NavLink
            to={s.children ? s.children[0].to : s.to}
            title={s.about}
            data-on={within(s) || undefined}
            className={() => settingsLink({ isActive: within(s) })}
          >
            {s.label}
          </NavLink>
          {s.children && (all || within(s)) && (
            <div className="mb-1 ml-3 mt-0.5 border-l border-border pl-2">
              {s.children.map((c) => (
                <NavLink key={c.to} to={c.to} title={c.about} className={() => settingsSubLink({ isActive: at === c.to })}>
                  {c.label}
                </NavLink>
              ))}
            </div>
          )}
        </div>
      ))}
    </div>
  ))
}

/** Settings: the tabs, and under each a sidebar of its pages (a picker on a phone) beside the
 * page that's open. What's listed depends on who's looking: the owner's and the admins' pages
 * are theirs alone. The search looks through every tab. */
export function SettingsLayout() {
  const me = useMe()
  const { active, servers } = useActiveLibrary()
  const plex = usePlexConnected()
  const news = useMyNews()
  const { pathname, search } = useLocation()
  const navigate = useNavigate()
  const [query, setQuery] = useState('')
  if (me.isPending || servers.isPending || news.isPending)
    return (
      <>
        <PageTitle>Settings</PageTitle>
        <Spinner />
      </>
    )
  const tabs = settingsTabs({
    owner: Boolean(active?.is_owner),
    admin: Boolean(me.data?.is_admin),
    plex,
    news: Boolean(news.data?.enabled),
  })
  const found = findSettings(tabs, pathname.slice('/settings'.length))
  if ('to' in found) return <Navigate to={`${found.to}${search}`} replace />
  const { tab, page, part } = found
  const at = settingsTo(tab.slug, page.slug, part?.slug)
  const view = VIEWS[at.slice('/settings/'.length)]
  const searching = query.trim() !== ''
  const own = tabGroups(tab)
  const groups = searching ? searchGroups(searchable(tabs, tab.slug), query) : own
  // The pages the search leaves, in order: Enter opens the first.
  const pages = groups.flatMap((g) => g.sections.flatMap((s) => s.children ?? [s]))
  const field = (className?: string) => (
    <SettingsSearch query={query} onChange={setQuery} onOpen={() => pages[0] && navigate(pages[0].to)} className={className} />
  )
  const none = searching && groups.length === 0
  // (A tab's first page itself, not its address that leads there: a step through a redirect
  // would draw the tabs afresh, and their underline would jump rather than slide.)
  const tabStart = (slug: string) => {
    const there = findSettings(tabs, `/${slug}`)
    return 'to' in there ? there.to : `/settings/${slug}`
  }
  const choices = (none ? own : groups).flatMap((g) =>
    g.sections.flatMap((s) =>
      s.children
        ? s.children.map((c) => ({ value: c.to, label: `${s.label}: ${c.label}`, group: g.name || undefined }))
        : [{ value: s.to, label: s.label, group: g.name || undefined }],
    ),
  )
  return (
    <>
      <PageTitle>Settings</PageTitle>
      <PageName name={`${part?.label ?? page.label} · Settings`} level="tab" />
      <MarkedNav
        at={tab.slug}
        look={TAB_ON}
        label="Settings tabs"
        className="pop-tabs mb-6 flex gap-6 overflow-x-auto border-b border-border"
      >
        {tabs.map((t) => (
          <Link
            key={t.slug}
            to={tabStart(t.slug)}
            aria-current={t.slug === tab.slug ? 'page' : undefined}
            data-on={t.slug === tab.slug || undefined}
            className={`relative z-[1] -mb-px border-b-2 border-transparent px-1 pb-2 text-[15px] font-semibold transition-colors ${t.slug === tab.slug ? 'text-text' : 'text-muted hover:text-text'}`}
          >
            {t.label}
          </Link>
        ))}
      </MarkedNav>
      <div className="grid gap-6 lg:grid-cols-[13rem_minmax(0,1fr)] lg:gap-8">
        <MarkedNav at={at} look={SETTINGS_LINK_ON} label={`${tab.label} settings`} className="hidden lg:block">
          {field('mb-4')}
          {none && <p className="px-3 text-sm text-muted">No settings match.</p>}
          <Sidebar groups={groups} at={at} all={searching} />
        </MarkedNav>
        <div className="min-w-0">
          <div className="mb-4 space-y-2 lg:hidden">
            {field()}
            {none && <p className="text-sm text-muted">No settings match.</p>}
            <Select
              label="Settings page"
              value={at}
              options={choices.some((c) => c.value === at) ? choices : [{ value: at, label: part?.label ?? page.label }, ...choices]}
              onChange={(to) => navigate(to)}
            />
          </div>
          <PageEnter at={at}>{view ? view() : null}</PageEnter>
        </div>
      </div>
    </>
  )
}
