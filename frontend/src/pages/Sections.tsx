import { Link, Navigate, NavLink, Outlet, useLocation, useParams } from 'react-router'
import { usePlayMode } from '../player/mode'
import { useActiveLibrary } from '../api/library'
import { useShowShared } from '../api/hooks'
import { useSharedLibraries } from '../api/federation'
import { Select } from '../components/Select'
import { TabNav } from '../components/TabNav'
import { NewButton } from '../components/NewButton'
import { PageTitle } from '../components/ui'
import type { Schemas } from '../api/client'

/** A page under Library, Edit or Explore. `help`: what it's for, a tooltip on its name. */
type LibraryPageLink = { to: string; label: string; end?: boolean; owners?: boolean; help?: string }
type LibraryGroup = { label: string; owners?: boolean; pages: LibraryPageLink[] }

/** Library's three main tabs and the pages under each (server owners: Edit, and Discover). */
const LIBRARY_GROUPS: LibraryGroup[] = [
  {
    label: 'Library',
    pages: [
      { to: '/library/artists', label: 'Artists' },
      { to: '/library/albums', label: 'Albums' },
      {
        to: '/library/playlists',
        label: 'Playlists',
        help: 'Playlists built from artists, tracks, and genres, saved to the library under your own account.',
      },
      {
        to: '/library/collections',
        label: 'Collections',
        help: 'Albums, artists or tracks picked by hand, in an order. Everyone using the library sees them; whoever made one can change it.',
      },
      { to: '/library/stats', label: 'Stats' },
      { to: '/library/rate', label: 'Rate' },
    ],
  },
  {
    label: 'Edit',
    owners: true,
    pages: [
      {
        to: '/library/edit/artist-pics',
        label: 'Artist pics',
        help: 'Replace artist photos with logos. Changes are saved for everyone using the library.',
      },
      {
        to: '/library/edit/album-covers',
        label: 'Album covers',
        help: 'Find albums without a cover or with a blurry one, and replace them from Deezer, iTunes, the Cover Art Archive, Tidal, fanart.tv or the web. Changes are saved for everyone using the library.',
      },
      {
        to: '/library/edit/tags',
        label: 'Tags',
        help: "Every tag in the music files, by album or by folder. Albums whose files don't match the library, have no MusicBrainz release ID, or are missing tags come first, to look up on MusicBrainz, rename or give lyrics in bulk. Every edit can be undone under History.",
      },
      { to: '/library/edit/lyrics', label: 'Lyrics' },
    ],
  },
  {
    label: 'Explore',
    pages: [
      { to: '/library/releases', label: 'New releases', end: true },
      { to: '/library/releases/upcoming', label: 'Upcoming releases' },
      {
        to: '/library/discover',
        label: 'Discover',
        owners: true,
        help: "Artists you don't have yet that are said to be similar to the ones you do. The more of your artists they're like, the higher they come; your own listens to them (scrobbles count too) break ties.",
      },
      { to: '/library/releases/missing', label: 'Missing' },
      { to: '/library/requests', label: 'Requests' },
    ],
  },
]

/** With libraries shared with you: everything as one library, only your own music, or one
 * friend's library on its own. */
function SharedView({ server }: { server: Schemas['LibraryOut'] }) {
  const show = useShowShared(server.id)
  const shared = useSharedLibraries()
  if (!server.shared || server.shared === 'none') return null
  const friends = (shared.data?.libraries ?? []).filter((l) => l.accepted)
  const current = server.shared === 'mine' ? 'mine' : server.shared_friend != null ? `friend-${server.shared_friend}` : 'all'
  // (The choice shows at once; the answer settles it.)
  const asked = show.variables
  const value = show.isPending && asked ? (!asked.shown ? 'mine' : asked.friend != null ? `friend-${asked.friend}` : 'all') : current
  return (
    <Select
      label="Whose music"
      size="sm"
      value={value}
      options={[
        { value: 'all', label: 'Everything' },
        { value: 'mine', label: 'Only mine' },
        ...friends.map((f) => ({ value: `friend-${f.peer_id}`, label: f.server, group: 'Friends' })),
      ]}
      onChange={(v) => {
        if (v === value) return
        if (v === 'all') show.mutate({ shown: true })
        else if (v === 'mine') show.mutate({ shown: false })
        else show.mutate({ shown: true, friend: Number(v.slice('friend-'.length)) })
      }}
    />
  )
}

/** Library: three main tabs (Library, Edit, Explore) with the server picker at the end of their
 * row, and the chosen one's pages on a row of their own below. No page title: the header's
 * Library is enough (the page's name is there for screen readers). */
export function LibraryLayout() {
  const { active } = useActiveLibrary()
  const { pathname } = useLocation()
  const play = usePlayMode()
  // Rate fills a phone's screen on its own (see Layout), so the tabs step aside.
  const focus = pathname === '/library/rate'
  const owner = Boolean(active?.is_owner)
  const groups = LIBRARY_GROUPS.filter((g) => owner || !g.owners).map((g) => ({
    ...g,
    pages: g.pages.filter((p) => owner || !p.owners),
  }))
  const path = pathname.replace(/\/$/, '')
  const within = (p: LibraryPageLink) => path === p.to || (!p.end && path.startsWith(`${p.to}/`))
  // The page the address is on (the most specific one), and so its group.
  const here = groups
    .flatMap((g) => g.pages.map((p) => ({ group: g, page: p })))
    .filter(({ page }) => within(page))
    .sort((a, b) => b.page.to.length - a.page.to.length)[0]
  const current = here?.group ?? groups[0]
  // In Play mode, its own nav is enough: no library tabs over its albums and artists.
  if (play) {
    return (
      <>
        <PageTitle action={path === '/library/playlists' ? <NewButton to="/library/playlists/new" label="New playlist" /> : undefined}>
          {path.startsWith('/library/artists')
            ? 'Artists'
            : path.startsWith('/library/playlists')
              ? 'Playlists'
              : path.startsWith('/library/collections')
                ? 'Collections'
                : 'Albums'}
        </PageTitle>
        <Outlet />
      </>
    )
  }
  const pill = ({ isActive }: { isActive: boolean }) =>
    `shrink-0 rounded-lg px-3 py-1.5 text-sm font-medium ${isActive ? 'pop-on bg-surface-2 text-text' : 'text-muted hover:text-text'}`
  return (
    <>
      <h1 className="sr-only">{here ? here.page.label : 'Library'}</h1>
      <div className={focus ? 'max-md:hidden' : ''}>
        <div className="pop-tabs flex items-end justify-between gap-3 border-b border-border">
          <nav aria-label="Library" className="no-scrollbar flex gap-6 overflow-x-auto whitespace-nowrap">
            {groups.map((g) => {
              const on = g === current
              return (
                <Link
                  key={g.label}
                  to={g.pages[0].to}
                  aria-current={on ? 'true' : undefined}
                  className={`border-b-2 px-1 pb-2 text-[15px] font-semibold ${
                    on ? 'border-accent text-text' : 'border-transparent text-muted hover:text-text'
                  }`}
                >
                  {g.label}
                </Link>
              )
            })}
          </nav>
          {active && (
            <div className="mb-1.5 flex shrink-0 items-center gap-2">
              <SharedView server={active} />
            </div>
          )}
        </div>
        <nav
          aria-label={`${current.label} pages`}
          className="pop-room no-scrollbar mb-6 mt-2.5 flex gap-1 overflow-x-auto whitespace-nowrap"
        >
          {current.pages.map((p) => (
            <NavLink key={p.to} to={p.to} end={p.end} title={p.help} className={pill}>
              {p.label}
            </NavLink>
          ))}
        </nav>
      </div>
      <Outlet />
    </>
  )
}

/** Gigs: the ones coming up near you, and the ones you went to. */
export function GigsLayout() {
  return (
    <>
      <PageTitle>Gigs</PageTitle>
      <TabNav
        label="Gigs"
        tabs={[
          { to: '/gigs', label: 'Upcoming', end: true, help: 'Upcoming gigs near you by the artists you listen to most.' },
          { to: '/gigs/been-to', label: 'Been to' },
        ]}
      />
      <Outlet />
    </>
  )
}

/** Old addresses lead to the new ones (bookmarks, the installed app's start page). */
export function PlaylistRedirect() {
  const { id } = useParams()
  return <Navigate to={id ? `/library/playlists/${id}` : '/library/playlists'} replace />
}
