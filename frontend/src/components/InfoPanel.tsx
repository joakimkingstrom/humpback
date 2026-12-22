import { useEffect, useRef, useState } from 'react'
import { useSlideBeside } from './pageGlide'
import { current, usePlayer } from '../player/engine'
import { infoTab, INFO_SECONDS, showInfo, usePanels, useWidth } from '../player/sidePanels'
import { About, LyricsView } from './AboutLyrics'
import { PinIcon } from './QueuePanel'
import { FlagArea } from './Flag'
import { Sizer } from './Sizer'
import { Tooltip } from './Tooltip'

/**
 * About and lyrics beside the page (as in the Play mockup): opened from the bar, it closes by
 * itself after 30 seconds (the line along its top runs down; the pointer on it holds it) unless
 * it's pinned. A pinned queue sits to its left.
 */
export function InfoSide() {
  const player = usePlayer()
  const item = current()
  const { info } = usePanels()
  const width = useWidth('info')
  const on = info.shown && item !== null && player.libraryId !== null
  const aside = useRef<HTMLElement>(null)
  // (On its way out, it keeps its width and what's in it.)
  const leaving = useSlideBeside(on, aside)
  // Each time it opens unpinned, the 30 seconds start again.
  const [opened, setOpened] = useState(0)
  const [was, setWas] = useState(on)
  if (on !== was) {
    setWas(on)
    if (on) setOpened((n) => n + 1)
  }
  // The line along the top runs down, then it closes (held while the pointer's on it: CSS).
  const timer = useRef<HTMLDivElement>(null)
  const timed = on && !info.pinned
  useEffect(() => {
    const el = timer.current
    if (!timed || !el) return
    const done = () => showInfo(false)
    el.addEventListener('animationend', done)
    return () => el.removeEventListener('animationend', done)
  }, [timed, opened])
  return (
    <aside
      ref={aside}
      aria-label="About and lyrics"
      aria-hidden={!on}
      inert={!on}
      className={`side-panel isolate group/info sticky top-[calc(3.5rem+1px)] hidden h-[calc(100dvh-3.5rem-1px-var(--np-bottom,0px))] shrink-0 self-start overflow-hidden border-l md:block ${on || leaving ? 'border-border' : 'border-transparent'}`}
      style={{ width: on || leaving ? width : 0 }}
    >
      {on && <Sizer which="info" label="The width of About and lyrics" />}
      <div aria-hidden className="side-blur to-left" />
      <div className="relative isolate flex h-full flex-col bg-surface/15" style={{ width }}>
        <FlagArea>
          {timed && (
            <div
              ref={timer}
              key={opened}
              data-testid="info-timer"
              className="info-timer absolute inset-x-0 top-0 z-[2] h-0.5 origin-left bg-accent group-hover/info:[animation-play-state:paused]"
              style={{ animationDuration: `${INFO_SECONDS}s` }}
            />
          )}
          <div role="tablist" className="flex items-center gap-1 px-3 pb-1.5 pt-3">
            {(['about', 'lyrics'] as const).map((t) => (
              <button
                key={t}
                type="button"
                role="tab"
                aria-selected={info.tab === t}
                onClick={() => infoTab(t)}
                className={`rounded-full px-3.5 py-1.5 text-sm font-semibold ${info.tab === t ? 'bg-text text-bg' : 'text-muted hover:text-text'}`}
              >
                {t === 'about' ? 'About' : 'Lyrics'}
              </button>
            ))}
            <span className="flex-1" />
            <Tooltip content={info.pinned ? 'Unpin (then it closes after 30 seconds)' : 'Pin it here'}>
              <button
                type="button"
                aria-label={info.pinned ? 'Unpin About and lyrics' : 'Pin About and lyrics'}
                onClick={() => {
                  showInfo(true, !info.pinned)
                  setOpened((n) => n + 1)
                }}
                className={`flex size-8 items-center justify-center rounded-full hover:bg-surface-2 ${info.pinned ? 'text-accent' : 'text-muted hover:text-text'}`}
              >
                <PinIcon off={info.pinned} />
              </button>
            </Tooltip>
            <Tooltip content={info.pinned ? 'Hide (it stays pinned)' : 'Close'}>
              <button
                type="button"
                aria-label="Close About and lyrics"
                onClick={() => showInfo(false)}
                className="flex size-8 items-center justify-center rounded-full text-muted hover:bg-surface-2 hover:text-text"
              >
                <svg
                  viewBox="0 0 24 24"
                  className="size-4"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth={2.2}
                  strokeLinecap="round"
                  aria-hidden
                >
                  <path d="m9 6 6 6-6 6" />
                </svg>
              </button>
            </Tooltip>
          </div>
          <div className="relative min-h-0 flex-1 overflow-y-auto px-5 pb-6">
            {(on || leaving) &&
              item &&
              player.libraryId !== null &&
              (info.tab === 'about' ? (
                <About libraryId={player.libraryId} item={item} />
              ) : (
                <LyricsView libraryId={player.libraryId} item={item} player={player} />
              ))}
          </div>
        </FlagArea>
      </div>
    </aside>
  )
}
