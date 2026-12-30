import { Fragment, useLayoutEffect, useRef, useState, type MouseEvent as ReactMouseEvent, type ReactNode, type Ref } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { errorMessage } from '../api/client'
import { usePlayerSettings } from '../api/hooks'
import { imageUrl } from '../api/library'
import type { QueueItem } from '../api/player'
import { sessionKeys } from '../api/sessions'
import { formatDuration } from '../format'
import { canEditQueue, closeEnoughBefore, setItemRating, showError, type PlayerState } from '../player/engine'
import { jumpTo, moveQueueItem, removeWithUndo, useShownPlayer } from '../player/playingOn'
import { openQuickMenu } from '../player/quickMenu'
import { RateStars } from './RateStars'
import { useSlideBeside } from './pageGlide'
import { useSwipeAway, type Upright } from './swipeAway'
import { saveThisSession } from '../player/sessions'
import { pinQueue, usePanels, useWidth } from '../player/sidePanels'
import { Sizer } from './Sizer'
import { Tooltip } from './Tooltip'
import { scrollRowToTop } from './scrollToTop'
import { Button } from './ui'
import { frameGlass, panelBar } from './looks'

/**
 * The queue: what's been played, what's playing and what's next (a station's rules may hide
 * what's ahead). The bar's button shows it as a popover; pinned, it sits beside the page (as
 * in the Play mockup), as wide as it's dragged.
 */
export function QueueList({
  player,
  pinned,
  onSaved,
  heading = true,
  saving = true,
}: {
  player: PlayerState
  pinned: boolean
  onSaved?: () => void
  /** Its heading, with the pin (not in now playing's panel, whose tab names it). */
  heading?: boolean
  /** Whether the session can be saved from here (not in the mini window). */
  saving?: boolean
}) {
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
    shows === 'hidden'
      ? 'Nothing ahead shows on this radio'
      : shows === 'next' && !halfway
        ? 'The next track shows halfway through this one'
        : null
  const now = player.items[player.index]
  // Where the Roadie or the Stagehand found two already close enough (a thin line before the second).
  const close = closeEnoughBefore(player.items, player.close, player.moar)
  // It opens (and stays, as the tracks go by) with the one playing at the top, under the heading.
  const head = useRef<HTMLDivElement>(null)
  const nowRow = useRef<HTMLLIElement>(null)
  useLayoutEffect(() => {
    scrollRowToTop(nowRow.current, head.current?.offsetHeight ?? 0)
  }, [now?.item_id])
  return (
    // (As tall as the panel at least: saving the session stays at its foot, however short the queue.
    // A click on a row plays it, in Explore and 2-tap mode too, so the play pointer shows here.)
    <div data-pointers="" className="flex min-h-full flex-col">
      {heading && (
        <div ref={head} className={`sticky -top-2 z-[1] -mx-2 -mt-2 ${panelBar} px-4`}>
          <span className="min-w-0 flex-1 truncate text-xs font-semibold uppercase tracking-wider text-muted">
            {player.label ? `Queue · ${player.label}` : 'Queue'}
          </span>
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
      )}
      {now && (
        // (A container: wide enough, each track's stars show.)
        <ol className="@container">
          {before.map((x) => (
            <Fragment key={x.item_id}>
              {close.has(x.item_id) && <CloseEnoughLine faded />}
              <QueueRow
                libraryId={player.libraryId!}
                item={x}
                faded
                dj={player.dj.includes(x.item_id)}
                moar={player.moar.includes(x.item_id)}
              />
            </Fragment>
          ))}
          {close.has(now.item_id) && <CloseEnoughLine />}
          <QueueRow
            ref={nowRow}
            libraryId={player.libraryId!}
            item={now}
            now
            dj={player.dj.includes(now.item_id)}
            moar={player.moar.includes(now.item_id)}
          />
          <Ahead player={player} now={now} after={after} close={close} />
        </ol>
      )}
      {left > 0 && <p className="px-2 pt-2 text-xs text-muted">And {left} more</p>}
      {hiddenLine && <p className="px-2 pt-2 text-xs text-muted">{hiddenLine}</p>}
      {player.station && shows === 'shown' && <p className="px-2 pt-2 text-xs text-muted">The DJ adds more tracks automatically</p>}
      {saving && sidebar && now && (
        <>
          {/* (Room between the last line and Save this session, however long the queue.) */}
          <span aria-hidden className="h-4 shrink-0" />
          <SaveSession libraryId={player.libraryId!} onSaved={() => onSaved?.()} />
        </>
      )}
    </div>
  )
}

/** The queue beside the page, when it's pinned and shown (and something's playing). */
export function QueueSide() {
  const player = useShownPlayer()
  const { queue } = usePanels()
  const width = useWidth('queue')
  const playing = player.index >= 0 && player.items.length > 0 && player.libraryId !== null
  const on = queue.pinned && queue.shown && playing
  const aside = useRef<HTMLElement>(null)
  // (On its way out, it keeps its width and what's in it.)
  const leaving = useSlideBeside(on, aside)
  return (
    <aside
      ref={aside}
      aria-label="Queue"
      aria-hidden={!on}
      inert={!on}
      className={`side-panel isolate sticky top-[calc(3.5rem+1px)] hidden h-[calc(100dvh-3.5rem-1px-var(--np-bottom,0px))] shrink-0 self-start overflow-hidden border-l md:block ${on || leaving ? 'border-border' : 'border-transparent'}`}
      style={{ width: on || leaving ? width : 0 }}
    >
      {on && <Sizer which="queue" label="The queue’s width" />}
      <div aria-hidden className="side-blur to-left" />
      <div className="h-full overflow-y-auto bg-surface/15 p-2" style={{ width }}>
        {(on || (leaving && playing)) && <QueueList player={player} pinned />}
      </div>
    </aside>
  )
}

/** "Save this session": what's playing, for later (Play's sidebar, a week); the music stops. */
function SaveSession({ libraryId, onSaved }: { libraryId: number; onSaved: () => void }) {
  const qc = useQueryClient()
  const [busy, setBusy] = useState(false)
  return (
    <div className={`pop-bar sticky -bottom-2 -mx-2 -mb-2 mt-auto border-t border-border ${frameGlass} p-2`}>
      <Button
        variant="ghost"
        busy={busy}
        className="pop-outline w-full"
        onClick={async () => {
          setBusy(true)
          try {
            await saveThisSession()
            onSaved()
          } catch (error) {
            showError(errorMessage(error))
          } finally {
            setBusy(false)
            void qc.invalidateQueries({ queryKey: sessionKeys.all(libraryId) })
          }
        }}
      >
        {!busy && <Icon d="M5 3h11l3 3v15H5zM8 3v5h7M8 21v-6h8v6" />}
        Save this session
      </Button>
    </div>
  )
}

/** What's next: each can be dragged by its handle to another place (or moved with the arrow
 * keys on it), and swiped right to take it out, when the queue can be changed. */
function Ahead({ player, now, after, close }: { player: PlayerState; now: QueueItem; after: QueueItem[]; close: Set<number> }) {
  const editable = canEditQueue(player)
  // The one being dragged, and where it would go (its place among the rest).
  const [drag, setDrag] = useState<{ id: number; over: number } | null>(null)
  const placeAt = (from: Element, y: number, id: number) => {
    const others = [...(from.closest('ol')?.querySelectorAll<HTMLElement>('[data-ahead]') ?? [])].filter(
      (r) => r.dataset.ahead !== String(id),
    )
    const i = others.findIndex((r) => y < r.getBoundingClientRect().top + r.getBoundingClientRect().height / 2)
    return i === -1 ? others.length : i
  }
  /** Moves it to that place among the rest (0: straight after the one playing). */
  const moveTo = (id: number, place: number) => {
    const rest = after.filter((x) => x.item_id !== id)
    const afterItem = place <= 0 ? now.item_id : rest[Math.min(place, rest.length) - 1].item_id
    moveQueueItem(id, afterItem).catch((error) => showError(errorMessage(error)))
  }
  // (Where it'd go, as it's dragged: also kept here, for the drop.)
  const over = useRef<number | null>(null)
  const grip = (x: QueueItem, i: number): Grip | null =>
    editable
      ? {
          start: () => {
            over.current = i
            setDrag({ id: x.item_id, over: i })
          },
          move: (row, y) => {
            over.current = placeAt(row, y, x.item_id)
            setDrag({ id: x.item_id, over: over.current })
          },
          drop: () => {
            if (over.current !== null && over.current !== i) moveTo(x.item_id, over.current)
            over.current = null
            setDrag(null)
          },
          cancel: () => {
            over.current = null
            setDrag(null)
          },
          step: (by) => {
            const to = i + by
            if (to >= 0 && to < after.length) moveTo(x.item_id, to)
          },
        }
      : null
  return (
    <>
      {after.map((x, i) => (
        <Fragment key={x.item_id}>
          {close.has(x.item_id) && <CloseEnoughLine />}
          <QueueRow
            libraryId={player.libraryId!}
            item={x}
            dj={player.dj.includes(x.item_id)}
            moar={player.moar.includes(x.item_id)}
            grip={grip(x, i)}
            dragging={drag?.id === x.item_id}
            // (Where the one dragged would go: a line before this row, or after the last.)
            dropBefore={
              drag !== null &&
              drag.id !== x.item_id &&
              drag.over === after.filter((y) => y.item_id !== drag.id).findIndex((y) => y.item_id === x.item_id)
            }
            dropAfter={drag !== null && i === after.length - 1 && drag.over >= after.length - 1 && drag.id !== x.item_id}
            onRemove={editable ? () => void removeWithUndo(x.item_id, player.items) : undefined}
          />
        </Fragment>
      ))}
    </>
  )
}

/** Between two tracks the Roadie or the Stagehand left as they were, because they already sound close enough:
 * a thin line, so it's seen to have worked rather than to have failed. */
function CloseEnoughLine({ faded = false }: { faded?: boolean }) {
  return (
    <li className={`flex items-center gap-2 px-2 py-0.5 text-[10px] text-muted ${faded ? 'opacity-55' : ''}`}>
      <span aria-hidden className="h-px flex-1 bg-border" />
      <Tooltip content="The DJ put nothing between these two: they already sound alike">
        <span>Already close enough</span>
      </Tooltip>
      <span aria-hidden className="h-px flex-1 bg-border" />
    </li>
  )
}

/** Moving it: dragged (anywhere on it with a mouse; by its handle with a finger), or a step
 * up or down (the arrow keys on its handle). */
type Grip = Upright & { step: (by: -1 | 1) => void }

function QueueRow({
  libraryId,
  item,
  now = false,
  faded = false,
  dj = false,
  moar = false,
  grip = null,
  dragging = false,
  dropBefore = false,
  dropAfter = false,
  onRemove,
  ref,
}: {
  libraryId: number
  item: QueueItem
  now?: boolean
  faded?: boolean
  dj?: boolean
  moar?: boolean
  /** Its handle, to drag it elsewhere (what's ahead, when the queue can be changed). */
  grip?: Grip | null
  dragging?: boolean
  dropBefore?: boolean
  dropAfter?: boolean
  /** Swiped right (or "Remove" in its menu): taken out. */
  onRemove?: () => void
  ref?: Ref<HTMLLIElement>
}) {
  const src = imageUrl(libraryId, item.thumb, 80)
  const swipe = useSwipeAway<HTMLDivElement, HTMLDivElement>(
    { right: onRemove },
    { enabled: Boolean(onRemove), upright: grip, list: 'queue' },
  )
  const menu = (e: ReactMouseEvent) => {
    e.preventDefault()
    openQuickMenu(
      {
        kind: 'song',
        libraryId,
        key: item.item_key,
        title: item.title,
        artist: item.artist,
        album: item.album,
        albumKey: item.album_item_key,
        artistKey: item.artist_item_key,
        thumb: item.thumb,
        queueItem: item.item_id,
      },
      { x: e.clientX, y: e.clientY },
    )
  }
  return (
    <li
      ref={ref}
      data-ahead={grip ? item.item_id : undefined}
      className={`group/grip relative ${dragging ? 'opacity-40' : ''}`}
      onContextMenu={menu}
    >
      {dropBefore && <span aria-hidden className="absolute inset-x-2 -top-px z-[1] h-0.5 rounded bg-accent" />}
      {dropAfter && <span aria-hidden className="absolute inset-x-2 -bottom-px z-[1] h-0.5 rounded bg-accent" />}
      {grip && (
        // (Its wrapper out of the flow too: in the list item it would take a line above the row.)
        <Tooltip content="Drag it (anywhere on it) to move it, or the arrow keys here" className="absolute inset-y-0 left-0 z-[1]">
          <button
            type="button"
            aria-label={`Move ${item.title}`}
            onPointerDown={(e) => {
              if (e.button !== 0) return
              e.preventDefault()
              e.stopPropagation()
              e.currentTarget.setPointerCapture?.(e.pointerId)
              grip.start()
            }}
            onPointerMove={(e) => e.currentTarget.hasPointerCapture?.(e.pointerId) && grip.move(e.currentTarget, e.clientY)}
            onPointerUp={(e) => {
              e.stopPropagation()
              grip.drop()
            }}
            onPointerCancel={grip.cancel}
            onKeyDown={(e) => {
              if (e.key !== 'ArrowUp' && e.key !== 'ArrowDown') return
              e.preventDefault()
              grip.step(e.key === 'ArrowUp' ? -1 : 1)
            }}
            // (In the panel's margin, so the rows stay in line with the one playing.)
            className="absolute -left-2 top-1/2 z-[1] flex h-8 w-2.5 -translate-y-1/2 cursor-grab touch-none items-center justify-center text-muted opacity-0 focus-visible:opacity-100 group-hover/grip:opacity-100 active:cursor-grabbing"
          >
            <svg viewBox="0 0 8 14" className="h-3.5 w-2" fill="currentColor" aria-hidden>
              <circle cx="2" cy="2" r="1.2" />
              <circle cx="6" cy="2" r="1.2" />
              <circle cx="2" cy="7" r="1.2" />
              <circle cx="6" cy="7" r="1.2" />
              <circle cx="2" cy="12" r="1.2" />
              <circle cx="6" cy="12" r="1.2" />
            </svg>
          </button>
        </Tooltip>
      )}
      <div ref={swipe.slot} style={swipe.slotStyle} className="relative overflow-hidden rounded-lg">
        {/* (Behind it as it's swiped away: one colour, the bin.) */}
        {swipe.offset > 0 && (
          <span aria-hidden className="absolute inset-0 flex items-center rounded-lg bg-danger/90 px-3 text-white">
            <svg
              viewBox="0 0 24 24"
              className="size-[18px]"
              fill="none"
              stroke="currentColor"
              strokeWidth={2}
              strokeLinecap="round"
              strokeLinejoin="round"
            >
              <path d="M4 7h16M10 11v6M14 11v6M5 7l1 13a1 1 0 0 0 1 1h10a1 1 0 0 0 1-1l1-13M9 7V4h6v3" />
            </svg>
          </span>
        )}
        <div
          ref={swipe.ref}
          {...swipe.handlers}
          style={swipe.rowStyle}
          data-playing={now || undefined}
          className={`pop-row group relative flex items-center rounded-lg ${swipe.offset || now ? 'bg-surface-2' : 'hover:bg-surface-2'} touch-pan-y`}
        >
          <button
            type="button"
            onClick={() => !swipe.swiped() && !now && jumpTo(item.item_id)}
            data-click={now ? undefined : 'play'}
            aria-current={now ? 'true' : undefined}
            className={`flex min-w-0 flex-1 items-center gap-2.5 px-2 py-1.5 text-left ${faded ? 'opacity-55' : ''}`}
          >
            {src ? (
              <img src={src} alt="" draggable={false} className="size-8 shrink-0 rounded object-cover" />
            ) : (
              <span className="size-8 shrink-0 rounded bg-surface-2" />
            )}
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
            {item.requested && (
              <Tooltip content="Asked for by a listener of your broadcast">
                <span className="shrink-0 rounded border border-border px-1 text-[10px] text-muted">Request</span>
              </Tooltip>
            )}
          </button>
          {/* (Its stars, once the queue is wide enough for them.) */}
          <span className={`hidden shrink-0 @[22rem]:inline-flex ${faded ? 'opacity-55' : ''}`}>
            <RateStars
              libraryId={libraryId}
              itemKey={item.item_key}
              value={item.user_rating}
              label={`Rate ${item.title}`}
              size="size-3"
              onRated={(r) => setItemRating(item.item_key, r)}
            />
          </span>
          {/* (As wide as a track of hours, so the stars stay in line whatever the length.) */}
          <span className={`w-[3.75rem] shrink-0 px-2 text-right text-xs text-muted tabular-nums ${faded ? 'opacity-55' : ''}`}>
            {formatDuration(item.duration_ms)}
          </span>
        </div>
      </div>
    </li>
  )
}

export function PinIcon({ off = false }: { off?: boolean }) {
  return <Icon d={off ? 'M12 16v6M8 3h8l-1 6 3 4H6l3-4zM3 3l18 18' : 'M12 16v6M8 3h8l-1 6 3 4H6l3-4z'} className="size-4" />
}

function Icon({ d, className = 'size-[18px]' }: { d: string; className?: string }): ReactNode {
  return (
    <svg
      viewBox="0 0 24 24"
      className={className}
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden
    >
      <path d={d} />
    </svg>
  )
}
