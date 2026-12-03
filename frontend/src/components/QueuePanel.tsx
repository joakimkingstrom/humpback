import { useLayoutEffect, useRef, useState, type ReactNode, type Ref } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { errorMessage } from '../api/client'
import { usePlayerSettings } from '../api/hooks'
import { imageUrl } from '../api/library'
import type { QueueItem } from '../api/player'
import { sessionKeys } from '../api/sessions'
import { formatDuration } from '../format'
import { jumpTo, showError, usePlayer, type PlayerState } from '../player/engine'
import { saveThisSession } from '../player/sessions'
import { pinQueue, usePanels, useWidth } from '../player/sidePanels'
import { Sizer } from './Sizer'
import { Tooltip } from './Tooltip'
import { scrollRowToTop } from './scrollToTop'

/**
 * The queue: what's been played, what's playing and what's next (a station's rules may hide
 * what's ahead). The bar's button shows it as a popover; pinned, it sits beside the page (as
 * in the Play mockup), as wide as it's dragged.
 */
export function QueueList({ player, pinned, onSaved }: { player: PlayerState; pinned: boolean; onSaved?: () => void }) {
  // (Saved sessions are in Play's sidebar.)
  const { sidebar } = usePlayerSettings()
  // A station's rules: only the next song (once this one's halfway through), or nothing ahead.
  const shows = player.station?.rules.queue ?? 'shown'
  const halfway = player.duration > 0 && player.position >= player.duration / 2
  const before = player.items.slice(Math.max(0, player.index - 12), player.index)
  const ahead = player.items.slice(player.index + 1, player.index + (pinned ? 41 : 13))
  const after = shows === 'shown' ? ahead : shows === 'next' && halfway ? ahead.slice(0, 1) : []
  const left = shows === 'shown' ? player.total - player.index - 1 - after.length : 0
  const hiddenLine =
    shows === 'hidden' ? 'Nothing ahead shows on this station' : shows === 'next' && !halfway ? 'The next track shows halfway through this one' : null
  const now = player.items[player.index]
  // It opens (and stays, as the tracks go by) with the one playing at the top, under the heading.
  const head = useRef<HTMLDivElement>(null)
  const nowRow = useRef<HTMLLIElement>(null)
  useLayoutEffect(() => {
    scrollRowToTop(nowRow.current, head.current?.offsetHeight ?? 0)
  }, [now?.item_id])
  return (
    <>
      <div ref={head} className="sticky -top-2 z-[1] -mx-2 -mt-2 flex items-center gap-1 bg-surface px-4 pb-1 pt-3">
        <span className="min-w-0 flex-1 truncate text-xs font-semibold uppercase tracking-wider text-muted">{player.label ? `Queue · ${player.label}` : 'Queue'}</span>
        <Tooltip content={pinned ? 'Unpin' : 'Pin to the side'}>
          <button
            type="button"
            aria-label={pinned ? 'Unpin the queue' : 'Pin the queue to the side'}
            onClick={() => pinQueue(!pinned)}
            className={`flex size-7 items-center justify-center rounded-full hover:bg-surface-2 ${pinned ? 'text-accent' : 'text-muted hover:text-text'}`}
          >
            <PinIcon off={pinned} />
          </button>
        </Tooltip>
      </div>
      {now && (
        <ol>
          {before.map((x) => (
            <QueueRow key={x.item_id} serverId={player.serverId!} item={x} faded dj={player.dj.includes(x.item_id)} moar={player.moar.includes(x.item_id)} />
          ))}
          <QueueRow ref={nowRow} serverId={player.serverId!} item={now} now dj={player.dj.includes(now.item_id)} moar={player.moar.includes(now.item_id)} />
          {after.map((x) => (
            <QueueRow key={x.item_id} serverId={player.serverId!} item={x} dj={player.dj.includes(x.item_id)} moar={player.moar.includes(x.item_id)} />
          ))}
        </ol>
      )}
      {left > 0 && <p className="px-2 pt-2 text-xs text-muted">And {left} more</p>}
      {hiddenLine && <p className="px-2 pt-2 text-xs text-muted">{hiddenLine}</p>}
      {player.station && shows === 'shown' && <p className="px-2 pt-2 text-xs text-muted">The DJ picks more as it goes</p>}
      {sidebar && now && <SaveSession serverId={player.serverId!} onSaved={() => onSaved?.()} />}
    </>
  )
}

/** The queue beside the page, when it's pinned and shown (and something's playing). */
export function QueueSide() {
  const player = usePlayer()
  const { queue } = usePanels()
  const width = useWidth('queue')
  const on = queue.pinned && queue.shown && player.index >= 0 && player.items.length > 0 && player.serverId !== null
  return (
    <aside
      aria-label="Queue"
      aria-hidden={!on}
      inert={!on}
      className={`side-panel isolate sticky top-[calc(3.5rem+1px)] hidden h-[calc(100dvh-3.5rem-1px-var(--np-bottom,0px))] shrink-0 self-start overflow-hidden border-l transition-[width,border-color] duration-[450ms] ease-[cubic-bezier(.2,.8,.2,1)] md:block ${on ? 'border-border' : 'border-transparent'}`}
      style={{ width: on ? width : 0 }}
    >
      {on && <Sizer which="queue" label="The queue's width" />}
      <div aria-hidden className="side-blur to-left" />
      <div className="h-full overflow-y-auto bg-surface/15 p-2" style={{ width }}>
        {on && <QueueList player={player} pinned />}
      </div>
    </aside>
  )
}

/** "Save this session": what's playing, for later (Play's sidebar, a week); the music stops. */
function SaveSession({ serverId, onSaved }: { serverId: number; onSaved: () => void }) {
  const qc = useQueryClient()
  const [busy, setBusy] = useState(false)
  return (
    <div className="sticky -bottom-2 -mx-2 -mb-2 mt-2 border-t border-border bg-surface p-2">
      <button
        type="button"
        disabled={busy}
        onClick={async () => {
          setBusy(true)
          try {
            await saveThisSession()
            onSaved()
          } catch (error) {
            showError(errorMessage(error))
          } finally {
            setBusy(false)
            void qc.invalidateQueries({ queryKey: sessionKeys.all(serverId) })
          }
        }}
        className="flex w-full items-center justify-center gap-2 rounded-lg px-3 py-2 text-sm font-medium text-muted hover:bg-surface-2 hover:text-text disabled:opacity-60"
      >
        <Icon d="M5 3h11l3 3v15H5zM8 3v5h7M8 21v-6h8v6" />
        Save this session
      </button>
    </div>
  )
}

function QueueRow({
  serverId,
  item,
  now = false,
  faded = false,
  dj = false,
  moar = false,
  ref,
}: {
  serverId: number
  item: QueueItem
  now?: boolean
  faded?: boolean
  dj?: boolean
  moar?: boolean
  ref?: Ref<HTMLLIElement>
}) {
  const src = imageUrl(serverId, item.thumb, 80)
  return (
    <li ref={ref}>
      <button
        type="button"
        onClick={() => !now && jumpTo(item.item_id)}
        aria-current={now ? 'true' : undefined}
        className={`flex w-full items-center gap-2.5 rounded-lg px-2 py-1.5 text-left hover:bg-surface-2 ${faded ? 'opacity-55' : ''} ${now ? 'bg-surface-2' : ''}`}
      >
        {src ? <img src={src} alt="" className="size-8 shrink-0 rounded object-cover" /> : <span className="size-8 shrink-0 rounded bg-surface-2" />}
        <span className="min-w-0 flex-1">
          <span className={`block truncate text-sm ${now ? 'font-semibold text-accent' : ''}`}>{item.title}</span>
          <span className="block truncate text-xs text-muted">{item.artist}</span>
        </span>
        {dj && (
          <Tooltip content="Put in by the DJ, to lead the way">
            <span className="shrink-0 rounded border border-border px-1 text-[10px] text-muted">DJ</span>
          </Tooltip>
        )}
        {moar && <span className="shrink-0 rounded border border-border px-1 text-[10px] text-muted">MOAR!</span>}
        <span className="text-xs text-muted tabular-nums">{formatDuration(item.duration_ms)}</span>
      </button>
    </li>
  )
}

export function PinIcon({ off = false }: { off?: boolean }) {
  return <Icon d={off ? 'M12 16v6M8 3h8l-1 6 3 4H6l3-4zM3 3l18 18' : 'M12 16v6M8 3h8l-1 6 3 4H6l3-4z'} className="size-4" />
}

function Icon({ d, className = 'size-[18px]' }: { d: string; className?: string }): ReactNode {
  return (
    <svg viewBox="0 0 24 24" className={className} fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      <path d={d} />
    </svg>
  )
}
