import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import '@fontsource/bricolage-grotesque/600.css'
import '@fontsource/bricolage-grotesque/700.css'
import '@fontsource/faculty-glyphic/400.css'
import { StrictMode, Suspense } from 'react'
import { createRoot } from 'react-dom/client'
import { createBrowserRouter, Navigate } from 'react-router'
import { RouterProvider } from 'react-router/dom'
import { ApiError } from './api/client'
import { Layout } from './components/Layout'
import './index.css'
import { registerServiceWorker } from './online'
import { connectNative } from './player/native'
import { followOutput } from './player/output'
import { HomePage, NotFoundPage } from './pages/HomePage'
import { PlayHomePage } from './pages/PlayHome'
import { RatePage } from './pages/RatePage'
import { LoginCallbackPage, LoginPage } from './pages/LoginPage'
import { InvitePage } from './pages/InvitePage'
import { GigsLayout, LibraryLayout, PlaylistRedirect } from './pages/Sections'
import { TitleTips } from './components/Tooltip'
import { Spinner } from './components/ui'
import { loadTheRest, pages } from './lazyPages'

// Every other page comes when it's first opened, or in the background once the app is up
// (lazyPages). In the first download: the frame, signing in, and the pages people land on
// (home, Play's home, and Rate, the installed app's start page).
const { ArtworkPage } = pages(() => import('./pages/ArtworkPage'), 'ArtworkPage')
const { ScrobblingPage, ServicesPage } = pages(() => import('./pages/ConnectionsPage'), 'ScrobblingPage', 'ServicesPage')
const { UsersPage } = pages(() => import('./pages/AdminPage'), 'UsersPage')
const { ExportPage } = pages(() => import('./pages/ExportPage'), 'ExportPage')
const { HistoryLayout, ListensPage } = pages(() => import('./pages/HistoryPage'), 'HistoryLayout', 'ListensPage')
const { TracksPage } = pages(() => import('./pages/TracksPage'), 'TracksPage')
const { ShareMixesPage } = pages(() => import('./pages/ShareMixesPage'), 'ShareMixesPage')
const { PlayCollectionPage, PlayCollectionsPage } = pages(
  () => import('./pages/PlayCollections'),
  'PlayCollectionPage',
  'PlayCollectionsPage',
)
const { PlayRadiosPage } = pages(() => import('./pages/PlayPages'), 'PlayRadiosPage')
const { AlbumPage, ArtistPage, LibraryAlbumsPage, LibraryArtistsPage, LibraryPage } = pages(
  () => import('./pages/LibraryPage'),
  'AlbumPage',
  'ArtistPage',
  'LibraryAlbumsPage',
  'LibraryArtistsPage',
  'LibraryPage',
)
const { LibraryStatsPage } = pages(() => import('./pages/LibraryStatsPage'), 'LibraryStatsPage')
const { RequestsPage } = pages(() => import('./pages/RequestsPage'), 'RequestsPage')
const { TailscalePage } = pages(() => import('./pages/TailscalePage'), 'TailscalePage')
const { OtherServersPage } = pages(() => import('./pages/OtherServersPage'), 'OtherServersPage')
const { MetadataSettingsPage } = pages(() => import('./pages/MetadataSettingsPage'), 'MetadataSettingsPage')
const { SonicPage } = pages(() => import('./pages/SonicPage'), 'SonicPage')
const { LyricsPage } = pages(() => import('./pages/LyricsPage'), 'LyricsPage')
const { ListeningSettingsPage } = pages(() => import('./pages/ListeningSettingsPage'), 'ListeningSettingsPage')
const { LivePage } = pages(() => import('./pages/LivePage'), 'LivePage')
const { GameSettingsPage } = pages(() => import('./pages/GameSettingsPage'), 'GameSettingsPage')
const { GigsPage } = pages(() => import('./pages/GigsPage'), 'GigsPage')
const { MapPage } = pages(() => import('./pages/MapPage'), 'MapPage')
const { PlaylistEditorPage, PlaylistSongsPage, PlaylistsPage } = pages(
  () => import('./pages/PlaylistsPage'),
  'PlaylistEditorPage',
  'PlaylistSongsPage',
  'PlaylistsPage',
)
const { PlaylistImagesPage } = pages(() => import('./pages/PlaylistImagesPage'), 'PlaylistImagesPage')
const { ProfilePage } = pages(() => import('./pages/ProfilePage'), 'ProfilePage')
const { RatingsPage } = pages(() => import('./pages/RatingsPage'), 'RatingsPage')
const { RediscoverPage } = pages(() => import('./pages/RediscoverPage'), 'RediscoverPage')
const { PlayRediscoverPage } = pages(() => import('./pages/PlayRediscover'), 'PlayRediscoverPage')
const { ReleasesPage } = pages(() => import('./pages/ReleasesPage'), 'ReleasesPage')
const { RewindPage } = pages(() => import('./pages/RewindPage'), 'RewindPage')
const { ScoresPage } = pages(() => import('./pages/ScoresPage'), 'ScoresPage')
const { TastePage } = pages(() => import('./pages/TastePage'), 'TastePage')
const { CommonSettingsPage, PlayerSettingsPage } = pages(() => import('./pages/SettingsTabs'), 'CommonSettingsPage', 'PlayerSettingsPage')
const { AboutPage } = pages(() => import('./pages/AboutPage'), 'AboutPage')
const { SharePage } = pages(() => import('./pages/SharePage'), 'SharePage')
const { MixTapeMakerPage } = pages(() => import('./pages/MixTapeMaker'), 'MixTapeMakerPage')
const { StationEditorPage } = pages(() => import('./pages/StationEditor'), 'StationEditorPage')
const { JobsPage } = pages(() => import('./pages/JobsPage'), 'JobsPage')
const { NewMusicSettingsPage } = pages(() => import('./pages/NewMusicSettingsPage'), 'NewMusicSettingsPage')
const { FilesSettingsPage, FontsSettingsPage, LibrarySettingsPage, SettingsLayout } = pages(
  () => import('./pages/SettingsPage'),
  'FilesSettingsPage',
  'FontsSettingsPage',
  'LibrarySettingsPage',
  'SettingsLayout',
)
const { StatsPage } = pages(() => import('./pages/StatsPage'), 'StatsPage')
const { DiscoverPage } = pages(() => import('./pages/DiscoverPage'), 'DiscoverPage')
const { TagEditingPage } = pages(() => import('./pages/TagEditingPage'), 'TagEditingPage')
const { TagPage } = pages(() => import('./pages/TagPage'), 'TagPage')
const { TvPage } = pages(() => import('./pages/TvPage'), 'TvPage')

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      // Don't retry client errors (401/403/404...), only network/server hiccups.
      retry: (count, error) => !(error instanceof ApiError && error.status < 500) && count < 2,
      refetchOnWindowFocus: false,
    },
  },
})

const router = createBrowserRouter([
  { path: '/login', element: <LoginPage /> },
  // A public link's page: outside the app, without logging in.
  { path: '/s/:token', element: <SharePage /> },
  { path: '/login/callback', element: <LoginCallbackPage /> },
  // An invite or reset link: a new account, or a new password.
  { path: '/invite/:token', element: <InvitePage /> },
  // The TV window: what the player in another window plays, big, for a TV.
  { path: '/tv', element: <TvPage /> },
  {
    element: <Layout />,
    children: [
      { index: true, element: <HomePage /> },
      {
        path: 'library',
        element: <LibraryLayout />,
        children: [
          // Library
          { index: true, element: <LibraryPage /> },
          { path: 'artists', element: <LibraryArtistsPage /> },
          { path: 'albums', element: <LibraryAlbumsPage /> },
          { path: 'playlists', element: <PlaylistsPage /> },
          { path: 'playlists/new', element: <PlaylistEditorPage /> },
          { path: 'playlists/:id', element: <PlaylistEditorPage /> },
          { path: 'playlists/:id/songs', element: <PlaylistSongsPage /> },
          { path: 'stats', element: <LibraryStatsPage /> },
          { path: 'rate', element: <RatePage /> },
          // Edit
          { path: 'edit/artist-pics', element: <ArtworkPage /> },
          { path: 'edit/album-covers', element: <ArtworkPage /> },
          { path: 'edit/tags', element: <TagEditingPage /> },
          { path: 'edit/lyrics', element: <LyricsPage /> },
          // Explore
          { path: 'releases', element: <ReleasesPage part="new" /> },
          { path: 'releases/upcoming', element: <ReleasesPage part="upcoming" /> },
          { path: 'releases/missing', element: <ReleasesPage part="missing" /> },
          { path: 'discover', element: <DiscoverPage /> },
          { path: 'requests', element: <RequestsPage /> },
          // Old addresses (bookmarks).
          { path: 'artwork', element: <Navigate to="/library/edit/artist-pics" replace /> },
          { path: 'artwork/albums', element: <Navigate to="/library/edit/album-covers" replace /> },
          { path: 'tag-editing', element: <Navigate to="/library/edit/tags" replace /> },
          { path: 'lyrics', element: <Navigate to="/library/edit/lyrics" replace /> },
        ],
      },
      { path: 'play', element: <PlayHomePage /> },
      { path: 'play/tracks', element: <TracksPage /> },
      { path: 'play/share', element: <ShareMixesPage /> },
      { path: 'play/collections', element: <PlayCollectionsPage /> },
      { path: 'play/collections/:key', element: <PlayCollectionPage /> },
      { path: 'play/radios', element: <PlayRadiosPage /> },
      { path: 'play/rediscover', element: <PlayRediscoverPage /> },
      { path: 'play/radios/:id', element: <StationEditorPage /> },
      { path: 'play/mixtape/:id', element: <MixTapeMakerPage /> },
      { path: 'play/mixtape/saved/:mix', element: <MixTapeMakerPage /> },
      { path: 'library/artists/:key', element: <ArtistPage /> },
      { path: 'library/albums/:key', element: <AlbumPage /> },
      { path: 'library/tags/:id', element: <TagPage /> },
      {
        path: 'gigs',
        element: <GigsLayout />,
        children: [
          { index: true, element: <LivePage /> },
          { path: 'been-to', element: <GigsPage /> },
        ],
      },
      {
        path: 'history',
        element: <HistoryLayout />,
        children: [
          { index: true, element: <StatsPage /> },
          { path: 'scrobbles', element: <ListensPage /> },
          { path: 'listens', element: <Navigate to="/history/scrobbles" replace /> },
          { path: 'map', element: <MapPage /> },
          { path: 'taste', element: <TastePage /> },
          { path: 'rediscover', element: <RediscoverPage /> },
          { path: 'gigs', element: <Navigate to="/gigs/been-to" replace /> },
          { path: 'ratings', element: <RatingsPage /> },
          { path: 'scores', element: <ScoresPage /> },
          { path: 'rewind', element: <RewindPage /> },
        ],
      },
      // Old addresses (bookmarks, an installed app's start page).
      { path: 'rate', element: <Navigate to="/library/rate" replace /> },
      { path: 'artwork', element: <Navigate to="/library/edit/artist-pics" replace /> },
      { path: 'playlists', element: <PlaylistRedirect /> },
      { path: 'playlists/new', element: <Navigate to="/library/playlists/new" replace /> },
      { path: 'playlists/:id', element: <PlaylistRedirect /> },
      { path: 'live', element: <Navigate to="/gigs" replace /> },
      {
        path: 'settings',
        element: <SettingsLayout />,
        children: [
          { index: true, element: <CommonSettingsPage /> },
          { path: 'common', element: <Navigate to="/settings" replace /> },
          { path: 'common/:part', element: <CommonSettingsPage /> },
          { path: 'player', element: <PlayerSettingsPage /> },
          { path: 'player/:part', element: <PlayerSettingsPage /> },
          { path: 'player/:part/:sub', element: <PlayerSettingsPage /> },
          { path: 'about', element: <AboutPage /> },
          { path: 'listening', element: <ListeningSettingsPage /> },
          { path: 'scrobbling', element: <ScrobblingPage /> },
          { path: 'services', element: <ServicesPage /> },
          { path: 'services/:kind', element: <ServicesPage /> },
          { path: 'users', element: <UsersPage /> },
          { path: 'connections', element: <Navigate to="/settings/scrobbling" replace /> },
          { path: 'export', element: <ExportPage /> },
          { path: 'export/:part', element: <ExportPage /> },
          { path: 'appearance', element: <Navigate to="/profile" replace /> },
          { path: 'artwork', element: <Navigate to="/settings/fonts/offered" replace /> },
          { path: 'fonts', element: <FontsSettingsPage /> },
          { path: 'fonts/:part', element: <FontsSettingsPage /> },
          { path: 'files', element: <FilesSettingsPage /> },
          { path: 'files/:part', element: <FilesSettingsPage /> },
          { path: 'new-music', element: <NewMusicSettingsPage /> },
          { path: 'playlist-images', element: <PlaylistImagesPage /> },
          { path: 'game', element: <GameSettingsPage /> },
          { path: 'jobs', element: <JobsPage /> },
          { path: 'library', element: <LibrarySettingsPage /> },
          { path: 'tailscale', element: <TailscalePage /> },
          { path: 'other-servers', element: <OtherServersPage /> },
          { path: 'metadata', element: <MetadataSettingsPage /> },
          { path: 'sonic', element: <SonicPage /> },
          { path: 'admin', element: <Navigate to="/settings" replace /> },
        ],
      },
      { path: 'admin', element: <Navigate to="/settings" replace /> },
      { path: 'profile', element: <ProfilePage /> },
      { path: '*', element: <NotFoundPage /> },
    ],
  },
])

registerServiceWorker()
// (The equaliser keeps one per output, where the output's name is known.)
followOutput()
loadTheRest()
// (In the desktop app: the tray, notifications and shortcuts. In a browser it does nothing.)
connectNative(queryClient)

function Waiting() {
  return (
    <div className="flex min-h-dvh items-center justify-center">
      <Spinner large />
    </div>
  )
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      {/* (For the pages outside the frame; inside it, Layout waits around its own page.) */}
      <Suspense fallback={<Waiting />}>
        <RouterProvider router={router} />
      </Suspense>
      <TitleTips />
    </QueryClientProvider>
  </StrictMode>,
)
