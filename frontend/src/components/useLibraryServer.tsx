import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { errorMessage } from '../api/client'
import { useActiveServer, useSyncStatus } from '../api/library'
import { Button, Card, Notice, Spinner } from './ui'
import { openGetStarted } from '../getStarted'

/** Resolves the active server, or explains why the library can't be shown yet. */
export function useLibraryServer() {
  const { servers, active } = useActiveServer()
  const sync = useSyncStatus(active?.id ?? null)
  let blocker: ReactNode = null
  if (servers.isPending || (active && sync.isPending)) blocker = <Spinner />
  else if (servers.isError) blocker = <Notice tone="error">{errorMessage(servers.error)}</Notice>
  else if (!active || active.music_section_keys.length === 0)
    blocker = (
      <Card title="Get started">
        <p className="mb-4 text-sm text-muted">
          Point Humpback at your music folder: everything here works from it. (Or in{' '}
          <Link to="/settings/common/library/folders" className="underline">
            Settings
          </Link>
          .)
        </p>
        <Button variant="primary" onClick={openGetStarted}>
          Get started
        </Button>
      </Card>
    )
  else if (sync.data && sync.data.counts.tracks === 0)
    blocker = (
      <Card title="Setting up your library">
        <p className="text-sm text-muted">
          The music folder is being read: the library shows up here once that&rsquo;s done. (An admin can see how it&rsquo;s going in{' '}
          <Link to="/settings/common/library/folders" className="underline">
            Settings
          </Link>
          .)
        </p>
      </Card>
    )
  return { servers: servers.data ?? [], active, blocker }
}
