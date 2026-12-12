import { TabNav } from '../components/TabNav'
import { Link, Outlet } from 'react-router'
import { errorMessage, type Schemas } from '../api/client'
import { SOURCES, useListens, useListenSummary } from '../api/listens'
import { ListenList } from '../components/listens'
import { Button, Card, Notice, PageTitle, Spinner } from '../components/ui'
import { formatCount, formatDate } from '../format'

function Summary({ summary }: { summary: Schemas['ListenSummary'] }) {
  const stats: [string, string][] = [
    ['Listens', formatCount(summary.total)],
    ['Since', summary.first_at ? formatDate(summary.first_at) : '–'],
    ...Object.entries(summary.by_source).map(([source, n]): [string, string] => [
      `From ${SOURCES[source as keyof typeof SOURCES] ?? source}`,
      formatCount(n),
    ]),
  ]
  return (
    <dl className="mb-6 grid grid-cols-2 gap-3 sm:grid-cols-4">
      {stats.map(([label, value]) => (
        <div key={label} className="pop-card rounded-2xl border border-border bg-surface px-4 py-3">
          <dt className="text-xs text-muted">{label}</dt>
          <dd className="font-display text-xl font-bold tabular-nums">{value}</dd>
        </div>
      ))}
    </dl>
  )
}

/** History shell: stats overview and the list of listens. */
export function HistoryLayout() {
  return (
    <>
      <PageTitle help="What you've listened to. Only you can see this.">History</PageTitle>
      <TabNav
        label="History"
        tabs={[
          { to: '/history', label: 'Overview', end: true },
          { to: '/history/scrobbles', label: 'Scrobbles' },
          { to: '/history/map', label: 'Map' },
          { to: '/history/taste', label: 'Taste' },
          {
            to: '/history/rediscover',
            label: 'Rediscover',
            help: "Tracks where your ratings and your plays disagree: either the rating is wrong, or the track is worth finding again. Change a rating here and the track leaves the list, or hide it if you'd rather not see it (it's left out of the forgotten favourites playlist too). Plays include your whole history, imports too.",
          },
          { to: '/history/ratings', label: 'Ratings' },
          { to: '/history/scores', label: 'Scores' },
          { to: '/history/rewind', label: 'Rewind' },
        ]}
      />
      <Outlet />
    </>
  )
}

export function ListensPage() {
  const summary = useListenSummary()
  const listens = useListens()

  if (summary.isPending || listens.isPending) return <Spinner />
  if (summary.isError) return <Notice tone="error">{errorMessage(summary.error)}</Notice>
  if (listens.isError) return <Notice tone="error">{errorMessage(listens.error)}</Notice>

  const items = listens.data.pages.flatMap((p) => p.items)
  return (
    <>
      {items.length === 0 ? (
        <Card>
          <p className="text-sm text-muted">
            No listens yet. What you play is added as it plays, and you can import your Last.fm or ListenBrainz history on{' '}
            <Link to="/settings/you/data/scrobbles" className="text-accent underline">
              Settings → Import &amp; Export → History
            </Link>
            .
          </p>
        </Card>
      ) : (
        <>
          <Summary summary={summary.data} />
          <ListenList items={items} deletable />
          {listens.hasNextPage && (
            <div className="mt-6 flex justify-center">
              <Button busy={listens.isFetchingNextPage} onClick={() => void listens.fetchNextPage()}>
                Load more
              </Button>
            </div>
          )}
        </>
      )}
    </>
  )
}
