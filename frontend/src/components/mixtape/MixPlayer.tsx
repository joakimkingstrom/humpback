import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from 'react'
import { counter, SIDE_S, side as sideOf, sideSplit, TAPE_SOUNDS, where as whereOn, type MixKind, type MixLook } from '../../player/mixtape'
import { tapeSound, type TapeSound } from '../../player/tapeSound'
import { Wordmark } from '../Mark'
import { Tooltip } from '../Tooltip'
import { endClunk, keyClunk, plasticClick, windPitch, windStart, windStop, windStrain } from './deckSounds'
import { MixCase, MixNote, type MixSong } from './MixCase'

type Mode = 'stop' | 'play' | 'ff' | 'rew'
const WIND = 20 // fast forward and rewind: twenty times as fast (a side in two and a quarter minutes)

/**
 * A mix tape or a CD, opened from its link (or tried in the maker, as they'll see it): shut in
 * its case at first; a click opens it. A CD: the lid swings open (its inside is the track list)
 * and it plays, spinning, with the usual buttons. A tape: the case opens, the cassette slides
 * out onto the table and it plays; it's a tape, so no skipping: rewind and fast forward (and
 * their sound), stop, and turn it over (where side A stopped is where side B starts).
 */
export function MixPlayer({
  kind,
  look,
  songs,
  seconds,
  picture,
  by,
  lasts,
  stream,
  top,
  end,
}: {
  kind: MixKind
  look: MixLook
  songs: MixSong[]
  seconds: number[]
  picture: string | null
  by: string
  /** "until Dec 24", "until it's revoked". */
  lasts: string
  stream: (n: number) => string
  /** Instead of the usual header (the maker's preview: a way back). */
  top?: ReactNode
  /** At the end of the usual header (a link's page: open it in the app). */
  end?: ReactNode
}) {
  const tape = kind === 'tape'
  const audio = useRef<HTMLAudioElement>(null)
  const sound = useRef<TapeSound | null>(null)
  const flip = useRef<HTMLDivElement | null>(null)
  const [open, setOpen] = useState(false)
  const [out, setOut] = useState(false)
  const [slide] = useState(() => ({
    x: 440 + Math.random() * 40,
    y: -40 + Math.random() * 80,
    r: -90 + (4 + Math.random() * 9) * (Math.random() < 0.5 ? -1 : 1),
  }))
  // A phone: the note, the case and the tape one under another, to scroll down through.
  const narrow = useNarrow()
  const stage = useRef<HTMLDivElement>(null)
  const [problem, setProblem] = useState<string | null>(null)
  const [toast, setToast] = useState<string | null>(null)
  // A CD.
  const [at, setAt] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [time, setTime] = useState(0)
  // A tape: which side's up, where on it, and what the deck's doing.
  const [ready, setReady] = useState(false)
  const [tapeSide, setTapeSide] = useState<'A' | 'B'>('A')
  const [pos, setPos] = useState(0)
  const [mode, setMode] = useState<Mode>('stop')
  const [soundOn, setSoundOn] = useState(true)
  const deck = useRef({ side: 'A' as 'A' | 'B', pos: 0, mode: 'stop' as Mode, ending: false, song: -1, timers: [] as number[] })

  const later = (fn: () => void, ms: number) => deck.current.timers.push(window.setTimeout(fn, ms))
  // (A phone: the view follows the tape as it comes out onto the table, or the CD as it opens.)
  useEffect(() => {
    if (!narrow || !open || (tape && !out)) return
    const t = window.setTimeout(
      () => {
        const target = stage.current?.querySelector(tape ? '.mt-c3' : '.mt-case') ?? stage.current
        target?.scrollIntoView?.({ behavior: 'smooth', block: 'center' })
      },
      tape ? 1200 : 600,
    )
    return () => window.clearTimeout(t)
  }, [narrow, open, out, tape])
  useEffect(() => {
    const d = deck.current
    return () => {
      for (const t of d.timers) window.clearTimeout(t)
      windStop(true)
      sound.current?.close()
      sound.current = null
    }
  }, [])
  useEffect(() => {
    if (!toast) return
    const t = window.setTimeout(() => setToast(null), 3200)
    return () => window.clearTimeout(t)
  }, [toast])

  /** The tape's sound, put in at the first play (Web Audio needs a click first). */
  const withSound = () => {
    const el = audio.current
    if (!tape || !el || sound.current) return
    try {
      sound.current = tapeSound(el, look.sound, soundOn)
    } catch {
      sound.current = null // (the clean file, then)
    }
  }

  // --- a CD -------------------------------------------------------------------------------
  const playAt = (n: number) => {
    const el = audio.current
    if (!el || !songs[n]) return
    setAt(n)
    setProblem(null)
    el.src = stream(n)
    void el.play().catch(() => setPlaying(false))
  }
  const toggle = () => {
    const el = audio.current
    if (!el) return
    if (!el.src) return playAt(at)
    if (el.paused) void el.play().catch(() => setPlaying(false))
    else el.pause()
  }

  // --- a tape -----------------------------------------------------------------------------
  const sync = () => {
    const d = deck.current
    setPos(d.pos)
    setMode(d.mode)
    setTapeSide(d.side)
  }
  /** Play from where the tape is: the song there (from that far in), or the blank tape. */
  const roll = () => {
    const d = deck.current
    const el = audio.current
    if (!el) return
    const w = whereOn(seconds, d.side, d.pos, look.side_a ?? null)
    if (!w) {
      d.song = -1
      el.pause()
      return
    }
    withSound()
    if (d.song !== w.n || !el.src) {
      d.song = w.n
      el.src = stream(w.n)
      if (w.at > 0.5) el.addEventListener('loadedmetadata', () => (el.currentTime = w.at), { once: true })
    } else {
      el.currentTime = w.at
    }
    void el.play().catch(() => undefined)
  }
  const setDeck = (m: Mode, auto = false, silent = false) => {
    const d = deck.current
    d.ending = false
    if (!auto && d.mode === m && (m === 'ff' || m === 'rew')) m = 'stop' // (pressing a winding key again stops it)
    if (!auto && m === 'play' && d.pos >= SIDE_S - 0.5) {
      setToast(`The end of side ${d.side}: turn the tape over`)
      return
    }
    if (!auto && d.mode === m) return
    d.mode = m
    if (!silent) keyClunk(auto ? 0.6 : 1)
    if (m === 'ff' || m === 'rew') windStart(m)
    else windStop()
    if (m === 'play') roll()
    else audio.current?.pause()
    sound.current?.playing(m === 'play')
    sync()
  }
  /** The end of the side (or its start): the deck stops itself. Winding, the tape pulls tight
   * and the motor groans against it, then the key pops up. */
  const ends = () => {
    const d = deck.current
    if (d.ending) return
    if (d.mode === 'play') return setDeck('stop', true)
    d.ending = true
    windStrain()
    later(() => {
      if (!d.ending) return
      d.ending = false
      endClunk()
      windStop(true)
      setDeck('stop', true, true)
    }, 2400)
  }
  // The deck's clock: winding moves the tape twenty times as fast; playing the blank tape at the
  // end of a side, as fast as it plays (the music moves it while a song plays).
  useEffect(() => {
    if (mode === 'stop') return
    const t = window.setInterval(() => {
      const d = deck.current
      if (d.ending || d.mode === 'stop') return
      if (d.mode === 'play' && d.song >= 0) return
      const v = d.mode === 'play' ? 1 : d.mode === 'ff' ? WIND : -WIND
      d.pos = Math.max(0, Math.min(SIDE_S, d.pos + v * 0.25))
      if ((v > 0 && d.pos >= SIDE_S) || (v < 0 && d.pos <= 0)) ends()
      else windPitch(d.pos / SIDE_S)
      setPos(d.pos)
    }, 250)
    return () => window.clearInterval(t)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mode])
  const turn = () => {
    const d = deck.current
    const el = flip.current
    if (!el || el.dataset.turning) return
    if (d.mode !== 'stop') setDeck('stop')
    const from = d.side === 'A' ? 0 : 180
    el.dataset.turning = '1'
    plasticClick()
    const done = () => {
      d.side = d.side === 'A' ? 'B' : 'A'
      d.pos = SIDE_S - d.pos
      d.song = -1
      el.style.transform = d.side === 'B' ? 'rotateY(180deg)' : ''
      delete el.dataset.turning
      plasticClick()
      sync()
    }
    if (!el.animate) return done()
    // Picked up, turned over in the air, put down again.
    el.animate(
      [
        { transform: `translateZ(0) rotateY(${from}deg)` },
        { transform: `translateZ(120px) rotateY(${from + 60}deg)`, offset: 0.3 },
        { transform: `translateZ(150px) rotateY(${from + 120}deg)`, offset: 0.6 },
        { transform: `translateZ(0) rotateY(${from + 180}deg)` },
      ],
      { duration: 900, easing: 'cubic-bezier(.45, 0, .3, 1)' },
    ).onfinish = done
  }

  const openCase = () => {
    if (open) return
    setOpen(true)
    plasticClick()
    // Start loading the first song now, so it can start the moment it's open.
    const el = audio.current
    if (el) {
      el.preload = 'auto'
      el.src = stream(0)
      deck.current.song = 0
    }
    if (!tape) return later(() => playAt(0), 1000)
    later(() => setOut(true), 1150) // once it's open, the tape slides out
    later(() => {
      setReady(true)
      setDeck('play', true)
    }, 2250)
  }

  const songAt = tape ? (ready ? (whereOn(seconds, tapeSide, pos, look.side_a ?? null)?.n ?? -1) : -1) : at
  const now = songAt >= 0 ? songs[songAt] : null
  useEffect(() => {
    if (!('mediaSession' in navigator) || !now) return
    navigator.mediaSession.metadata = new MediaMetadata({
      title: now.title,
      artist: now.artist ?? '',
      album: look.title,
      ...(picture ? { artwork: [{ src: picture }] } : {}),
    })
  }, [now, look.title, picture])

  const onTime = (el: HTMLAudioElement) => {
    if (!tape) return setTime(el.currentTime)
    const d = deck.current
    if (d.mode !== 'play' || d.song < 0) return
    const s = sideOf(seconds, d.side, look.side_a ?? null).find((x) => x.n === d.song)
    if (!s) return
    d.pos = Math.min(s.start + s.length - 0.01, s.start + el.currentTime)
    setPos(d.pos)
  }
  const onEnded = () => {
    if (!tape) {
      if (songs[at + 1]) playAt(at + 1)
      else setPlaying(false)
      return
    }
    // On to the next song on the side (or the blank tape after the last).
    const d = deck.current
    const s = sideOf(seconds, d.side, look.side_a ?? null).find((x) => x.n === d.song)
    if (!s || d.mode !== 'play') return
    d.pos = s.start + s.length
    d.song = -1
    roll()
    setPos(d.pos)
  }

  const noteThere = !!look.message.trim()
  const shown = (tape && ready) || (!tape && open)
  const fill = tape ? pos / SIDE_S : now ? Math.min(1, time / Math.max(1, seconds[at] || 1)) : 0
  const sideNow = tape ? sideOf(seconds, tapeSide, look.side_a ?? null) : []
  // (Each side's tracks are numbered from 1.)
  const onSide = tapeSide === 'B' ? songAt - sideSplit(seconds, look.side_a ?? null) + 1 : songAt + 1
  const nowLine = tape ? (
    <>
      Side {tapeSide} · <span className="mt-counter">{counter(pos)}</span> ·{' '}
      {mode === 'ff' ? (
        'fast forward'
      ) : mode === 'rew' ? (
        'rewinding'
      ) : now ? (
        <>
          {onSide}. {now.artist ? `${now.artist} · ` : ''}
          <b className="text-white">{now.title}</b>
        </>
      ) : pos >= SIDE_S - 0.5 ? (
        `the end of side ${tapeSide}: turn it over`
      ) : sideNow.length ? (
        'blank tape'
      ) : (
        'nothing on this side'
      )}
    </>
  ) : now ? (
    <>
      {at + 1}. {now.artist ? `${now.artist} · ` : ''}
      <b className="text-white">{now.title}</b>
    </>
  ) : null

  return (
    <div
      className={`mt-page fixed inset-0 z-50 text-[#f1efe9] ${narrow ? 'is-column flex flex-col overflow-y-auto overflow-x-hidden' : 'overflow-hidden'} ${tape ? `is-${mode}` : playing ? 'is-spinning' : ''}`}
      // (--reach: how far right of the middle what's on the table goes, for the note beside it.)
      style={
        {
          background: 'radial-gradient(120% 90% at 50% 20%, #2b2a2e, #121214)',
          '--reach': `${tape ? (open ? 440 : 170) : open ? 330 : 250}px`,
        } as CSSProperties
      }
      onContextMenu={(e) => e.preventDefault()}
    >
      <audio
        ref={audio}
        preload="none"
        controlsList="nodownload"
        onPlay={() => {
          setPlaying(true)
          if (!tape) setProblem(null)
        }}
        onPause={() => setPlaying(false)}
        onTimeUpdate={(e) => onTime(e.currentTarget)}
        onEnded={onEnded}
        onError={() => {
          if (!open) return
          setPlaying(false)
          setProblem('Can’t be played right now: the link may have reached its limit for now. Try again later.')
        }}
      />
      <header
        className={`z-10 flex items-center justify-between gap-3 text-[13px] text-[#f1efe9]/75 ${narrow ? 'relative shrink-0 flex-wrap px-5 pt-4' : 'absolute left-[max(1.5rem,var(--app-bar-left))] right-[max(1.5rem,var(--app-bar-right))] top-4'}`}
      >
        {top ?? (
          <>
            <Wordmark />
            <span className={narrow && end ? 'order-last w-full' : ''}>
              {by} {tape ? 'made you a mix tape' : 'burned you a CD'}
            </span>
            {end}
          </>
        )}
      </header>
      {narrow && noteThere && (
        <div className="flex shrink-0 flex-col items-center gap-4 px-6 pb-2 pt-10">
          <MixNote look={look} />
          <button
            type="button"
            onClick={() => stage.current?.scrollIntoView?.({ behavior: 'smooth', block: 'center' })}
            className="mt-hand mt-below flex flex-col items-center text-[24px] leading-none text-[#f1efe9]/80"
          >
            {tape ? 'Your tape is below' : 'Your CD is below'}
            <span aria-hidden className="text-[30px]">
              ↓
            </span>
          </button>
        </div>
      )}
      <div
        ref={stage}
        className={
          narrow
            ? 'relative grid shrink-0 items-start justify-items-center overflow-hidden pt-6 [perspective:1500px] transition-[height] duration-1000'
            : `absolute inset-x-0 top-[60px] bottom-[150px] grid place-items-center [perspective:1500px] ${noteThere ? 'right-[330px]' : ''}`
        }
        style={narrow ? { height: stageHeight(tape, open, fitFor(tape, open)) } : undefined}
      >
        <div
          className={narrow ? 'origin-top transition-[scale] duration-1000' : undefined}
          style={narrow ? { scale: String(fitFor(tape, open)) } : noteThere ? { scale: '.84' } : undefined}
        >
          <MixCase
            kind={kind}
            look={look}
            songs={songs}
            seconds={seconds}
            picture={picture}
            open={open}
            out={out}
            now={songAt}
            wound={tape ? pos / SIDE_S : 0}
            where="page"
            onOpen={openCase}
            onPick={tape ? undefined : playAt}
            flip={(el) => {
              flip.current = el
            }}
            slide={narrow && tape ? { x: -140, y: 520, r: slide.r } : slide}
          />
        </div>
      </div>
      {!narrow && <MixNote look={look} />}
      <div
        className={
          narrow
            ? `z-10 grid shrink-0 justify-items-center gap-2.5 px-4 pb-6 pt-6 ${open ? 'sticky bottom-0 bg-gradient-to-t from-[#121214] from-60% to-transparent pt-10' : ''}`
            : 'absolute inset-x-0 bottom-14 grid justify-items-center gap-2.5'
        }
      >
        {!open ? (
          <div className="mt-hand text-[26px] text-[#f1efe9]/80">{narrow ? 'Tap the case to open it ↑' : 'Open the case ↑'}</div>
        ) : tape && !ready ? null : tape ? (
          <>
            <div className="mt-keys">
              <DeckKey label="Rewind" down={mode === 'rew'} onClick={() => setDeck('rew')} d="M22 6l-9.5 6 9.5 6zM12 6l-9.5 6 9.5 6z" />
              <DeckKey label="Play" down={mode === 'play'} onClick={() => setDeck('play')} d="M7 4.5v15l13-7.5z" />
              <DeckKey label="Stop" down={mode === 'stop'} onClick={() => setDeck('stop')} d="M5 5h14v14H5z" />
              <DeckKey label="Fast forward" down={mode === 'ff'} onClick={() => setDeck('ff')} d="M2 6l9.5 6L2 18zM12 6l9.5 6L12 18z" />
              <Tooltip content="Turn the tape over">
                <button
                  type="button"
                  className="mt-key"
                  onClick={turn}
                  aria-label={`Turn the tape over: side ${tapeSide === 'A' ? 'B' : 'A'}`}
                >
                  <svg
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth={2}
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    aria-hidden
                  >
                    <path d="M4 12a8 8 0 0 1 14-5.3L20 9M20 4v5h-5M20 12a8 8 0 0 1-14 5.3L4 15M4 20v-5h5" />
                  </svg>
                  <span>Side {tapeSide === 'A' ? 'B' : 'A'}</span>
                </button>
              </Tooltip>
            </div>
          </>
        ) : (
          <div className="flex items-center gap-2.5">
            <Round label="Previous" onClick={() => playAt(Math.max(0, at - 1))} d="M19 20 9 12l10-8v16ZM5 19V5" />
            <Tooltip content={playing ? 'Pause' : 'Play'}>
              <button
                type="button"
                aria-label={playing ? 'Pause' : 'Play'}
                onClick={toggle}
                className="flex size-[54px] items-center justify-center rounded-full bg-[#f1efe9] text-[#111]"
              >
                <svg viewBox="0 0 24 24" className="size-6" fill="currentColor" aria-hidden>
                  {playing ? <path d="M6 4.5h4v15H6zM14 4.5h4v15h-4z" /> : <path d="M7 4.5v15l13-7.5z" />}
                </svg>
              </button>
            </Tooltip>
            <Round label="Next" onClick={() => songs[at + 1] && playAt(at + 1)} d="m5 4 10 8-10 8V4ZM19 5v14" />
          </div>
        )}
        {shown && (
          <>
            <div className="h-[3px] w-[300px] overflow-hidden rounded-sm bg-white/15">
              <i className="block h-full bg-[#f1efe9]" style={{ width: `${fill * 100}%` }} />
            </div>
            <div className="text-[13px] text-[#f1efe9]/75" aria-live="polite">
              {nowLine}
            </div>
            {tape && (
              <Tooltip
                content={
                  soundOn
                    ? `Tape sound (${TAPE_SOUNDS[look.sound][0].toLowerCase()}): click for the clean file`
                    : 'Clean file: click for tape sound'
                }
              >
                <button
                  type="button"
                  className="mt-snd"
                  aria-pressed={soundOn}
                  onClick={() => {
                    const v = !soundOn
                    setSoundOn(v)
                    sound.current?.set(v)
                    setToast(v ? 'Tape sound: on' : 'Tape sound off: the clean file')
                  }}
                >
                  <i />
                  Tape sound
                </button>
              </Tooltip>
            )}
          </>
        )}
        {problem && <p className="text-sm text-warn">{problem}</p>}
      </div>
      {toast && (
        <div
          role="status"
          className="absolute bottom-28 left-1/2 z-20 -translate-x-1/2 rounded-full bg-black/80 px-4 py-2 text-sm text-white shadow-lg"
        >
          {toast}
        </div>
      )}
      <footer
        className={`text-center text-xs text-[#f1efe9]/50 ${narrow ? 'shrink-0 px-6 pb-[max(1rem,env(safe-area-inset-bottom))]' : 'absolute inset-x-0 bottom-4'}`}
      >
        Listen only, no downloads · the link works {lasts} · made with Humpback
      </footer>
    </div>
  )
}

/** A phone's width (the column layout). */
function useNarrow(): boolean {
  const query = '(max-width: 767px)'
  const [narrow, setNarrow] = useState(() => window.matchMedia?.(query).matches ?? false)
  useEffect(() => {
    const q = window.matchMedia?.(query)
    if (!q?.addEventListener) return
    const changed = () => setNarrow(q.matches)
    q.addEventListener('change', changed)
    return () => q.removeEventListener('change', changed)
  }, [])
  return narrow
}

/** How much the case is shrunk to fit a phone's width: shut, as big as fits; open, smaller,
 * with the lid beside it (and the tape out below). */
function fitFor(tape: boolean, open: boolean): number {
  const room = window.innerWidth - 32
  const wide = tape ? (open ? 600 : 320) : open ? 740 : 400
  return Math.min(tape ? 0.95 : 1.3, room / wide)
}

/** The phone's stage: the case, and the tape out under it once it's open. */
function stageHeight(tape: boolean, open: boolean, fit: number): number {
  const tall = tape ? (open ? 930 : 500) : open ? 400 : 430
  return Math.round(tall * fit)
}

function DeckKey({ label, down, onClick, d }: { label: string; down: boolean; onClick: () => void; d: string }) {
  return (
    <Tooltip content={label}>
      <button type="button" className={`mt-key ${down ? 'is-down' : ''}`} aria-label={label} aria-pressed={down} onClick={onClick}>
        <svg viewBox="0 0 24 24" fill="currentColor" aria-hidden>
          <path d={d} />
        </svg>
      </button>
    </Tooltip>
  )
}

function Round({ label, onClick, d }: { label: string; onClick: () => void; d: string }) {
  return (
    <Tooltip content={label}>
      <button
        type="button"
        aria-label={label}
        onClick={onClick}
        className="flex size-[42px] items-center justify-center rounded-full text-[#f1efe9]/80 hover:bg-white/10 hover:text-white"
      >
        <svg
          viewBox="0 0 24 24"
          className="size-5"
          fill="none"
          stroke="currentColor"
          strokeWidth={2}
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden
        >
          <path d={d} />
        </svg>
      </button>
    </Tooltip>
  )
}
