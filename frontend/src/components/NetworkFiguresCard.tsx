import { useId } from 'react'
import { errorMessage } from '../api/client'
import { useCensus, useOpenNetwork, useSetCensus } from '../api/federation'
import { formatCount } from '../format'
import { statTile } from './looks'
import { Switch } from './Switch'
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
 * The open network's figures as this server can add them up: from its own record and the
 * records of servers with standing here. There's no centre that counts, so another server may show
 * somewhat different totals. Shown while this server takes part.
 */
export function NetworkFiguresCard({ className = '' }: { className?: string }) {
  const open = useOpenNetwork()
  const found = useCensus(open.data?.on === true)
  const set = useSetCensus()
  const label = useId()
  if (!open.data?.on) return null
  if (found.isPending) return <Spinner />
  if (found.isError) return <Notice tone="error">{errorMessage(found.error)}</Notice>
  const now = found.data
  const mine = now.mine
  const alone = now.servers === 1
  const versions = Object.entries(now.versions)
  return (
    <Card title="The network, as seen from here" className={className}>
      <div className="space-y-3 text-sm">
        <p className="text-muted">
          Added up by this server from what servers with standing here say of themselves. Nobody counts for everyone, so another server may
          show somewhat different figures.
        </p>
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
          <Figure
            label={now.servers === 1 ? 'server counted' : 'servers counted'}
            value={now.servers}
            note={`of ${formatCount(now.known)} known`}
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
            {`${formatCount(now.waiting)} more ${now.waiting === 1 ? 'server has' : 'servers have'} said what they hold, and ${now.waiting === 1 ? 'isn’t' : 'aren’t'} counted until ${now.waiting === 1 ? 'it has' : 'they have'} earned standing here: weeks of answers that checked out.`}
          </p>
        )}
        <p className="text-muted">
          {`${formatCount(now.answers)} answers looked up at sources between them.`}
          {versions.length > 0 && ` Versions: ${versions.map(([version, count]) => `${version} (${formatCount(count)})`).join(', ')}.`}
        </p>
        <div>
          <p className="font-medium">This server’s part</p>
          <p className="text-muted">
            {`${formatCount(mine.tracks ?? 0)} tracks, ${formatCount(mine.answers ?? 0)} answers looked up. `}
            {`${formatCount(mine.taken ?? 0)} answers taken from other servers and ${formatCount(mine.checked ?? 0)} checked`}
            {(mine.mismatches ?? 0) > 0 ? `, ${formatCount(mine.mismatches ?? 0)} of them wrong` : ''}
            {`. ${formatCount(mine.with_standing ?? 0)} ${mine.with_standing === 1 ? 'server has' : 'servers have'} standing here`}
            {(mine.stopped ?? 0) > 0 ? `, ${formatCount(mine.stopped ?? 0)} stopped` : ''}
            {`. ${formatCount(mine.given_mb ?? 0)} MB given today.`}
          </p>
        </div>
        <div className="flex items-start gap-3 border-t border-border pt-3">
          <Switch on={now.counted} onChange={(on) => set.mutate(on)} labelledBy={label} disabled={set.isPending} />
          <span>
            <span id={label} className="block font-medium">
              Be counted
            </span>
            <span className="block text-muted">
              Servers that meet this one are given its counts and three sketches: numbers that let different tracks, albums and artists be
              estimated across servers, and can’t be turned back into a list. Never names, addresses or what the library holds.
            </span>
          </span>
        </div>
        {set.isError && <Notice tone="error">{errorMessage(set.error)}</Notice>}
      </div>
    </Card>
  )
}
