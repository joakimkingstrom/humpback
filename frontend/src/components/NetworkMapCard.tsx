import { useId } from 'react'
import { errorMessage } from '../api/client'
import { useNetworkMap, useOpenNetwork, useSetNetworkMap } from '../api/federation'
import type { components } from '../api/schema'
import { formatCount } from '../format'
import { Switch } from './Switch'
import { Card, Notice, Spinner } from './ui'

type Gap = components['schemas']['MapGapOut']

const share = (percent: number) => (percent < 0.01 ? 'none' : `${percent < 1 ? percent.toFixed(2) : percent.toFixed(1)}%`)

/** One kind of music: the network's share of albums over this library's, as two bars on one scale. */
function GapRow({ gap, most }: { gap: Gap; most: number }) {
  const width = (percent: number) => `${Math.max(1, (percent / most) * 100)}%`
  return (
    <li className="grid grid-cols-[minmax(0,1fr)_minmax(0,1fr)] items-center gap-3 py-1.5">
      <span className="min-w-0">
        <span className="block truncate font-medium">{gap.name}</span>
        <span className="block truncate text-xs text-muted">{gap.region}</span>
      </span>
      <span className="space-y-1 text-xs text-muted">
        <span className="flex items-center gap-2">
          <span className="h-1.5 rounded-full bg-accent" style={{ width: width(gap.world) }} />
          <span className="shrink-0 tabular-nums">{`${share(gap.world)} of the network`}</span>
        </span>
        <span className="flex items-center gap-2">
          <span className="h-1.5 rounded-full bg-muted/50" style={{ width: width(gap.mine) }} />
          <span className="shrink-0 tabular-nums">{`${share(gap.mine)} here`}</span>
        </span>
      </span>
    </li>
  )
}

function Gaps({ title, gaps, most }: { title: string; gaps: Gap[]; most: number }) {
  if (gaps.length === 0) return null
  return (
    <div>
      <p className="font-medium">{title}</p>
      <ul className="divide-y divide-border">
        {gaps.map((gap) => (
          <GapRow key={gap.cell} gap={gap} most={most} />
        ))}
      </ul>
    </div>
  )
}

/**
 * The network's map, as far as it goes yet: the kinds of music servers with standing here have
 * well more of than this library. Worked out on this server from the shapes of their libraries
 * (shares of albums in each part of the map, never which albums). Shown while this server takes part.
 */
export function NetworkMapCard({ className = '' }: { className?: string }) {
  const open = useOpenNetwork()
  const found = useNetworkMap(open.data?.on === true)
  const set = useSetNetworkMap()
  const label = useId()
  if (!open.data?.on) return null
  if (found.isPending) return <Spinner />
  if (found.isError) return <Notice tone="error">{errorMessage(found.error)}</Notice>
  const now = found.data
  const most = Math.max(...now.gaps.map((gap) => gap.world), 0.01)
  const near = now.gaps.filter((gap) => gap.near)
  const far = now.gaps.filter((gap) => !gap.near)
  return (
    <Card title="Gaps in this library" className={className}>
      <div className="space-y-3 text-sm">
        <p className="text-muted">
          Kinds of music the network has well more of than this library, by how each library’s albums are spread over a shared map of sound.
          Worked out on this server; what it finds goes nowhere.
        </p>
        {!now.enough_here ? (
          <p className="text-muted">
            {now.tracks > 0
              ? `This library is too small to have a shape yet: ${formatCount(now.albums)} ${now.albums === 1 ? 'album' : 'albums'} analysed.`
              : 'This library hasn’t been through sonic analysis yet, so it has no shape to compare.'}
          </p>
        ) : now.servers < now.needed ? (
          <p className="text-muted">
            {`${formatCount(now.tracks)} tracks of ${formatCount(now.albums)} albums placed on the map. Gaps show once ${formatCount(now.needed)} servers with standing here have given their library’s shape: ${formatCount(now.servers)} so far`}
            {now.waiting > 0
              ? `, and ${formatCount(now.waiting)} more that ${now.waiting === 1 ? 'hasn’t' : 'haven’t'} earned standing yet.`
              : '.'}
          </p>
        ) : now.gaps.length === 0 ? (
          <p className="text-muted">{`No gaps: this library has its share of everything ${formatCount(now.servers)} servers have much of.`}</p>
        ) : (
          <>
            <Gaps title="Next to music you have" gaps={near} most={most} />
            <Gaps title="Further afield" gaps={far} most={most} />
            <p className="text-muted">{`Compared with ${formatCount(now.servers)} servers with standing here, by the middle value among them, so no one server decides it.`}</p>
          </>
        )}
        <div className="flex items-start gap-3 border-t border-border pt-3">
          <Switch on={now.shared} onChange={(on) => set.mutate(on)} labelledBy={label} disabled={set.isPending} />
          <span>
            <span id={label} className="block font-medium">
              Give this library’s shape
            </span>
            <span className="block text-muted">
              Servers that meet this one are told what share of its albums falls in each of the map’s {formatCount(now.cells)} parts, once a
              day. It says what kinds of music there’s much of here, never which albums, artists or tracks.
            </span>
          </span>
        </div>
        {set.isError && <Notice tone="error">{errorMessage(set.error)}</Notice>}
      </div>
    </Card>
  )
}
