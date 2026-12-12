import { useId } from 'react'
import { errorMessage } from '../api/client'
import { useOpenAnalysis, useOpenNetwork, useSetOpenAnalysis } from '../api/federation'
import { formatCount } from '../format'
import { Switch } from './Switch'
import { Badge, Card, Notice, Spinner } from './ui'

/** What each kind of numbers is for, in words. */
const KINDS: Record<string, string> = { effnet_track: 'what sounds alike', clap: 'the dials and the map' }

const models = (of: Record<string, string>) =>
  Object.entries(of)
    .map(([kind, model]) => `${model} (${KINDS[kind] ?? kind})`)
    .join(' · ')

/**
 * The sound analysis over the open network: analysing a library takes days, so servers that have
 * done it give what they worked out to servers holding the same recordings. Which ways of
 * analysing are on offer among the servers with standing here, how much this server has taken,
 * and whether it gives and takes. Shown while this server takes part.
 */
export function OpenAnalysisCard({ className = '' }: { className?: string }) {
  const open = useOpenNetwork()
  const found = useOpenAnalysis(open.data?.on === true)
  const set = useSetOpenAnalysis()
  const give = useId()
  const take = useId()
  if (!open.data?.on) return null
  if (found.isPending) return <Spinner />
  if (found.isError) return <Notice tone="error">{errorMessage(found.error)}</Notice>
  const now = found.data
  return (
    <Card title="The sound analysis" className={className}>
      <div className="space-y-3 text-sm">
        <p className="text-muted">
          Analysing a library takes days. Servers that have done it give what they worked out for a recording to servers that hold it too,
          so sounds like, radios, the dials and levelling work long before your own analyser gets there, or with no analyser at all.
        </p>
        <p>
          {now.taken > 0
            ? `${formatCount(now.taken)} ${now.taken === 1 ? 'track here goes' : 'tracks here go'} by an analysis another server gave, until your own analyser has heard ${now.taken === 1 ? 'it' : 'them'}.`
            : 'No track here goes by another server’s analysis.'}{' '}
          {now.wanted > 0 && `${formatCount(now.wanted)} recordings here haven’t been analysed yet.`}
        </p>
        {now.version > 0 && <p className="text-muted">{`This server goes by ${models(now.models)}.`}</p>}
        <div>
          <p className="font-medium">On offer</p>
          {now.offers.length === 0 ? (
            <p className="text-muted">
              No server with standing here says it has an analysis to give yet. A server’s word counts once it has earned standing.
            </p>
          ) : (
            <ul className="divide-y divide-border">
              {now.offers.map((offer) => (
                <li key={`${offer.version} ${models(offer.models)}`} className="flex flex-wrap items-center justify-between gap-2 py-1.5">
                  <span className="min-w-0">
                    <span className="block">{models(offer.models)}</span>
                    <span className="block text-xs text-muted">
                      {`${formatCount(offer.servers)} ${offer.servers === 1 ? 'server' : 'servers'} · ${formatCount(offer.tracks)} recordings`}
                    </span>
                  </span>
                  {offer.ours ? <Badge tone="ok">The one used here</Badge> : now.version > 0 ? <Badge>Analysed another way</Badge> : null}
                </li>
              ))}
            </ul>
          )}
        </div>
        <div className="flex items-start gap-3 border-t border-border pt-3">
          <Switch on={now.take} onChange={(on) => set.mutate({ take: on })} labelledBy={take} disabled={set.isPending} />
          <span>
            <span id={take} className="block font-medium">
              Take other servers’ analysis
            </span>
            <span className="block text-muted">
              Asked of servers with standing here, for recordings this library has and hasn’t analysed. The server asked learns which
              recordings those are. Your own analyser’s results take their place as it gets to them, and what was given is checked against
              them.
            </span>
          </span>
        </div>
        <div className="flex items-start gap-3">
          <Switch on={now.give} onChange={(on) => set.mutate({ give: on })} labelledBy={give} disabled={set.isPending} />
          <span>
            <span id={give} className="block font-medium">
              Give this server’s analysis
            </span>
            <span className="block text-muted">
              Servers of the open network may ask for what your analyser worked out about a recording: measurements, styles and the numbers
              tracks are compared by. Never the music, and only what was analysed here.
            </span>
          </span>
        </div>
        {set.isError && <Notice tone="error">{errorMessage(set.error)}</Notice>}
      </div>
    </Card>
  )
}
