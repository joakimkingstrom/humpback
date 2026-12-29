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
import { IntroGamePage, RatePage } from './pages/RatePage'
import { LoginCallbackPage, LoginPage } from './pages/LoginPage'
import { PairLinkPage } from './pages/PairLinkPage'
import { AppSignInPage } from './pages/AppSignInPage'
import { InvitePage } from './pages/InvitePage'
import { GigsLayout, LibraryLayout, PlaylistRedirect } from './pages/Sections'
import { RatingScaleProvider } from './components/RatingScaleProvider'
import { TitleTips } from './components/Tooltip'
import { Spinner } from './components/ui'
import { loadTheRest, pages } from './lazyPages'

// Every other page comes when it's first opened, or in the background once the app is up
// (lazyPages). In the first download: the frame, signing in, and the pages people land on
// (home, Play's home, and Rate, the installed app's start page).
const { ArtworkPage } = pages(() => import('./pages/ArtworkPage'), 'ArtworkPage')
const { HistoryLayout, ListensPage } = pages(() => import('./pages/HistoryPage'), 'HistoryLayout', 'ListensPage')
const { TracksPage } = pages(() => import('./pages/TracksPage'), 'TracksPage')
const { ShareMixesPage } = pages(() => import('./pages/ShareMixesPage'), 'ShareMixesPage')
const { PlayRadiosPage } = pages(() => import('./pages/PlayPages'), 'PlayRadiosPage')
const { GamesPage } = pages(() => import('./pages/GamesPage'), 'GamesPage')
const { AlbumPage, ArtistPage, LibraryAlbumsPage, LibraryArtistsPage, LibraryPage } = pages(
  () => import('./pages/LibraryPage'),
  'AlbumPage',
  'ArtistPage',
  'LibraryAlbumsPage',
  'LibraryArtistsPage',
  'LibraryPage',
)
const { LibraryStatsPage } = pages(() => import('./pages/LibraryStatsPage'), 'LibraryStatsPage')
const { ServerStatsPage } = pages(() => import('./pages/ServerStatsPage'), 'ServerStatsPage')
const { MyLibraryPage } = pages(() => import('./pages/MyLibraryPage'), 'MyLibraryPage')
const { SoniversePage } = pages(() => import('./pages/SoniversePage'), 'SoniversePage')
const { RequestsPage } = pages(() => import('./pages/RequestsPage'), 'RequestsPage')
const { LyricsPage } = pages(() => import('./pages/LyricsPage'), 'LyricsPage')
const { LivePage } = pages(() => import('./pages/LivePage'), 'LivePage')
const { GigsPage } = pages(() => import('./pages/GigsPage'), 'GigsPage')
const { MapPage } = pages(() => import('./pages/MapPage'), 'MapPage')
const { PlaylistEditorPage, PlaylistSongsPage, PlaylistsPage } = pages(
  () => import('./pages/PlaylistsPage'),
  'PlaylistEditorPage',
  'PlaylistSongsPage',
  'PlaylistsPage',
)
const { CollectionPage, CollectionsPage } = pages(() => import('./pages/CollectionsPage'), 'CollectionPage', 'CollectionsPage')
const { RatingsPage } = pages(() => import('./pages/RatingsPage'), 'RatingsPage')
const { RediscoverPage } = pages(() => import('./pages/RediscoverPage'), 'RediscoverPage')
const { PlayRediscoverPage } = pages(() => import('./pages/PlayRediscover'), 'PlayRediscoverPage')
const { ReleasesPage } = pages(() => import('./pages/ReleasesPage'), 'ReleasesPage')
const { RewindPage } = pages(() => import('./pages/RewindPage'), 'RewindPage')
const { ScoresPage } = pages(() => import('./pages/ScoresPage'), 'ScoresPage')
const { TastePage } = pages(() => import('./pages/TastePage'), 'TastePage')
const { BroadcastPage } = pages(() => import('./pages/BroadcastPage'), 'BroadcastPage')
const { SharePage } = pages(() => import('./pages/SharePage'), 'SharePage')
const { MixTapeMakerPage } = pages(() => import('./pages/MixTapeMaker'), 'MixTapeMakerPage')
const { StationEditorPage } = pages(() => import('./pages/StationEditor'), 'StationEditorPage')
const { SettingsLayout } = pages(() => import('./pages/SettingsLayout'), 'SettingsLayout')
const { StatsPage } = pages(() => import('./pages/StatsPage'), 'StatsPage')
const { DiscoverPage } = pages(() => import('./pages/DiscoverPage'), 'DiscoverPage')
const { TagEditingPage } = pages(() => import('./pages/TagEditingPage'), 'TagEditingPage')
const { TagPage } = pages(() => import('./pages/TagPage'), 'TagPage')
const { TvPage } = pages(() => import('./pages/TvPage'), 'TvPage')
const { MiniPage } = pages(() => import('./pages/MiniPage'), 'MiniPage')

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
  // A broadcast's page: what someone's playing right now, without logging in.
  { path: '/live/:token', element: <BroadcastPage /> },
  { path: '/login/callback', element: <LoginCallbackPage /> },
  // An invite or reset link: a new account, or a new password.
  { path: '/invite/:token', element: <InvitePage /> },
  // A pairing link opened in a browser: it's for a server, so this says what to do with it.
  { path: '/pair/:token', element: <PairLinkPage /> },
  // The desktop app's sign-in, in a browser (where passkeys work): the code goes back to the app.
  { path: '/app-sign-in', element: <AppSignInPage /> },
  // The TV window: what the player in another window plays, big, for a TV.
  { path: '/tv', element: <TvPage /> },
  // The mini window: just Now playing, for the player in the window that opened it.
  { path: '/mini', element: <MiniPage /> },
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
          { path: 'collections', element: <CollectionsPage /> },
          { path: 'collections/:id', element: <CollectionPage /> },
          { path: 'stats', element: <LibraryStatsPage /> },
          { path: 'soniverse', element: <SoniversePage /> },
          { path: 'mine', element: <MyLibraryPage /> },
          { path: 'rate', element: <RatePage /> },
          // Edit
          { path: 'edit/artist-pics', element: <ArtworkPage /> },
          { path: 'edit/album-covers', element: <ArtworkPage /> },
          { path: 'edit/tags', element: <TagEditingPage /> },
          { path: 'edit/tags/history', element: <TagEditingPage /> },
          { path: 'edit/tags/unknown', element: <TagEditingPage /> },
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
      { path: 'play/radios', element: <PlayRadiosPage /> },
      { path: 'play/rediscover', element: <PlayRediscoverPage /> },
      { path: 'play/games', element: <GamesPage /> },
      { path: 'play/games/intro', element: <IntroGamePage /> },
      { path: 'play/radios/:id', element: <StationEditorPage /> },
      { path: 'play/mixtape/:id', element: <MixTapeMakerPage /> },
      { path: 'play/mixtape/saved/:mix', element: <MixTapeMakerPage /> },
      { path: 'library/artists/:key', element: <ArtistPage /> },
      { path: 'library/albums/:key', element: <AlbumPage /> },
      { path: 'library/tags/:id', element: <TagPage /> },
      { path: 'server', element: <ServerStatsPage /> },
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
      // (Every settings page, and the addresses they had before: pages/SettingsLayout.)
      { path: 'settings/*', element: <SettingsLayout /> },
      { path: 'admin', element: <Navigate to="/settings" replace /> },
      { path: 'profile', element: <Navigate to="/settings/you/profile" replace /> },
      { path: '*', element: <NotFoundPage /> },
    ],
  },
])

registerServiceWorker()
// (The equaliser keeps one per output, where the output's name is known.)
followOutput()
loadTheRest()
// (In the desktop app: the tray, notifications and shortcuts. In a browser it does nothing. Not in
// the mini window, which only shows what the window that plays does.)
if (window.location.pathname !== '/mini') connectNative(queryClient, (path) => void router.navigate(path))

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
      <RatingScaleProvider>
        <Suspense fallback={<Waiting />}>
          <RouterProvider router={router} />
        </Suspense>
      </RatingScaleProvider>
      <TitleTips />
    </QueryClientProvider>
  </StrictMode>,
)
