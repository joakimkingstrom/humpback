import { Link, Navigate, NavLink, Outlet, useLocation, useParams } from 'react-router'
import { usePlayMode } from '../player/mode'
import { useActiveLibrary } from '../api/library'
import { WhoseMusic } from '../components/WhoseMusic'
import { TabNav } from '../components/TabNav'
import { TAB_ON } from '../components/looks'
import { PageEnter } from '../components/PageEnter'
import { useSlidingMarker } from '../components/slidingPill'
import { NewButton } from '../components/NewButton'
import { PageTitle } from '../components/ui'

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
        help: 'Albums, artists or tracks picked by hand, in an order. Everyone using the library sees them; whoever created one can change it.',
      },
      { to: '/library/stats', label: 'Stats' },
      {
        to: '/library/soniverse',
        label: 'Soniverse',
        help: 'Your artists placed by what they sound like, in 3D or 2D: the ones that sound alike sit together.',
      },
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
        help: 'Every tag in the music files, by album or by folder. Albums that need attention come first: files that don’t match the library, no MusicBrainz release ID, or missing tags. Look them up, rename them, or add lyrics in bulk. Undo any edit under History.',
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
        help: 'Artists you don’t have yet that are similar to ones you do. The more of your artists they resemble, the higher they rank. Your own scrobbles of them break ties.',
      },
      { to: '/library/releases/missing', label: 'Missing' },
      { to: '/library/requests', label: 'Requests' },
    ],
  },
]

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
        <PageEnter at={path.split('/')[2]}>
          <Outlet />
        </PageEnter>
      </>
    )
  }
  const pill = ({ isActive }: { isActive: boolean }) =>
    `relative z-[1] shrink-0 rounded-lg px-3 py-1.5 text-sm font-medium transition-colors ${isActive ? 'text-text' : 'text-muted hover:text-text'}`
  return (
    <LibraryTabs
      groups={groups}
      current={current}
      here={here?.page.to}
      pill={pill}
      focus={focus}
      active={active}
      title={here ? here.page.label : 'Library'}
    />
  )
}

/** Library's two rows: the groups' tabs and the group's pages, each marked by one marker that
 * slides to the one you move to; the page under them comes in as you do. */
function LibraryTabs({
  groups,
  current,
  here,
  pill,
  focus,
  active,
  title,
}: {
  groups: LibraryGroup[]
  current: LibraryGroup
  here: string | undefined
  pill: (s: { isActive: boolean }) => string
  focus: boolean
  active: ReturnType<typeof useActiveLibrary>['active']
  title: string
}) {
  const tabs = useSlidingMarker<HTMLElement>(current.label, TAB_ON)
  const pages = useSlidingMarker<HTMLElement>(here, 'pop-on rounded-lg bg-surface-2')
  return (
    <>
      <h1 className="sr-only">{title}</h1>
      <div className={focus ? 'max-md:hidden' : ''}>
        <div className="pop-tabs flex items-end justify-between gap-3 border-b border-border">
          <nav ref={tabs.box} aria-label="Library" className="no-scrollbar relative flex gap-6 overflow-x-auto whitespace-nowrap">
            {tabs.node}
            {groups.map((g) => {
              const on = g === current
              return (
                <Link
                  key={g.label}
                  to={g.pages[0].to}
                  aria-current={on ? 'true' : undefined}
                  data-on={on || undefined}
                  className={`relative z-[1] border-b-2 border-transparent px-1 pb-2 text-[15px] font-semibold transition-colors ${
                    on ? 'text-text' : 'text-muted hover:text-text'
                  }`}
                >
                  {g.label}
                </Link>
              )
            })}
          </nav>
          {active && (
            <div className="mb-1.5 flex shrink-0 items-center gap-2">
              <WhoseMusic server={active} />
            </div>
          )}
        </div>
        <nav
          ref={pages.box}
          aria-label={`${current.label} pages`}
          className="pop-room no-scrollbar relative mb-6 mt-2.5 flex gap-1 overflow-x-auto whitespace-nowrap"
        >
          {pages.node}
          {current.pages.map((p) => (
            <NavLink key={p.to} to={p.to} end={p.end} title={p.help} className={pill}>
              {p.label}
            </NavLink>
          ))}
        </nav>
      </div>
      <PageEnter at={here}>
        <Outlet />
      </PageEnter>
    </>
  )
}

/** Gigs: the ones coming up near you, and the ones you went to. */
export function GigsLayout() {
  const { pathname } = useLocation()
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
      <PageEnter at={pathname.split('/')[2]}>
        <Outlet />
      </PageEnter>
    </>
  )
}

/** Old addresses lead to the new ones (bookmarks, the installed app's start page). */
export function PlaylistRedirect() {
  const { id } = useParams()
  return <Navigate to={id ? `/library/playlists/${id}` : '/library/playlists'} replace />
}
