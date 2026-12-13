import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { api, errorMessage, unwrap, type Schemas } from '../api/client'
import { Mark } from '../components/Mark'
import { TourButtons } from '../components/Tour'
import { Button, Card, Columns, Notice } from '../components/ui'
import { formatDate } from '../format'

/** Settings → About: what Humpback is, the version running, the release notes, and a
 * check for a newer release (asked of GitHub). */
export function AboutPage() {
  const about = useQuery({ queryKey: ['about'], queryFn: () => unwrap(api.GET('/api/about')), staleTime: Infinity })
  const [latest, setLatest] = useState<Schemas['LatestReleaseOut'] | null>(null)
  const [checking, setChecking] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const check = async () => {
    setChecking(true)
    setError(null)
    try {
      setLatest(await unwrap(api.GET('/api/about/latest', { params: { query: { fresh: true } } })))
    } catch (e) {
      setError(errorMessage(e))
    } finally {
      setChecking(false)
    }
  }
  const a = about.data
  const channel =
    a?.channel === 'staging' ? 'a staging build (changes on their way to a release)' : a?.channel === 'dev' ? 'a development build' : null
  return (
    <div className="space-y-4">
      <Card>
        <div className="flex items-start gap-4">
          <Mark className="size-14 shrink-0" />
          <div className="min-w-0 space-y-2 text-sm">
            <h2 className="font-display text-2xl font-bold tracking-tight">Humpback</h2>
            <p className="text-muted">
              A self-hosted music server and player for your music library: explore it (your history, stats, gigs, tags, lyrics and
              artwork), and play it, with radios and DJs, smooth fades, karaoke, casting, and mix tapes to give away.
            </p>
          </div>
        </div>
      </Card>
      <Columns
        left={
          <Card title="Version">
            <div className="space-y-4 text-sm">
              <div className="flex flex-wrap items-baseline justify-between gap-3">
                <span>
                  <span className="font-display text-xl font-bold tabular-nums">{a?.version ?? '…'}</span>
                  {channel && <span className="ml-2 text-muted">{channel}</span>}
                </span>
                {a && (
                  <a href={a.releases_url} target="_blank" rel="noreferrer" className="text-accent hover:underline">
                    Release notes
                  </a>
                )}
              </div>
              <div className="flex flex-wrap items-center gap-3">
                <Button busy={checking} onClick={() => void check()}>
                  Check for a newer version
                </Button>
                {latest &&
                  (latest.newer ? (
                    <span>
                      <b className="font-semibold">{latest.version}</b> is out
                      {latest.published_at && ` (${formatDate(latest.published_at)})`}:{' '}
                      <a href={latest.url} target="_blank" rel="noreferrer" className="text-accent hover:underline">
                        what's new
                      </a>
                      . Update the container to get it.
                    </span>
                  ) : (
                    <span className="text-muted">This is the newest release ({latest.version}).</span>
                  ))}
              </div>
              {error && <Notice tone="error">{error}</Notice>}
              {a && (
                <p className="text-xs text-muted">
                  The code is on{' '}
                  <a href={a.source_url} target="_blank" rel="noreferrer" className="underline hover:text-text">
                    GitHub
                  </a>
                  {a.commit && (
                    <>
                      {' '}
                      (this build:{' '}
                      <a
                        href={`${a.source_url}/commit/${a.commit}`}
                        target="_blank"
                        rel="noreferrer"
                        className="font-mono underline hover:text-text"
                      >
                        {a.commit.slice(0, 7)}
                      </a>
                      )
                    </>
                  )}
                  . The check asks GitHub for its latest release; nothing about you is sent.
                </p>
              )}
            </div>
          </Card>
        }
        right={<TourButtons />}
      />
    </div>
  )
}
