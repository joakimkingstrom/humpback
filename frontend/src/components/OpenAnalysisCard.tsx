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

const DIAL_NAMES: Record<string, string> = { heavy: 'soft to heavy', energy: 'calm to energetic' }

/** What listeners taught the dials, over the network: which this server gives, and which go by
 * what other servers agree on. */
function Dials({ now }: { now: { dials_given?: string[]; dials_said?: Record<string, number>; dials_agreed?: Record<string, number> } }) {
  const said = Object.entries(now.dials_said ?? {})
  const agreed = Object.keys(now.dials_agreed ?? {})
  const given = now.dials_given ?? []
  if (said.length === 0 && given.length === 0) return null
  const named = (dials: string[]) => dials.map((d) => DIAL_NAMES[d] ?? d).join(' and ')
  return (
    <p>
      <Help text="What listeners taught a dial (which of two tracks is heavier, or more energetic) travels as the dial's direction in CLAP's numbers, never the answers or the tracks. A dial here goes by it only where servers on several unrelated networks point the same way, and only until your own answers teach it better.">
        The dials
      </Help>
      {': '}
      {agreed.length > 0
        ? `servers agree on what their listeners taught ${named(agreed)}.`
        : `${said.map(([d, n]) => `${formatCount(n)} ${n === 1 ? 'server says' : 'servers say'} what they taught ${DIAL_NAMES[d] ?? d}`).join(', ')}; not enough agree yet.`}{' '}
      {given.length > 0 && `This server gives what its listeners taught ${named(given)}.`}
    </p>
  )
}

/**
 * Sound analysis over humpback.network: analysing a library takes days, so servers that have
 * done it give what they worked out to servers holding the same recordings. Which ways of
 * analysing are on offer among the servers with standing here, how much this server has taken,
 * and whether it gives and takes. Shown while this server takes part. Taking is only there for
 * a slow machine (`offered`): a quick one's own analyser gets there sooner.
 */
export function OpenAnalysisCard({ className = '' }: { className?: string }) {
  const open = useOpenNetwork()
  const found = useOpenAnalysis(open.data?.on === true)
  const set = useSetOpenAnalysis()
  if (!open.data?.on) return null
  if (found.isPending) return <Spinner />
  if (found.isError) return <Notice tone="error">{errorMessage(found.error)}</Notice>
  const now = found.data
  const offered = now.offered !== false
  const speed = now.seconds_a_track != null ? `about ${now.seconds_a_track.toLocaleString()} seconds a track` : null
  return (
    <Card
      title="Sound analysis"
      help={
        offered
          ? 'Analysing a library takes days, or weeks on a slow machine. Servers that have done it give what they worked out for a recording to servers that hold it too, so sounds like, radios, the dials and levelling work long before your own analyser gets there.'
          : `Servers that have analysed their music give what they worked out to servers on slow machines, which would take weeks to analyse theirs. This machine analyses quickly enough on its own${speed ? ` (${speed})` : ''}, so it only gives.`
      }
      className={className}
    >
      <div className="space-y-3 text-sm">
        {(offered || now.taken > 0) && (
          <p>
            {now.taken > 0
              ? `${formatCount(now.taken)} ${now.taken === 1 ? 'track here goes' : 'tracks here go'} by an analysis another server gave, until your own analyser has heard ${now.taken === 1 ? 'it' : 'them'}.`
              : 'No track here goes by another server’s analysis.'}{' '}
            {now.wanted > 0 && `${formatCount(now.wanted)} recordings here haven’t been analysed yet.`}
          </p>
        )}
        {now.version > 0 && <p className="text-muted">{`This server goes by ${models(now.models)}.`}</p>}
        <Dials now={now} />
        {offered && (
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
        )}
        {offered && (
          <SwitchRow
            className="border-t border-border pt-3"
            label="Take other servers’ analysis"
            help={`Asked of servers with standing here, for recordings this library has and hasn’t analysed. The server asked learns which recordings those are. Your own analyser’s results take their place as it gets to them, and what was given is checked against them. Offered because analysing here is slow${speed ? `: ${speed}, even at the quick level` : ''}.`}
            on={now.take}
            onChange={(on) => set.mutate({ take: on })}
            disabled={set.isPending}
          />
        )}
        <SwitchRow
          className={offered ? undefined : 'border-t border-border pt-3'}
          label="Give this server’s analysis"
          help="Servers of humpback.network may ask for what your analyser worked out about a recording: measurements, styles and the numbers tracks are compared by. Never the music, and only what was analysed here."
          on={now.give}
          onChange={(on) => set.mutate({ give: on })}
          disabled={set.isPending}
        />
        {set.isError && <Notice tone="error">{errorMessage(set.error)}</Notice>}
      </div>
    </Card>
  )
}
