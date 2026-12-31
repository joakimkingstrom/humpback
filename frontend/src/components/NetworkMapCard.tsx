import { errorMessage } from '../api/client'
import { useNetworkMap, useOpenNetwork, useSetNetworkMap } from '../api/federation'
import type { components } from '../api/schema'
import { formatCount } from '../format'
import { SwitchRow } from './Switch'
import { Card, Help, Notice, Spinner } from './ui'

type Gap = components['schemas']['MapGapOut']

/** Whose libraries this one is compared with. */
const whose = (on: boolean, paired: number) =>
  !on ? 'paired servers' : paired > 0 ? 'trusted servers, or servers paired with this one' : 'trusted servers'

const share = (percent: number) => (percent < 0.01 ? 'none' : `${percent < 1 ? percent.toFixed(2) : percent.toFixed(1)}%`)

/** One kind of music: the network's share of albums over this library's, as two bars on one scale. */
function GapRow({ gap, most, on }: { gap: Gap; most: number; on: boolean }) {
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
          <span className="shrink-0 tabular-nums">{`${share(gap.world)} ${on ? 'of the network' : 'at paired servers'}`}</span>
        </span>
        <span className="flex items-center gap-2">
          <span className="h-1.5 rounded-full bg-muted/50" style={{ width: width(gap.mine) }} />
          <span className="shrink-0 tabular-nums">{`${share(gap.mine)} here`}</span>
        </span>
      </span>
    </li>
  )
}

function Gaps({ title, gaps, most, on }: { title: string; gaps: Gap[]; most: number; on: boolean }) {
  if (gaps.length === 0) return null
  return (
    <div>
      <p className="font-medium">{title}</p>
      <ul className="divide-y divide-border">
        {gaps.map((gap) => (
          <GapRow key={gap.cell} gap={gap} most={most} on={on} />
        ))}
      </ul>
    </div>
  )
}

/**
 * The network's map, as far as it goes yet: the kinds of music servers with standing here, and the
 * paired servers this one takes library shapes from, have well more of than this library. Worked out
 * on this server from the shapes of their libraries (shares of albums in each part of the map, never
 * which albums). Shown while this server takes part, or while shapes go to or come from a paired
 * server (`paired`).
 */
export function NetworkMapCard({ className = '', paired = false }: { className?: string; paired?: boolean }) {
  const open = useOpenNetwork()
  const on = open.data?.on === true
  const found = useNetworkMap(on || paired)
  const set = useSetNetworkMap()
  if (!on && !paired) return null
  if (found.isPending) return <Spinner />
  if (found.isError) return <Notice tone="error">{errorMessage(found.error)}</Notice>
  const now = found.data
  const most = Math.max(...now.gaps.map((gap) => gap.world), 0.01)
  const near = now.gaps.filter((gap) => gap.near)
  const far = now.gaps.filter((gap) => !gap.near)
  const them = whose(on, now.paired)
  return (
    <Card
      title="Gaps in this library"
      help={`Kinds of music ${on ? 'the network has' : 'the paired servers this one requests library shapes from have'} much more of than this library, based on how each library’s albums are spread over a shared map of sound. Worked out on this server and never sent anywhere.`}
      className={className}
    >
      <div className="space-y-3 text-sm">
        {!now.enough_here ? (
          <p className="text-muted">
            {now.tracks > 0
              ? `This library is too small to have a shape yet: ${formatCount(now.albums)} ${now.albums === 1 ? 'album' : 'albums'} analysed.`
              : 'This library hasn’t been through sonic analysis yet, so it has no shape to compare.'}
          </p>
        ) : now.servers < now.needed ? (
          <p className="text-muted">
            {`${formatCount(now.tracks)} tracks of ${formatCount(now.albums)} albums placed on the map. Gaps show once ${formatCount(now.needed)} ${them} have shared their library’s shape: ${formatCount(now.servers)} so far`}
            {now.waiting > 0
              ? `, and ${formatCount(now.waiting)} more that ${now.waiting === 1 ? 'hasn’t' : 'haven’t'} earned trust yet.`
              : '.'}
          </p>
        ) : now.gaps.length === 0 ? (
          <p className="text-muted">{`No gaps. This library has its share of everything ${formatCount(now.servers)} ${on ? 'servers' : 'paired servers'} have a lot of.`}</p>
        ) : (
          <>
            <Gaps title="Next to music you have" gaps={near} most={most} on={on} />
            <Gaps title="Further afield" gaps={far} most={most} on={on} />
            <p className="text-muted">
              <Help text="Based on the median among them, so no single server decides.">{`Compared with ${formatCount(now.servers)} ${them}.`}</Help>
            </p>
          </>
        )}
        <SwitchRow
          className="border-t border-border pt-3"
          label="Share your library’s shape"
          help={`${on ? 'Servers that meet this one, and the paired servers it shares its library shape with, are' : 'The paired servers this one shares its library shape with are'} sent what share of its albums falls in each of the map’s ${formatCount(now.cells)} parts, once a day. It shows what kinds of music there’s a lot of here, never which albums, artists, or tracks.`}
          on={now.shared}
          onChange={(on) => set.mutate(on)}
          disabled={set.isPending}
        />
        {set.isError && <Notice tone="error">{errorMessage(set.error)}</Notice>}
      </div>
    </Card>
  )
}
