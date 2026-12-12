import { MergedCard } from '../components/MergeDialog'
import { useState, type ReactNode } from 'react'
import { Link, Navigate, NavLink, useLocation, useNavigate, useSearchParams } from 'react-router'
import { useMe } from '../api/hooks'
import { useListenBrainz } from '../api/listens'
import { useActiveServer, usePlexConnected } from '../api/library'
import { useMyNews } from '../api/news'
import { AcoustIdKeyCard } from '../components/AcoustIdKeyCard'
import { AppPasswordsCard } from '../components/AppPasswordsCard'
import { CastSettings } from '../components/CastSettings'
import { CoverSongsCard } from '../components/CoverSongsCard'
import { AboutSourcesCard } from '../components/AboutSourcesCard'
import { CoverSourcesCard } from '../components/CoverSourcesCard'
import { DataThistleCard } from '../components/DataThistleCard'
import { FolderSettings } from '../components/FolderSettings'
import { GigExportCard, GigImportCard } from '../components/GigTransfer'
import { InvitesCard } from '../components/InvitesCard'
import { JamBaseKeyCard } from '../components/JamBaseKeyCard'
import { LastFmKeyCard } from '../components/LastFmKeyCard'
import { LidarrCard } from '../components/LidarrCard'
import { LogoPackExport, LogoPackImport } from '../components/LogoPacks'
import { cardGrid } from '../components/looks'
import { ScanCard } from '../components/MusicFiles'
import { MusicBrainzContactCard } from '../components/MusicBrainzContactCard'
import { MusicPermissionsCard } from '../components/MusicPermissionsCard'
import { NewsAdminCard, YourNewsFeedsCard } from '../components/News'
import { PasskeysCard } from '../components/PasskeysCard'
import { PasswordCard } from '../components/PasswordCard'
import { AddScrobbleServiceCard, ScrobbleTargetsCard, type ScrobbleAgain } from '../components/ScrobbleServicesCard'
import { Select } from '../components/Select'
import { SetlistFmKeyCard } from '../components/SetlistFmKeyCard'
import { Sources } from '../components/ServiceSwitch'
import { SettingsSearch } from '../components/SettingsNav'
import { SharingSettings } from '../components/SharingSettings'
import { ShortcutSettings } from '../components/ShortcutSettings'
import { SpotifyAppCard } from '../components/SpotifyAppCard'
import { TagHistory } from '../components/TagEditor'
import { TicketmasterKeyCard } from '../components/TicketmasterKeyCard'
import { TidalCard } from '../components/TidalCard'
import { Card, Columns, Notice, PageTitle, Spinner } from '../components/ui'
import { UnsplashKeyCard } from '../components/UnsplashKeyCard'
import {
  findSettings,
  searchable,
  searchGroups,
  settingsLink,
  settingsSubLink,
  settingsTabs,
  settingsTo,
  tabGroups,
  type Group,
  type Section,
} from '../settingsSearch'
import { AboutPage } from './AboutPage'
import { AchievementsCard, ServersCard, UsersCard } from './AdminPage'
import { HistoryExportCard, LibraryExportCard } from './ExportPage'
import { GameSettingsPage } from './GameSettingsPage'
import { JobsPage } from './JobsPage'
import {
  DeleteHistoryCard,
  LastFmImportCard,
  ListenBrainzCard,
  ListenBrainzImportCard,
  PlexPlaysCard,
  SkipsCard,
} from './ListeningSettingsPage'
import { ArtistLogosPage } from './ArtistLogosPage'
import { MetadataSettingsPage } from './MetadataSettingsPage'
import { NewMusicCard } from './NewMusicSettingsPage'
import { OtherServersPage, SharingPage } from './OtherServersPage'
import { PlaylistImagesPage } from './PlaylistImagesPage'
import { ProfilePage } from './ProfilePage'
import { FoldersCard, PicturesCard } from './FoldersPage'
import { AvailableServers, ConnectedServer, ImportEntry, OwnFolderCard } from './ServersPage'
import {
  AddFonts,
  ArtworkCard,
  CoverTagsCard,
  FanartKeyCard,
  LibrarySettings,
  OfferedFonts,
  PlexSyncCard,
  UnknownFilesCard,
} from './SettingsPage'
import { Appearance, Fades, Playing, PlayLayout, Radios } from './SettingsTabs'
import { SonicPart } from './SonicPage'
import { TailscalePage } from './TailscalePage'
import { useServers } from '../api/hooks'

/** What came back from connecting Last.fm (`?lastfm=` on return from last.fm). */
const LASTFM_RESULT: Record<string, { tone?: 'error'; text: string }> = {
  connected: { text: 'Last.fm is connected. Your new plays will be scrobbled there.' },
  refused: { tone: 'error', text: 'Last.fm didn’t confirm the sign-in. Try connecting again.' },
  expired: { tone: 'error', text: 'That Last.fm sign-in had expired or wasn’t started here. Try connecting again.' },
  unavailable: {
    tone: 'error',
    text: 'Last.fm scrobbling isn’t set up on this server (an admin needs to add the API key and its shared secret).',
  },
  failed: { tone: 'error', text: 'Last.fm couldn’t be reached. Try again in a moment.' },
  full: { tone: 'error', text: 'You already have the most scrobble services allowed. Remove one to add Last.fm.' },
}

/** One column of cards, top to bottom. */
function Stack({ children }: { children: ReactNode }) {
  return <div className="space-y-4">{children}</div>
}

/** Common → Library → Folders: the music folders (each read, set and taken out there), then
 * how often the library's looked at again and its pictures, beside what's done with new
 * music. (From a Plex server: where Plex's paths are, for the worker, and its scan.) */
function Folders() {
  const { active } = useActiveServer()
  const admin = Boolean(useMe().data?.is_admin)
  if (!active) return null
  const own = active.kind === 'own'
  return (
    <Stack>
      {own && admin ? (
        <FoldersCard serverId={active.id} />
      ) : own ? (
        <OwnFolderCard server={active} title="Folders" />
      ) : (
        <FolderSettings serverId={active.id} title="Folders" />
      )}
      <Columns
        left={
          <>
            {/* (A Plex server's folder is scanned, and its files allowed to change, here.) */}
            {!own && <ScanCard serverId={active.id} />}
            {/* (How often Plex is synced: a library of our own has its scan schedule above.) */}
            {admin && !own && <LibrarySettings part="schedule" />}
            {own && admin && <PicturesCard serverId={active.id} />}
          </>
        }
        right={<NewMusicCard serverId={active.id} own={own} />}
      />
    </Stack>
  )
}

/** Common → Library → Merges: the artists and albums merged by hand, each to take back. */
function Merges() {
  const { active } = useActiveServer()
  if (!active) return null
  if (active.kind !== 'own') return <Notice>Merging is for a library of your own files.</Notice>
  return <MergedCard serverId={active.id} />
}

function Unknown() {
  const { active } = useActiveServer()
  if (!active) return null
  return <UnknownFilesCard serverId={active.id} />
}

function Tools() {
  const { active } = useActiveServer()
  if (!active) return null
  return (
    <Stack>
      <Columns left={<ArtworkCard serverId={active.id} />} right={<CoverTagsCard serverId={active.id} />} />
      <Card title="Logo packs">
        <p className="mb-4 text-sm text-muted">The artist logos you’ve picked, to move to another server or to share.</p>
        <div className={`${cardGrid} gap-6`}>
          <LogoPackImport serverId={active.id} plain />
          <LogoPackExport serverId={active.id} plain />
        </div>
      </Card>
    </Stack>
  )
}

function History() {
  const { active } = useActiveServer()
  return active ? <TagHistory serverId={active.id} /> : null
}

/** Common → Users & access: the people here, then what they may ask for and whether
 * achievements are on. */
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

/** Common → Plex: the Plex servers connected and yours to connect, beside what's taken from
 * Plex (its metadata into the files, and everything the import brings over); for admins, who
 * can sign in with Plex and which servers count. */
function Plex() {
  const servers = useServers()
  const admin = Boolean(useMe().data?.is_admin)
  const { active } = useActiveServer()
  const plex = (servers.data ?? []).filter((server) => server.kind !== 'own')
  const source = active && active.kind !== 'own' && active.is_owner ? active : plex.find((server) => server.is_owner)
  return (
    <Stack>
      <p className="text-sm text-muted">
        Plex is where Humpback started. With a music folder of its own it no longer needs Plex: this page is for the servers still
        connected, and for bringing things over from them.
      </p>
      <Columns
        left={
          <>
            <Card title="Your Plex servers">
              <AvailableServers />
            </Card>
            {plex.map((server) => (
              <ConnectedServer key={server.id} server={server} />
            ))}
          </>
        }
        right={
          <>
            {admin && (
              <Card title="Bring over from Plex">
                <div className="text-sm [&>div]:border-0 [&>div]:pt-0">
                  <ImportEntry />
                </div>
              </Card>
            )}
            {source && <PlexSyncCard serverId={source.id} />}
            {admin && <ServersCard />}
          </>
        }
      />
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
  const admin = Boolean(useMe().data?.is_admin)
  return (
    <Columns
      left={
        <>
          {plex && <PlexPlaysCard />}
          <ListenBrainzImportCard />
          <LastFmImportCard isAdmin={admin} />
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

function OtherServices() {
  const { active } = useActiveServer()
  return (
    <Stack>
      <NewsAdminCard />
      <Columns left={<LastFmKeyCard />} right={active?.is_owner && <LidarrCard />} />
    </Stack>
  )
}

/** Each page's content, by its address after /settings/. */
const VIEWS: Record<string, () => ReactNode> = {
  'common/library/folders': () => <Folders />,
  'common/library/merges': () => <Merges />,
  'common/library/unknown': () => <Unknown />,
  'common/library/tuning': () => <LibrarySettings part="popularity" />,
  'common/library/tools': () => <Tools />,
  'common/library/history': () => <History />,
  'common/sonic/general': () => <SonicPart part="general" />,
  'common/sonic/training': () => <SonicPart part="training" />,
  'common/sonic/dials': () => <SonicPart part="dials" />,
  'common/sonic/instruments': () => <SonicPart part="instruments" />,
  'common/users': () => <Users />,
  'common/network/general': () => <OtherServersPage />,
  'common/network/metadata': () => <MetadataSettingsPage />,
  'common/network/sharing': () => <SharingPage />,
  'common/services/music': () => (
    <Stack>
      <Columns left={<MusicBrainzContactCard />} right={<AcoustIdKeyCard />} />
      <CoverSongsCard />
      <AboutSourcesCard />
    </Stack>
  ),
  'common/services/artwork': () => (
    <Sources
      what="to find artist logos and album covers"
      fixed={<CoverSourcesCard />}
      sources={[
        { id: 'fanart', name: 'fanart.tv', about: 'Artist logos, pictures and album covers, by MusicBrainz ID.', card: <FanartKeyCard /> },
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
      what="to find upcoming gigs, and the ones people went to"
      sources={[
        { id: 'setlistfm', name: 'setlist.fm', about: 'The gigs people marked as attended, and setlists.', card: <SetlistFmKeyCard /> },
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
  'common/services/other': () => <OtherServices />,
  'common/tailscale': () => <TailscalePage />,
  'common/plex': () => <Plex />,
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
  'play/logos': () => <ArtistLogosPage />,
  'play/casting': () => <CastSettings />,
  'play/links': () => <SharingSettings />,
  'play/shortcuts': () => <ShortcutSettings />,
  'about/about': () => <AboutPage />,
  'about/jobs': () => <JobsPage />,
  'you/profile': () => <ProfilePage />,
  'you/appearance': () => <Appearance />,
  'you/account/general': () => <Columns left={<PasswordCard />} right={<PasskeysCard />} />,
  'you/account/scrobbling': () => <Scrobbling />,
  'you/account/tokens': () => <Columns left={<AppPasswordsCard />} right={null} />,
  'you/account/news': () => <YourNewsFeedsCard />,
  'you/data/scrobbles': () => <Scrobbles />,
  'you/data/gigs': () => <Columns left={<GigImportCard />} right={<GigExportCard />} />,
  'you/data/library': () => <LibraryExportCard />,
}

/** A tab's sidebar: its groups of pages, each under its name if it has one, and the parts of
 * the page that's open (of every page, while searching) under it. */
function Sidebar({ groups, at, all }: { groups: Group[]; at: string; all: boolean }) {
  const within = (s: Section) => at === s.to || at.startsWith(`${s.to}/`)
  return groups.map((g) => (
    <div key={g.name} className="mb-5">
      {g.name && <p className="mb-1 px-3 text-[11px] font-semibold uppercase tracking-wider text-muted">{g.name}</p>}
      {g.sections.map((s) => (
        <div key={s.to}>
          <NavLink to={s.children ? s.children[0].to : s.to} className={() => settingsLink({ isActive: within(s) })}>
            {s.label}
          </NavLink>
          {s.children && (all || within(s)) && (
            <div className="mb-1 ml-3 mt-0.5 border-l border-border pl-2">
              {s.children.map((c) => (
                <NavLink key={c.to} to={c.to} className={() => settingsSubLink({ isActive: at === c.to })}>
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
  const { active, servers } = useActiveServer()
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
  const choices = (none ? own : groups).flatMap((g) =>
    g.sections.flatMap((s) =>
      s.children
        ? s.children.map((c) => ({ value: c.to, label: `${s.label}: ${c.label}`, group: g.name || undefined }))
        : [{ value: s.to, label: s.label, group: g.name || undefined }],
    ),
  )
  const about = part?.about ?? page.about
  return (
    <>
      <PageTitle>Settings</PageTitle>
      <nav aria-label="Settings tabs" className="pop-tabs mb-6 flex gap-6 overflow-x-auto border-b border-border">
        {tabs.map((t) => (
          <Link
            key={t.slug}
            to={`/settings/${t.slug}`}
            aria-current={t.slug === tab.slug ? 'page' : undefined}
            className={`-mb-px border-b-2 px-1 pb-2 text-[15px] font-semibold ${t.slug === tab.slug ? 'border-accent text-text' : 'border-transparent text-muted hover:text-text'}`}
          >
            {t.label}
          </Link>
        ))}
      </nav>
      <div className="grid gap-6 lg:grid-cols-[13rem_minmax(0,1fr)] lg:gap-8">
        <nav aria-label={`${tab.label} settings`} className="hidden lg:block">
          {field('mb-4')}
          {none && <p className="px-3 text-sm text-muted">No settings match.</p>}
          <Sidebar groups={groups} at={at} all={searching} />
        </nav>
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
          {about && <p className="mb-4 text-sm text-muted">{about}</p>}
          {view ? view() : null}
        </div>
      </div>
    </>
  )
}
