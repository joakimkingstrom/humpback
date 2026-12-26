import { useEffect, useRef, useState, type CSSProperties } from 'react'
import { imageUrl } from '../api/library'
import { Covers, KaraokeLines, SingAlong, useCovers } from '../components/karaoke/Karaoke'
import '../components/karaoke/karaoke.css'
import { Mark } from '../components/Mark'
import { TvGameView } from '../components/TvGame'
import { askKaraoke, tvTime, useTvState, type TvState } from '../player/tv'
import type { KaraokeMode } from '../player/karaoke'

/**
 * The TV window (player/tv.ts): what's playing, or karaoke and sing-along, big and without
 * controls, following the player in the window that opened it. Made to be put on a TV (an Apple
 * TV as a display over AirPlay) or a second screen and made full screen there: a double click
 * (or the button a mouse move shows) does that. While a game's on (Play → Games), it shows the
 * game instead, and the player's window is the remote.
 */
export function TvPage() {
  const state = useTvState()
  const t = useFrameTime(state)
  const [awake, setAwake] = useState(true)
  const timer = useRef(0)
  const wake = () => {
    setAwake(true)
    window.clearTimeout(timer.current)
    timer.current = window.setTimeout(() => setAwake(false), 2500)
  }
  useEffect(() => {
    document.title = 'Humpback · TV'
    timer.current = window.setTimeout(() => setAwake(false), 2500)
    return () => window.clearTimeout(timer.current)
  }, [])
  const full = () =>
    void (document.fullscreenElement ? document.exitFullscreen?.() : document.documentElement.requestFullscreen?.())?.catch(() => undefined)
  const item = state?.item
  const k = state?.karaoke
  const game = state?.game ?? null
  return (
    <div
      className={`ko ${k?.mode === 'sing' || !k ? 'is-sing' : ''} ${awake ? 'is-awake' : ''}`}
      style={{ '--size': k?.size ?? 1 } as CSSProperties}
      onMouseMove={wake}
      onDoubleClick={full}
    >
      {game ? (
        <TvGameView view={game} />
      ) : !state || !item || state.libraryId === null ? (
        <Waiting connected={Boolean(state)} />
      ) : (
        <Showing state={state} libraryId={state.libraryId} t={t} />
      )}
      <div
        className={`absolute right-5 top-5 flex items-center gap-2 transition-opacity ${awake ? 'opacity-100' : 'pointer-events-none opacity-0'}`}
      >
        {/* What it shows: asked of the player's window (karaoke's lines come from there). */}
        {state?.item && !game && (
          <div role="radiogroup" aria-label="Show" className="flex rounded-full bg-white/10 p-1 backdrop-blur">
            {(
              [
                [null, 'Now playing'],
                ['karaoke', 'Karaoke'],
                ['sing', 'Sing-along'],
              ] as [KaraokeMode | null, string][]
            ).map(([m, name]) => (
              <button
                key={name}
                type="button"
                role="radio"
                aria-checked={(k?.mode ?? null) === m}
                onClick={() => askKaraoke(m)}
                className={`rounded-full px-3.5 py-1.5 text-sm font-semibold ${(k?.mode ?? null) === m ? 'bg-white/90 text-[#111]' : 'text-[#f1efe9] hover:bg-white/10'}`}
              >
                {name}
              </button>
            ))}
          </div>
        )}
        <button
          type="button"
          onClick={full}
          className="rounded-full bg-white/10 px-4 py-2 text-sm font-semibold text-[#f1efe9] backdrop-blur"
        >
          Full screen
        </button>
      </div>
    </div>
  )
}

function Showing({ state, libraryId, t }: { state: TvState; libraryId: number; t: number }) {
  const item = state.item!
  const covers = useCovers(libraryId, item)
  const k = state.karaoke
  return (
    <>
      <Covers covers={covers} />
      <div className="ko-shade" />
      {k ? (
        k.lines.length === 0 ? (
          <div className="ko-none">
            <h2 className="font-display text-4xl font-bold">No lyrics to sing to</h2>
            <p className="mt-2 text-xl text-[#f1efe9]/75">{item.title} has no timed lyrics.</p>
          </div>
        ) : k.mode === 'karaoke' ? (
          <KaraokeLines key={item.item_id} lines={k.lines} t={t + k.nudge} item={item} byWord={k.byWord} />
        ) : (
          <SingAlong key={item.item_id} lines={k.lines} t={t + k.nudge} />
        )
      ) : (
        <NowPlaying state={state} libraryId={libraryId} t={t} />
      )}
    </>
  )
}

/** What's playing, as on Humpback's Chromecast receiver: the cover, the track, the time. */
function NowPlaying({ state, libraryId, t }: { state: TvState; libraryId: number; t: number }) {
  const item = state.item!
  const cover = imageUrl(libraryId, item.thumb, 1200)
  const clock = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`
  return (
    <div className="absolute inset-0 flex items-center gap-[6vw] px-[8vw]">
      {cover && (
        <img
          src={cover}
          alt=""
          className="aspect-square w-[34vw] max-w-[62vh] rounded-[1.4vw] object-cover shadow-[0_3vw_6vw_rgba(0,0,0,.55)]"
        />
      )}
      <div className="min-w-0 flex-1">
        <small className="text-[1.1vw] font-bold uppercase tracking-[.18em] text-accent">Playing from Humpback</small>
        <h1 className="font-display mt-[0.5vw] line-clamp-3 text-[4.6vw] font-extrabold leading-[1.35] tracking-tight">{item.title}</h1>
        <p className="mt-[0.5vw] line-clamp-2 text-[2vw] text-[#f1efe9]/80">{[item.artist, item.album].filter(Boolean).join(' · ')}</p>
        {state.duration > 0 && (
          <div className="mt-[3vw]">
            <div className="h-[0.45vw] overflow-hidden rounded-full bg-white/15">
              <i className="block h-full bg-accent" style={{ width: `${Math.min(100, (t / state.duration) * 100)}%` }} />
            </div>
            <div className="mt-[0.8vw] flex justify-between font-mono text-[1.2vw] text-[#f1efe9]/60">
              <span>{clock(t)}</span>
              <span>-{clock(Math.max(0, state.duration - t))}</span>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}

function Waiting({ connected }: { connected: boolean }) {
  return (
    <div className="absolute inset-0 flex flex-col items-center justify-center gap-4 text-center">
      <Mark className="size-20" />
      <p className="font-display text-3xl font-bold">humpback</p>
      <p className="max-w-md text-[#f1efe9]/65">
        {connected ? 'Nothing playing yet.' : 'Waiting for the player: keep the window that opened this one open.'} Put this window on the
        TV, then double-click for full screen.
      </p>
    </div>
  )
}

/** The track's time, every frame. */
function useFrameTime(state: TvState | null): number {
  const latest = useRef(state)
  useEffect(() => {
    latest.current = state
  })
  const [t, setT] = useState(0)
  useEffect(() => {
    let frame = 0
    const tick = () => {
      setT(tvTime(latest.current))
      frame = requestAnimationFrame(tick)
    }
    frame = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(frame)
  }, [])
  return t
}
