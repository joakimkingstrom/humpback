import { useEffect, useRef } from 'react'
import type { Lyrics } from '../api/player'

/** Lyrics following the track at `ms`: the line being sung lit (and kept in view), its words
 * lit as they're sung when they're timed. `onSeek`: a click on a line goes there. */
export function LyricLines({ lyrics, ms, onSeek }: { lyrics: Lyrics; ms: number; onSeek?: (seconds: number) => void }) {
  const box = useRef<HTMLOListElement>(null)
  const lines = lyrics.lines
  const timed = lyrics.kind === 'word' || lyrics.kind === 'synced'
  const clicks = timed && onSeek !== undefined
  let now = -1
  if (timed) for (let i = 0; i < lines.length; i++) if ((lines[i].time_ms ?? 0) <= ms) now = i
  useEffect(() => {
    // The panel's list scrolls (not the page: scrollIntoView would shift the whole view).
    const el = box.current?.children[now] as HTMLElement | undefined
    const scroller = box.current?.parentElement
    if (now < 0 || !el || !scroller) return
    scroller.scrollTo?.({ top: el.offsetTop - scroller.clientHeight / 2 + el.offsetHeight / 2, behavior: 'smooth' })
  }, [now])
  return (
    <>
      <ol ref={box} className="space-y-3 py-[30vh] font-display text-xl font-bold leading-snug">
        {lines.map((line, i) => (
          <li key={i}>
            <button
              type="button"
              disabled={!clicks}
              onClick={() => line.time_ms !== null && onSeek?.(line.time_ms / 1000)}
              className={`text-left transition-colors ${clicks ? '' : 'cursor-default'} ${
                !timed || i === now ? 'text-text' : i < now ? 'text-muted/70' : 'text-muted'
              } ${clicks && i !== now ? 'hover:text-text' : ''}`}
            >
              {line.words.length && i === now
                ? line.words.map((w, j) => (
                    <span key={j} className={w.time_ms <= ms ? 'text-accent' : ''}>
                      {w.text}{' '}
                    </span>
                  ))
                : line.text || '♪'}
            </button>
          </li>
        ))}
      </ol>
      {/* (Found by a plugin: who to thank, at the end, as the source asks.) */}
      {lyrics.credit && <p className="-mt-[28vh] pb-6 text-sm text-muted">{lyrics.credit}</p>}
    </>
  )
}
