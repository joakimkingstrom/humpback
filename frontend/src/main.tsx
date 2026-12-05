import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import '@fontsource/bricolage-grotesque/600.css'
import '@fontsource/bricolage-grotesque/700.css'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { createBrowserRouter, Navigate } from 'react-router'
import { RouterProvider } from 'react-router/dom'
import { ApiError } from './api/client'
import { Layout } from './components/Layout'
import './index.css'
import { registerServiceWorker } from './online'
import { ArtworkPage } from './pages/ArtworkPage'
import { ScrobblingPage, ServicesPage } from './pages/ConnectionsPage'
import { UsersPage } from './pages/AdminPage'
import { ExportPage } from './pages/ExportPage'
import { HistoryLayout, ListensPage } from './pages/HistoryPage'
import { HomePage, NotFoundPage } from './pages/HomePage'
import { PlayHomePage } from './pages/PlayHome'
import { TracksPage } from './pages/TracksPage'
import { ShareMixesPage } from './pages/ShareMixesPage'
import { PlayCollectionPage, PlayCollectionsPage } from './pages/PlayCollections'
import { PlayRadiosPage } from './pages/PlayPages'
import { AlbumPage, ArtistPage, LibraryAlbumsPage, LibraryArtistsPage, LibraryPage } from './pages/LibraryPage'
import { LibraryStatsPage } from './pages/LibraryStatsPage'
import { RequestsPage } from './pages/RequestsPage'
import { TailscalePage } from './pages/TailscalePage'
import { LyricsPage } from './pages/LyricsPage'
import { ListeningSettingsPage } from './pages/ListeningSettingsPage'
import { LivePage } from './pages/LivePage'
import { GameSettingsPage } from './pages/GameSettingsPage'
import { GigsPage } from './pages/GigsPage'
import { MapPage } from './pages/MapPage'
import { PlaylistEditorPage, PlaylistSongsPage, PlaylistsPage } from './pages/PlaylistsPage'
import { PlaylistImagesPage } from './pages/PlaylistImagesPage'
import { RatePage } from './pages/RatePage'
import { ProfilePage } from './pages/ProfilePage'
import { RatingsPage } from './pages/RatingsPage'
import { RediscoverPage } from './pages/RediscoverPage'
import { PlayRediscoverPage } from './pages/PlayRediscover'
import { ReleasesPage } from './pages/ReleasesPage'
import { RewindPage } from './pages/RewindPage'
import { ScoresPage } from './pages/ScoresPage'
import { TastePage } from './pages/TastePage'
import { LoginCallbackPage, LoginPage } from './pages/LoginPage'
import { CommonSettingsPage, PlayerSettingsPage } from './pages/SettingsTabs'
import { AboutPage } from './pages/AboutPage'
import { SharePage } from './pages/SharePage'
import { MixTapeMakerPage } from './pages/MixTapeMaker'
import { StationEditorPage } from './pages/StationEditor'
import { JobsPage } from './pages/JobsPage'
import { NewMusicSettingsPage } from './pages/NewMusicSettingsPage'
import { FilesSettingsPage, FontsSettingsPage, LibrarySettingsPage, SettingsLayout } from './pages/SettingsPage'
import { StatsPage } from './pages/StatsPage'
import { DiscoverPage } from './pages/DiscoverPage'
import { TagEditingPage } from './pages/TagEditingPage'
import { TagPage } from './pages/TagPage'
import { GigsLayout, LibraryLayout, PlaylistRedirect } from './pages/Sections'
import { TitleTips } from './components/Tooltip'
import { TvPage } from './pages/TvPage'

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      // Don't retry client errors (401/403/404...), only network/server hiccups.
      retry: (count, error) =>
        !(error instanceof ApiError && error.status < 500) && count < 2,
      refetchOnWindowFocus: false,
    },
  },
})

const router = createBrowserRouter([
  { path: '/login', element: <LoginPage /> },
  // A public link's page: outside the app, without logging in.
  { path: '/s/:token', element: <SharePage /> },
  { path: '/login/callback', element: <LoginCallbackPage /> },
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
          { path: 'player', element: <PlayerSettingsPage /> },
          { path: 'player/:part', element: <PlayerSettingsPage /> },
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

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
      <TitleTips />
    </QueryClientProvider>
  </StrictMode>,
)
