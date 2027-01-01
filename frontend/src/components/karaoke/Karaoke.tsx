import { useModalFocus } from '../../focus'
import { useQuery } from '@tanstack/react-query'
import { useEffect, useLayoutEffect, useMemo, useRef, useState, type CSSProperties, type ReactNode } from 'react'
import { imageUrl, useArtist } from '../../api/library'
import { fetchLyrics, type Lyrics, type QueueItem } from '../../api/player'
import { tellReceiver, useCast } from '../../player/cast'
import { current, playingTime, setVoiceQuieter, toggle, usePlayer } from '../../player/engine'
import {
  filled,
  karaokeAt,
  openKaraoke,
  singRowAt,
  singRows,
  timeline,
  useKaraoke,
  type KaraokeMode,
  type Line,
} from '../../player/karaoke'
import {
  openTvWindow,
  setTvKaraoke,
  setTvMode,
  setTvTweaks,
  TV_WINDOW_ICON,
  tvWindowGoing,
  useTvMode,
  useTvWindowOpen,
  type TvItem,
} from '../../player/tv'
import { Tooltip } from '../Tooltip'
import './karaoke.css'

/**
 * Karaoke and sing-along, full screen (as in docs/mockups/karaoke.html): the album's cover and
 * the artist's other covers panning and zooming behind; karaoke's two lines taking turns, each
 * word filling as it's sung (by the line: the line fills); sing-along's lyrics scrolling, the
 * line being sung lighting up. A mouse move shows the controls; Esc leaves. Casting to
 * Humpback's receiver, the TV shows it too (timed to what the TV plays); so does the TV window
 * (player/tv.ts), while this one stays the remote.
 */
export function Karaoke() {
  const mode = useKaraoke()
  const player = usePlayer()
  const item = current()
  useEffect(() => {
    if (mode && !item) openKaraoke(null)
  }, [mode, item])
  if (!mode || !item || player.libraryId === null) return null
  return <Screen mode={mode} libraryId={player.libraryId} item={item} />
}

const SIZES: [number, string][] = [
  [0.8, 'S'],
  [1, 'M'],
  [1.25, 'L'],
]

function Screen({ mode, libraryId, item }: { mode: KaraokeMode; libraryId: number; item: QueueItem }) {
  const player = usePlayer()
  const root = useRef<HTMLDivElement>(null)
  useModalFocus(root)
  const [awake, setAwake] = useState(true)
  const [quieter, setQuieter] = useState(false)
  const [nudge, setNudge] = useState(0)
  const [size, setSize] = useState(1)
  const lyrics = useQuery<Lyrics>({
    queryKey: ['player', libraryId, 'lyrics', item.item_key],
    queryFn: () => fetchLyrics(libraryId, item.item_key),
    staleTime: 60 * 60_000,
  })
  const lines = useMemo(() => timeline(lyrics.data, player.duration || Infinity), [lyrics.data, player.duration])
  const t = useClock() + nudge
  const covers = useCovers(libraryId, item)
  const tv = useCast()
  const byWord = lyrics.data?.kind === 'word'
  useOnTv(tv.connected && tv.own && !lyrics.isPending, { mode, itemKey: item.item_key, lines, byWord, nudge, size })
  // The TV window shows it too (its own switch changes only the TV), with this one's timing
  // nudge and size; back to what's playing there when this closes.
  useEffect(() => setTvMode(mode), [mode])
  useEffect(() => setTvTweaks({ nudge, size }), [nudge, size])
  useEffect(
    () => () => {
      setTvMode(null)
      setTvTweaks({ nudge: 0, size: 1 })
    },
    [],
  )
  const tvWindow = useTvWindowOpen()

  // Full screen while it's open (and the voice back as it was after); not with a TV window,
  // where this one is the remote.
  useEffect(() => {
    const el = root.current
    const entered =
      !tvWindow && !document.fullscreenElement && el?.requestFullscreen
        ? el.requestFullscreen().then(
            () => true,
            () => false,
          )
        : Promise.resolve(false)
    return () => {
      setVoiceQuieter(false)
      void entered.then((yes) => {
        if (yes && document.fullscreenElement) void document.exitFullscreen?.().catch(() => undefined)
      })
    }
  }, [])
  useEffect(() => {
    const key = (e: KeyboardEvent) => e.key === 'Escape' && openKaraoke(null)
    window.addEventListener('keydown', key)
    return () => window.removeEventListener('keydown', key)
  }, [])
  // Leaving full screen (the browser's own Esc) leaves karaoke too; not when it's for the TV
  // window (opening it leaves full screen), where this window is the remote.
  useEffect(() => {
    const left = () => !document.fullscreenElement && !tvWindowGoing() && openKaraoke(null)
    document.addEventListener('fullscreenchange', left)
    return () => document.removeEventListener('fullscreenchange', left)
  }, [])
  const timer = useRef(0)
  const wake = () => {
    setAwake(true)
    window.clearTimeout(timer.current)
    timer.current = window.setTimeout(() => setAwake(false), 3000)
  }
  useEffect(() => {
    timer.current = window.setTimeout(() => setAwake(false), 3000)
    return () => window.clearTimeout(timer.current)
  }, [])

  const none = lyrics.isSuccess && lines.length === 0
  const next = player.items[player.index + 1]
  return (
    <div
      ref={root}
      role="dialog"
      aria-modal="true"
      aria-label={mode === 'karaoke' ? 'Karaoke' : 'Sing along'}
      tabIndex={-1}
      className={`focus-in-box ko ${mode === 'sing' ? 'is-sing' : ''} ${awake ? 'is-awake' : ''}`}
      style={{ '--size': size } as CSSProperties}
      onMouseMove={wake}
      onKeyDown={wake}
    >
      <Covers covers={covers} />
      <div className="ko-shade" />
      {none ? (
        <div className="ko-none">
          <h2 className="font-display text-3xl font-bold">No lyrics to sing to</h2>
          <p className="mt-2 text-[#f1efe9]/75">{item.title} has no timed lyrics.</p>
          <p className="text-[#f1efe9]/75">{mode === 'karaoke' ? 'Karaoke' : 'Sing along'} carries on with the next track that has them.</p>
          {next && (
            <p className="mt-4 border-t border-white/10 pt-4 text-sm text-[#f1efe9]/60">
              Up next: <b className="text-[#f1efe9]">{[next.artist, next.title].filter(Boolean).join(' · ')}</b>
            </p>
          )}
        </div>
      ) : mode === 'karaoke' ? (
        <KaraokeLines key={item.item_id} lines={lines} t={t} item={item} byWord={byWord} />
      ) : (
        <SingAlong key={item.item_id} lines={lines} t={t} />
      )}

      <div className="ko-ctl">
        <div className="absolute inset-x-5 top-[18px] flex items-center justify-between">
          <Tooltip content="Leave (Esc)">
            <button type="button" className="ko-round ko-glass" aria-label="Leave" onClick={() => openKaraoke(null)}>
              <Icon d="M6 6l12 12M18 6 6 18" />
            </button>
          </Tooltip>
          <div className="ko-seg ko-glass" role="group" aria-label="Mode">
            {(
              [
                ['karaoke', 'Karaoke'],
                ['sing', 'Sing along'],
              ] as const
            ).map(([m, n]) => (
              <button key={m} type="button" aria-pressed={mode === m} onClick={() => openKaraoke(m)}>
                {n}
              </button>
            ))}
          </div>
          <Tooltip
            content={
              tvWindow ? 'The TV window is open (bring it forward)' : 'Show the lyrics in their own window, for a TV or a second screen'
            }
          >
            <button
              type="button"
              className="ko-round ko-glass"
              aria-label="Show it in a TV window"
              aria-pressed={tvWindow}
              onClick={openTvWindow}
            >
              <Icon d={TV_WINDOW_ICON} />
            </button>
          </Tooltip>
        </div>
        <div className="absolute inset-x-5 bottom-[18px] flex items-end justify-between gap-4">
          <div className="ko-glass flex min-w-72 items-center gap-3 rounded-[14px] py-2 pl-2 pr-3.5">
            {covers[0] && <img src={covers[0]} alt="" className="size-11 rounded-[7px] object-cover" />}
            <div className="min-w-0 flex-1">
              <b className="block truncate font-semibold">{item.title}</b>
              <span className="block truncate text-[12.5px] text-[#f1efe9]/60">{item.artist}</span>
              <div className="mt-1.5 h-[3px] overflow-hidden rounded-sm bg-white/15">
                <i
                  className="block h-full bg-accent"
                  style={{ width: `${player.duration ? Math.min(100, (player.position / player.duration) * 100) : 0}%` }}
                />
              </div>
            </div>
            <Tooltip content={player.status === 'playing' ? 'Pause' : 'Play'}>
              <button type="button" className="ko-ib" aria-label={player.status === 'playing' ? 'Pause' : 'Play'} onClick={toggle}>
                {player.status === 'playing' ? <Icon d="M6 4.5h4v15H6zM14 4.5h4v15h-4z" fill /> : <Icon d="M7 4.5v15l13-7.5z" fill />}
              </button>
            </Tooltip>
          </div>
          {!none && (
            <div className="ko-glass flex items-center gap-2.5 rounded-[14px] px-2.5 py-2">
              {/* (the voice is cut here, in the browser: not on the TV) */}
              {!tv.connected && (
                <>
                  <span className="ko-lbl">Voice</span>
                  <span className="ko-try">Try</span>
                  <div className="ko-seg is-small bg-white/5" role="group" aria-label="Voice">
                    <Tooltip content="The track as it is">
                      <button type="button" aria-pressed={!quieter} onClick={() => (setQuieter(false), setVoiceQuieter(false))}>
                        Normal
                      </button>
                    </Tooltip>
                    <Tooltip content="Turns down the middle of the stereo, where the singer usually is, and keeps the bass. It works better on some tracks than others.">
                      <button type="button" aria-pressed={quieter} onClick={() => (setQuieter(true), setVoiceQuieter(true))}>
                        Quieter
                      </button>
                    </Tooltip>
                  </div>
                  <span className="mx-1 w-px self-stretch bg-white/10" />
                </>
              )}
              <span className="ko-lbl">Lyrics</span>
              <Tooltip content="The lyrics a quarter of a second earlier">
                <button
                  type="button"
                  className="ko-ib"
                  aria-label="Lyrics earlier"
                  onClick={() => setNudge((n) => Math.round((n - 0.25) * 100) / 100)}
                >
                  <Icon d="M6 12h12" />
                </button>
              </Tooltip>
              <span className="min-w-[52px] text-center font-mono text-xs" aria-live="polite">
                {nudge === 0 ? 'on time' : `${nudge > 0 ? '+' : ''}${nudge.toFixed(2)} s`}
              </span>
              <Tooltip content="The lyrics a quarter of a second later">
                <button
                  type="button"
                  className="ko-ib"
                  aria-label="Lyrics later"
                  onClick={() => setNudge((n) => Math.round((n + 0.25) * 100) / 100)}
                >
                  <Icon d="M12 6v12M6 12h12" />
                </button>
              </Tooltip>
              <span className="mx-1 w-px self-stretch bg-white/10" />
              <span className="ko-lbl">Size</span>
              <div className="ko-seg is-small bg-white/5" role="group" aria-label="Size">
                {SIZES.map(([v, n]) => (
                  <button key={n} type="button" aria-pressed={size === v} onClick={() => setSize(v)}>
                    {n}
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}

const ms = (s: number) => Math.round(s * 1000) / 1000

/** The lines to Humpback's receiver, whenever they change (it times them itself, to what it
 * plays); closing, it goes back to what's playing. */
function useOnTv(on: boolean, k: { mode: KaraokeMode; itemKey: number; lines: Line[]; byWord: boolean; nudge: number; size: number }) {
  const { mode, itemKey, lines, byWord, nudge, size } = k
  const sent = useRef(false)
  useEffect(() => {
    if (!on) return
    sent.current = true
    const timed = lines.map((l) => ({
      t: ms(l.t),
      e: ms(l.e),
      text: l.text,
      words: l.words.map((w) => ({ t: ms(w.t), e: ms(w.e), text: w.text })),
    }))
    tellReceiver({ type: 'karaoke', mode, itemKey, lines: timed, byWord, nudge, size })
  }, [on, mode, itemKey, lines, byWord, nudge, size])
  useEffect(
    () => () => {
      if (sent.current) tellReceiver({ type: 'karaoke', mode: null })
    },
    [],
  )
}

/** The playing song's time, every frame (the words fill smoothly). */
function useClock(): number {
  const [t, setT] = useState(() => playingTime())
  useEffect(() => {
    let frame = 0
    const tick = () => {
      setT(playingTime())
      frame = requestAnimationFrame(tick)
    }
    frame = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(frame)
  }, [])
  return t
}

/** The album's cover, then the artist's other albums' (at most five in all). */
export function useCovers(libraryId: number, item: Pick<TvItem, 'thumb' | 'artist_item_key' | 'album_item_key'>): string[] {
  const artist = useArtist(libraryId, item.artist_item_key ?? 0)
  return useMemo(() => {
    const own = imageUrl(libraryId, item.thumb, 1200)
    const others = (artist.data?.albums ?? [])
      .filter((a) => a.item_key !== item.album_item_key && a.thumb)
      .map((a) => imageUrl(libraryId, a.thumb, 1200))
    return [own, ...others].filter((x): x is string => !!x).slice(0, 5)
  }, [libraryId, item.thumb, item.album_item_key, artist.data])
}

const MOVES = [
  ['1.08', '-2%', '-1%', '1.24', '2%', '1.5%'],
  ['1.22', '2%', '-2%', '1.06', '-2%', '1%'],
  ['1.1', '-1%', '2%', '1.26', '1%', '-2%'],
]

/** The covers, each slowly panning and zooming, fading into the next. */
export function Covers({ covers }: { covers: string[] }) {
  const box = useRef<HTMLDivElement>(null)
  const key = covers.join('|')
  useEffect(() => {
    const el = box.current
    if (!el) return
    let n = 0
    const still = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches === true
    const step = () => {
      const pics = [...el.children] as HTMLElement[]
      if (!pics.length) return
      const pic = pics[n % pics.length]
      const [s0, x0, y0, s1, x1, y1] = MOVES[n % MOVES.length]
      pics.forEach((p) => p.classList.toggle('is-on', p === pic))
      if (!still && pic.animate)
        pic.animate([{ transform: `scale(${s0}) translate(${x0}, ${y0})` }, { transform: `scale(${s1}) translate(${x1}, ${y1})` }], {
          duration: 13000,
          easing: 'ease-in-out',
          fill: 'forwards',
        })
      n++
    }
    step()
    const t = window.setInterval(step, 10500)
    return () => window.clearInterval(t)
  }, [key])
  return (
    <div ref={box} className="ko-kb" aria-hidden>
      {covers.map((c) => (
        <div key={c} style={{ backgroundImage: `url("${c}")` }} />
      ))}
    </div>
  )
}

/** Karaoke: a title card, then two lines taking turns; dots to count in, instrumental bits. */
export function KaraokeLines({
  lines,
  t,
  item,
  byWord,
}: {
  lines: Line[]
  t: number
  item: Pick<TvItem, 'title' | 'artist'>
  byWord: boolean
}) {
  const at = karaokeAt(lines, t)
  return (
    <>
      <div className={`ko-card ${at.title ? '' : 'is-gone'}`} aria-hidden={!at.title}>
        <small>Karaoke · lyrics {byWord ? 'by the word' : 'by the line'}</small>
        <h2>{item.title}</h2>
        <p>{item.artist}</p>
      </div>
      <div className="ko-inst" style={{ opacity: at.instrumental !== null || at.done ? 1 : 0 }}>
        {at.done ? (
          'Thanks for singing'
        ) : at.instrumental !== null ? (
          <>
            Instrumental<small>{at.instrumental} s to go</small>
          </>
        ) : null}
      </div>
      <div className="ko-lines">
        <div className="ko-dots" aria-hidden>
          {[0, 1, 2].map((k) => (
            <i key={k} className={k < 3 - at.dots ? 'is-off' : ''} />
          ))}
        </div>
        {at.slots.map((i, s) => (
          <KaraokeLine key={s} line={i >= 0 ? lines[i] : null} t={t} waiting={i !== at.sung} />
        ))}
      </div>
    </>
  )
}

function KaraokeLine({ line, t, waiting }: { line: Line | null; t: number; waiting: boolean }) {
  if (!line) return <div className="ko-line is-gone" />
  const parts = line.words.length
    ? line.words.map((w) => ({ text: w.text, f: filled(t, w.t, w.e) }))
    : [{ text: line.text, f: filled(t, line.t, line.e) }]
  return (
    <div className={`ko-line ${waiting ? 'is-waiting' : ''}`}>
      {parts.map((p, k) => (
        <span key={k}>
          {k > 0 && ' '}
          <span className="ko-w" data-t={p.text} style={{ '--f': `${p.f * 100}%` } as CSSProperties}>
            {p.text}
          </span>
        </span>
      ))}
    </div>
  )
}

/** Sing along: the lyrics scrolling, the line being sung in the middle. */
export function SingAlong({ lines, t }: { lines: Line[]; t: number }) {
  const rows = useMemo(() => singRows(lines), [lines])
  const cur = singRowAt(rows, lines, t)
  const box = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    const el = box.current
    const row = el?.children[Math.min(cur, rows.length - 1)] as HTMLElement | undefined
    if (!el || !row) return
    const h = el.parentElement!.clientHeight
    el.style.transform = `translateY(${h * 0.42 - row.offsetTop - row.offsetHeight / 2}px)`
  }, [cur, rows.length])
  return (
    <div ref={box} className="ko-sing">
      {rows.map((r, k) => {
        const line = lines[r.line]
        const state = k === cur ? 'is-cur' : k < cur ? 'is-past' : ''
        if (r.gap)
          return (
            <div key={`g${r.line}`} className={`ko-row is-gap ${state}`} aria-hidden>
              • • •
            </div>
          )
        return (
          <div key={r.line} className={`ko-row ${state}`}>
            {line.words.length ? (
              line.words.map((w, i) => (
                <span key={i}>
                  {i > 0 && ' '}
                  <span className={`ko-sw ${t >= w.t ? 'is-sung' : ''}`}>{w.text}</span>
                </span>
              ))
            ) : (
              <span className="ko-sw is-sung">{line.text}</span>
            )}
          </div>
        )
      })}
    </div>
  )
}

function Icon({ d, fill = false }: { d: string; fill?: boolean }): ReactNode {
  return (
    <svg
      viewBox="0 0 24 24"
      className="size-5"
      fill={fill ? 'currentColor' : 'none'}
      stroke={fill ? 'none' : 'currentColor'}
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden
    >
      <path d={d} />
    </svg>
  )
}

/**
 * The TV window's karaoke and sing-along: its lines, for what's playing, fetched here whenever
 * the TV shows them (whether karaoke's open in this window or not). In Layout, once.
 */
export function TvKaraokeFeed() {
  const { mode, tweaks } = useTvMode()
  const open = useTvWindowOpen()
  const player = usePlayer()
  const item = player.items[player.index]
  const libraryId = player.libraryId
  const on = Boolean(mode && open && item && libraryId !== null)
  const lyrics = useQuery<Lyrics>({
    queryKey: ['player', libraryId, 'lyrics', item?.item_key],
    queryFn: () => fetchLyrics(libraryId!, item!.item_key),
    enabled: on,
    staleTime: 60 * 60_000,
  })
  const lines = useMemo(() => timeline(lyrics.data, player.duration || Infinity), [lyrics.data, player.duration])
  const byWord = lyrics.data?.kind === 'word'
  const ready = on && lyrics.isSuccess
  useEffect(() => setTvKaraoke(ready && mode ? { mode, lines, byWord, ...tweaks } : null), [ready, mode, lines, byWord, tweaks])
  return null
}
