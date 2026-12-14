import { errorMessage } from '../api/client'
import { useCensus, useOpenNetwork, useSetCensus } from '../api/federation'
import { formatCount } from '../format'
import { statTile } from './looks'
import { SwitchRow } from './Switch'
import { Card, Notice, Spinner } from './ui'

function Figure({ label, value, note }: { label: string; value: number; note?: string }) {
  return (
    <div className={`${statTile} px-3 py-2`}>
      <p className="text-xs text-muted">{label}</p>
      <p className="text-lg font-semibold tabular-nums">{formatCount(value)}</p>
      {note && <p className="text-xs text-muted">{note}</p>}
    </div>
  )
}

/**
 * humpback.network's figures as this server can add them up: from its own record, the records
 * of servers with standing here and those of the paired servers it takes figures from. There's no
 * centre that counts, so another server may show somewhat different totals. Shown while this server
 * takes part, or while figures go to or come from a paired server (`paired`).
 */
export function NetworkFiguresCard({ className = '', paired = false }: { className?: string; paired?: boolean }) {
  const open = useOpenNetwork()
  const on = open.data?.on === true
  const found = useCensus(on || paired)
  const set = useSetCensus()
  if (!on && !paired) return null
  if (found.isPending) return <Spinner />
  if (found.isError) return <Notice tone="error">{errorMessage(found.error)}</Notice>
  const now = found.data
  const mine = now.mine
  const alone = now.servers === 1
  const versions = Object.entries(now.versions)
  return (
    <Card
      title={on ? 'The network, as seen from here' : 'This server and its paired servers'}
      help={
        on
          ? "Added up on this server from what trusted servers, and the paired servers you request figures from, report about themselves. There's no central count, so another server may show slightly different figures."
          : 'Added up on this server from its own counts and those of the paired servers you request figures from. Each server adds up its own, so a paired server may show slightly different figures.'
      }
      className={className}
    >
      <div className="space-y-3 text-sm">
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
          <Figure
            label={now.servers === 1 ? 'server counted' : 'servers counted'}
            value={now.servers}
            note={`of ${formatCount(now.known)} known${now.paired > 0 ? `, ${formatCount(now.paired)} paired` : ''}${(now.vouched ?? 0) > 0 ? `, ${formatCount(now.vouched ?? 0)} vouched for` : ''}`}
          />
          {/* (One server's counts are its own, exactly; between several they're estimates.) */}
          <Figure
            label={alone ? 'tracks' : 'different tracks, about'}
            value={now.different.tracks ?? 0}
            note={alone ? undefined : `${formatCount(now.added_up.tracks ?? 0)} added up`}
          />
          <Figure label={alone ? 'albums' : 'different albums, about'} value={now.different.albums ?? 0} />
          <Figure label={alone ? 'artists' : 'different artists, about'} value={now.different.artists ?? 0} />
        </div>
        {now.waiting > 0 && (
          <p className="text-muted">
            {`${formatCount(now.waiting)} more ${now.waiting === 1 ? 'server has' : 'servers have'} reported their figures, and ${now.waiting === 1 ? 'isn’t' : 'aren’t'} counted until ${now.waiting === 1 ? 'it has' : 'they have'} earned trust here (weeks of answers that checked out), or three trusted servers vouch for ${now.waiting === 1 ? 'it' : 'them'}.`}
          </p>
        )}
        <p className="text-muted">
          {`${formatCount(now.answers)} answers looked up at sources between them.`}
          {versions.length > 0 && ` Versions: ${versions.map(([version, count]) => `${version} (${formatCount(count)})`).join(', ')}.`}
        </p>
        {on && (
          <div>
            <p className="font-medium">This server’s part</p>
            <p className="text-muted">
              {`${formatCount(mine.tracks ?? 0)} tracks, ${formatCount(mine.answers ?? 0)} answers looked up. `}
              {`${formatCount(mine.taken ?? 0)} answers requested from other servers and ${formatCount(mine.checked ?? 0)} checked`}
              {(mine.mismatches ?? 0) > 0 ? `, ${formatCount(mine.mismatches ?? 0)} of them wrong` : ''}
              {`. ${formatCount(mine.with_standing ?? 0)} ${mine.with_standing === 1 ? 'server is' : 'servers are'} trusted here`}
              {(mine.stopped ?? 0) > 0 ? `, ${formatCount(mine.stopped ?? 0)} stopped` : ''}
              {`. ${formatCount(mine.given_mb ?? 0)} MB shared today.`}
            </p>
          </div>
        )}
        <SwitchRow
          className="border-t border-border pt-3"
          label="Add this server’s stats to humpback.network"
          help={`${on ? 'Servers that meet this one, and the paired servers it gives figures to,' : 'The paired servers this one gives figures to'} are sent its counts and three sketches: numbers that let tracks, albums, and artists be estimated across servers, and can’t be turned back into a list. Never names, addresses, or what the library holds.`}
          on={now.counted}
          onChange={(on) => set.mutate(on)}
          disabled={set.isPending}
        />
        {set.isError && <Notice tone="error">{errorMessage(set.error)}</Notice>}
      </div>
    </Card>
  )
}
