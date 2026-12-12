import { errorMessage } from '../api/client'
import { useOpenAnalysis, useOpenNetwork, useSetOpenAnalysis } from '../api/federation'
import { formatCount } from '../format'
import { SwitchRow } from './Switch'
import { Badge, Card, Help, Notice, Spinner } from './ui'

/** What each kind of numbers is for, in words. */
const KINDS: Record<string, string> = { effnet_track: 'what sounds alike', clap: 'the dials and the map' }

const models = (of: Record<string, string>) =>
  Object.entries(of)
    .map(([kind, model]) => `${model} (${KINDS[kind] ?? kind})`)
    .join(' · ')

/**
 * Sound analysis over the open network: analysing a library takes days, so servers that have
 * done it give what they worked out to servers holding the same recordings. Which ways of
 * analysing are on offer among the servers with standing here, how much this server has taken,
 * and whether it gives and takes. Shown while this server takes part.
 */
export function OpenAnalysisCard({ className = '' }: { className?: string }) {
  const open = useOpenNetwork()
  const found = useOpenAnalysis(open.data?.on === true)
  const set = useSetOpenAnalysis()
  if (!open.data?.on) return null
  if (found.isPending) return <Spinner />
  if (found.isError) return <Notice tone="error">{errorMessage(found.error)}</Notice>
  const now = found.data
  return (
    <Card
      title="Sound analysis"
      help="Analysing a library takes days. Servers that have done it give what they worked out for a recording to servers that hold it too, so sounds like, radios, the dials and levelling work long before your own analyser gets there, or with no analyser at all."
      className={className}
    >
      <div className="space-y-3 text-sm">
        <p>
          {now.taken > 0
            ? `${formatCount(now.taken)} ${now.taken === 1 ? 'track here goes' : 'tracks here go'} by an analysis another server gave, until your own analyser has heard ${now.taken === 1 ? 'it' : 'them'}.`
            : 'No track here goes by another server’s analysis.'}{' '}
          {now.wanted > 0 && `${formatCount(now.wanted)} recordings here haven’t been analysed yet.`}
        </p>
        {now.version > 0 && <p className="text-muted">{`This server goes by ${models(now.models)}.`}</p>}
        <div>
          <p className="font-medium">
            <Help text="The ways of analysing that servers with standing here have to give. A server’s word counts once it has earned standing.">
              On offer
            </Help>
          </p>
          {now.offers.length === 0 ? (
            <p className="text-muted">No server with standing here says it has an analysis to give yet.</p>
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
        <SwitchRow
          className="border-t border-border pt-3"
          label="Take other servers’ analysis"
          help="Asked of servers with standing here, for recordings this library has and hasn’t analysed. The server asked learns which recordings those are. Your own analyser’s results take their place as it gets to them, and what was given is checked against them."
          on={now.take}
          onChange={(on) => set.mutate({ take: on })}
          disabled={set.isPending}
        />
        <SwitchRow
          label="Give this server’s analysis"
          help="Servers of the open network may ask for what your analyser worked out about a recording: measurements, styles and the numbers tracks are compared by. Never the music, and only what was analysed here."
          on={now.give}
          onChange={(on) => set.mutate({ give: on })}
          disabled={set.isPending}
        />
        {set.isError && <Notice tone="error">{errorMessage(set.error)}</Notice>}
      </div>
    </Card>
  )
}
