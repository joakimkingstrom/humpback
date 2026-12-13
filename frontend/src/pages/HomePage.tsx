import { Link } from 'react-router'
import { errorMessage } from '../api/client'
import { useMe, useLibraries } from '../api/hooks'
import { useActiveLibrary } from '../api/library'
import { LatestRatings, OnThisDay, RecentlyAdded, TopThisMonth, UpcomingGigs, YourListening } from '../components/HomeSections'
import { SyncPanel } from '../components/library'
import { StatusCard } from '../components/StatusCard'
import { Card, Notice, PageTitle, Spinner } from '../components/ui'
import { LibrariesPage } from './LibrariesPage'

export function HomePage() {
  const { data: me } = useMe()
  const servers = useLibraries()
  const { active } = useActiveLibrary()
  const libraryServer = active && active.music_section_keys.length > 0 ? active : null

  if (servers.isPending) return <Spinner />
  if (servers.isError) return <Notice tone="error">{errorMessage(servers.error)}</Notice>
  if (servers.data.length === 0) return <LibrariesPage firstRun />

  const needsLibrary = servers.data.some((s) => s.music_section_keys.length === 0)

  return (
    <>
      <PageTitle help="Your music at a glance.">Hi {me?.username}</PageTitle>

      {needsLibrary && (
        <div className="mb-4">
          <Notice tone="warn">
            Pick a music library for each server in{' '}
            <Link className="underline" to="/settings/common/library/folders">
              Settings
            </Link>
            .
          </Notice>
        </div>
      )}

      <div className="grid gap-4 md:grid-cols-2 [&>*]:min-w-0">
        <div className="md:col-span-2">
          <YourListening libraryId={libraryServer?.id ?? null} />
        </div>
        <TopThisMonth libraryId={libraryServer?.id ?? null} />
        {libraryServer && <RecentlyAdded libraryId={libraryServer.id} />}
        <UpcomingGigs libraryId={libraryServer?.id ?? null} />
        {libraryServer && <LatestRatings libraryId={libraryServer.id} />}
        {/* Above the library. */}
        <OnThisDay libraryId={libraryServer?.id ?? null} />
        {servers.data
          .filter((s) => s.music_section_keys.length > 0)
          .map((s) => (
            <Card
              key={s.id}
              title={servers.data.length > 1 ? `Library · ${s.name}` : 'Library'}
              action={
                <Link to="/library/artists" className="text-sm text-accent">
                  Browse
                </Link>
              }
              className="md:col-span-2"
            >
              <SyncPanel libraryId={s.id} />
            </Card>
          ))}
        <div className="md:col-span-2">
          <StatusCard />
        </div>
      </div>
    </>
  )
}

export function NotFoundPage() {
  return (
    <>
      <PageTitle>Not found</PageTitle>
      <Link to="/" className="text-accent">
        Back home
      </Link>
    </>
  )
}
