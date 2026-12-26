import { useQuery } from '@tanstack/react-query'
import { lazy, Suspense, useEffect, useRef, useState, type CSSProperties } from 'react'
import { useParams } from 'react-router'
import { fetchPublicShare, publicCover, publicStream, reportListened, type PublicShare } from '../api/sharing'
import { formatDate } from '../format'
import { Wordmark } from '../components/Mark'
import { MixPlayer } from '../components/mixtape/MixPlayer'
import { loadHand, OWN_HAND } from '../player/mixtape'
import { OpenInApp } from '../components/OpenInApp'
import { Tooltip } from '../components/Tooltip'

// (The soniverse's map only when the link is one.)
const SoniverseVisit = lazy(() => import('./SoniversePage').then((m) => ({ default: m.SoniverseVisit })))

/**
 * A public link's page (/s/{token}), outside the app and without logging in (as in the Play
 * mockup): like now playing, for an album (its cover turns over to its songs) or a song; or a
 * mix tape or a CD, shut in its case until it's opened. Listening only: songs come in ranges
 * from the link, with nothing to download. Or a soniverse, to look around.
 */
export function SharePage() {
  const token = useParams().token ?? ''
  const share = useQuery({ queryKey: ['public-share', token], queryFn: () => fetchPublicShare(token), retry: false, staleTime: Infinity })
  useListened(token)
  useEffect(() => {
    document.title = share.data ? `${share.data.title} · Humpback` : 'Humpback'
  }, [share.data])
  // A mix written in a font offered in Settings: its file, from this server, by the link.
  const hand = share.data?.look?.hand ?? ''
  useEffect(() => {
    if (hand.startsWith(OWN_HAND)) loadHand(hand.slice(OWN_HAND.length), `/api/s/${encodeURIComponent(token)}/font`)
  }, [hand, token])
  if (share.isPending) return <div className="min-h-dvh bg-bg" />
  if (share.isError || !share.data)
    return (
      <div className="flex min-h-dvh flex-col items-center justify-center gap-3 bg-bg p-6 text-center text-text">
        <Wordmark />
        <h1 className="font-display text-xl font-bold">This link doesn’t work any more</h1>
        <p className="max-w-sm text-sm text-muted">It may have been revoked or expired. Ask whoever sent it for a new one.</p>
      </div>
    )
  const mix = share.data
  if (mix.kind === 'soniverse')
    return (
      <div className="flex min-h-dvh flex-col gap-3 bg-bg p-4 text-text">
        <header className="flex flex-wrap items-end justify-between gap-3 px-1">
          <div>
            <h1 className="font-display text-2xl font-bold">{mix.by}’s soniverse</h1>
            <p className="text-sm text-muted">Artists placed by what they sound like</p>
          </div>
          <Tooltip content="Humpback is a music server you run yourself">
            <a href="https://gethumpback.app" target="_blank" rel="noreferrer" className="text-sm text-muted hover:text-text">
              Made with Humpback
            </a>
          </Tooltip>
        </header>
        <Suspense fallback={<div className="flex-1" />}>
          <SoniverseVisit token={token} by={mix.by} shows={mix.soniverse ?? { names: true, tracks: false }} />
        </Suspense>
        <footer className="text-center text-xs text-muted">
          Look around only: nothing on it plays · the link works{' '}
          {mix.expires_at ? `until ${formatDate(mix.expires_at)}` : 'until it’s revoked'}
        </footer>
      </div>
    )
  if ((mix.kind === 'tape' || mix.kind === 'cd') && mix.look)
    return (
      <MixPlayer
        kind={mix.kind}
        look={mix.look}
        songs={mix.tracks.map((t) => ({ title: t.title, artist: t.artist }))}
        seconds={mix.tracks.map((t) => (t.duration_ms ?? 0) / 1000)}
        picture={mix.picture ? publicCover(token, 600) : null}
        by={mix.by}
        lasts={mix.expires_at ? `until ${formatDate(mix.expires_at)}` : 'until it’s revoked'}
        stream={(n) => publicStream(token, n)}
        end={<OpenInApp token={token} />}
      />
    )
  return <Player token={token} share={mix} />
}

function clock(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds))
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`
}

function Player({ token, share }: { token: string; share: PublicShare }) {
  const audio = useRef<HTMLAudioElement>(null)
  const [at, setAt] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [time, setTime] = useState(0)
  const [length, setLength] = useState(0)
  const [flipped, setFlipped] = useState(false)
  const [problem, setProblem] = useState<string | null>(null)
  const [started, setStarted] = useState(false)
  const album = share.kind === 'album'
  const song = share.tracks[at]
  const cover = publicCover(token, 1000)

  const playAt = (n: number) => {
    const el = audio.current
    if (!el || !share.tracks[n]) return
    setAt(n)
    setStarted(true)
    setProblem(null)
    el.src = publicStream(token, n)
    void el.play().catch(() => setPlaying(false))
  }
  const toggle = () => {
    const el = audio.current
    if (!el) return
    if (!el.src) return playAt(at)
    if (el.paused) void el.play().catch(() => setPlaying(false))
    else el.pause()
  }

  useEffect(() => {
    if (!('mediaSession' in navigator) || !song) return
    navigator.mediaSession.metadata = new MediaMetadata({
      title: song.title,
      artist: song.artist ?? share.artist ?? '',
      album: album ? share.title : '',
      artwork: [{ src: publicCover(token, 512), sizes: '512x512' }],
    })
    navigator.mediaSession.setActionHandler('nexttrack', album ? () => playAt(at + 1) : null)
    navigator.mediaSession.setActionHandler('previoustrack', album ? () => playAt(Math.max(0, at - 1)) : null)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [at, song])

  const next = share.tracks[at + 1]
  const fill = length ? (time / length) * 100 : 0
  return (
    <div className="relative min-h-dvh overflow-hidden bg-bg text-text" onContextMenu={(e) => e.preventDefault()}>
      <div aria-hidden className="absolute inset-0 -z-0">
        <img src={cover} alt="" className="size-full scale-125 object-cover opacity-70 blur-[70px] saturate-125" />
        <div className="absolute inset-0 bg-[radial-gradient(120%_90%_at_30%_40%,color-mix(in_srgb,var(--color-bg)_35%,transparent),color-mix(in_srgb,var(--color-bg)_80%,transparent))]" />
      </div>
      <audio
        ref={audio}
        preload="none"
        controlsList="nodownload"
        onPlay={() => setPlaying(true)}
        onPause={() => setPlaying(false)}
        onTimeUpdate={(e) => setTime(e.currentTarget.currentTime)}
        onLoadedMetadata={(e) => setLength(e.currentTarget.duration || (song?.duration_ms ?? 0) / 1000)}
        onEnded={() => (album && next ? playAt(at + 1) : setPlaying(false))}
        onError={() => {
          setPlaying(false)
          setProblem('It can’t be played right now: the link may have played enough for now. Try again later.')
        }}
      />
      <div className="relative flex min-h-dvh flex-col">
        <header className="flex flex-wrap items-center gap-x-3 gap-y-2 px-6 py-4 text-sm text-muted">
          <Wordmark />
          <span className="max-sm:order-last max-sm:w-full">
            {share.by} shared {album ? 'an album' : 'a track'} with you
          </span>
          <span className="ml-auto shrink-0">
            <OpenInApp token={token} />
          </span>
        </header>
        <main className="mx-auto flex w-full max-w-5xl flex-1 flex-col items-center justify-center gap-10 px-6 py-6 md:flex-row md:gap-14">
          <div className="relative aspect-square w-[min(80vw,26rem)] shrink-0 md:w-[min(58vh,40vw)] [perspective:1600px]">
            <div
              className={`relative size-full transition-transform duration-700 [transform-style:preserve-3d] ${flipped ? '[transform:rotateY(180deg)]' : ''}`}
              style={{ transitionTimingFunction: 'cubic-bezier(.2,.8,.2,1)' }}
            >
              <button
                type="button"
                disabled={!album}
                aria-label={album ? 'Show the tracks' : undefined}
                onClick={() => setFlipped(true)}
                className="absolute inset-0 overflow-hidden rounded-xl shadow-[0_30px_80px_rgba(0,0,0,.45)] [backface-visibility:hidden]"
              >
                <img src={cover} alt="" className="size-full object-cover" draggable={false} />
              </button>
              {album && (
                <div
                  className="absolute inset-0 overflow-hidden rounded-xl bg-surface/90 shadow-[0_30px_80px_rgba(0,0,0,.45)] backdrop-blur-xl [backface-visibility:hidden] [transform:rotateY(180deg)]"
                  onClick={(e) => !(e.target as HTMLElement).closest('[data-song]') && setFlipped(false)}
                >
                  <div className="flex h-full flex-col p-5 text-left">
                    <div className="mb-3 border-b border-border pb-3">
                      <span className="block truncate text-xs font-semibold uppercase tracking-wider text-muted">{share.artist}</span>
                      <b className="block truncate font-display text-lg">{share.title}</b>
                    </div>
                    <ol className="min-h-0 flex-1 overflow-y-auto">
                      {share.tracks.map((t) => (
                        <li key={t.n}>
                          <button
                            type="button"
                            data-song
                            onClick={() => playAt(t.n)}
                            className={`flex w-full items-baseline gap-3 rounded-lg px-2 py-1.5 text-left text-sm hover:bg-surface-2 ${started && t.n === at ? 'text-accent' : ''}`}
                          >
                            <span className="w-5 shrink-0 text-right text-xs text-muted tabular-nums">{t.n + 1}</span>
                            <span className="min-w-0 flex-1 truncate">{t.title}</span>
                            <span className="text-xs text-muted tabular-nums">{clock((t.duration_ms ?? 0) / 1000)}</span>
                          </button>
                        </li>
                      ))}
                    </ol>
                  </div>
                </div>
              )}
            </div>
          </div>
          <div className="w-full max-w-md space-y-6">
            <div className="min-w-0">
              <p className="mb-2 text-xs font-semibold uppercase tracking-wider text-muted">{album ? 'An album' : 'A track'}</p>
              <h1 className="font-display text-4xl font-bold leading-tight tracking-tight lg:text-5xl">
                {album ? song?.title : share.title}
              </h1>
              <p className="mt-2 text-lg text-muted">
                {[share.artist, album ? share.title : null, share.year].filter(Boolean).join(' · ')}
              </p>
            </div>
            <div className="space-y-1.5">
              <div
                role="slider"
                tabIndex={0}
                aria-label="Where in the track"
                aria-valuemin={0}
                aria-valuemax={Math.round(length)}
                aria-valuenow={Math.round(time)}
                aria-valuetext={`${clock(time)} of ${clock(length)}`}
                className="relative h-1.5 cursor-pointer rounded-full bg-border"
                onClick={(e) => {
                  const el = audio.current
                  if (!el || !length) return
                  const r = e.currentTarget.getBoundingClientRect()
                  el.currentTime = ((e.clientX - r.left) / r.width) * length
                }}
                onKeyDown={(e) => {
                  const el = audio.current
                  if (!el) return
                  if (e.key === 'ArrowRight') el.currentTime += 5
                  if (e.key === 'ArrowLeft') el.currentTime -= 5
                }}
              >
                <div className="absolute inset-y-0 left-0 rounded-full bg-accent" style={{ width: `${fill}%` } as CSSProperties} />
              </div>
              <div className="flex justify-between text-xs text-muted tabular-nums">
                <span>{clock(time)}</span>
                <span>-{clock(Math.max(0, (length || (song?.duration_ms ?? 0) / 1000) - time))}</span>
              </div>
            </div>
            <div className="flex items-center gap-3">
              {album && <Round label="Previous" onClick={() => playAt(Math.max(0, at - 1))} d="M19 20 9 12l10-8v16ZM5 19V5" />}
              <button
                type="button"
                aria-label={playing ? 'Pause' : 'Play'}
                onClick={toggle}
                className="flex size-16 items-center justify-center rounded-full bg-accent text-on-accent shadow-lg hover:bg-accent-strong transition-transform hover:scale-105"
              >
                {playing ? (
                  <svg viewBox="0 0 24 24" className="size-7" aria-hidden>
                    <rect x="6" y="4.5" width="4" height="15" rx="1" fill="currentColor" />
                    <rect x="14" y="4.5" width="4" height="15" rx="1" fill="currentColor" />
                  </svg>
                ) : (
                  <svg viewBox="0 0 24 24" className="ml-1 size-7" aria-hidden>
                    <path d="M7 4.5v15l13-7.5z" fill="currentColor" />
                  </svg>
                )}
              </button>
              {album && <Round label="Next" onClick={() => next && playAt(at + 1)} d="m5 4 10 8-10 8V4ZM19 5v14" />}
            </div>
            {album && next && (
              <p className="text-sm text-muted">
                Next: <b className="font-semibold text-text">{next.title}</b>
              </p>
            )}
            {problem && <p className="text-sm text-warn">{problem}</p>}
          </div>
        </main>
        <footer className="px-6 py-4 text-center text-xs text-muted">
          Listen only: there’s nothing to download · the link works{' '}
          {share.expires_at ? `until ${formatDate(share.expires_at)}` : 'until it’s revoked'} · made with Humpback
        </footer>
      </div>
    </div>
  )
}

function Round({ label, onClick, d }: { label: string; onClick: () => void; d: string }) {
  return (
    <button
      type="button"
      aria-label={label}
      onClick={onClick}
      className="flex size-11 items-center justify-center rounded-full text-muted hover:bg-surface/60 hover:text-text"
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
  )
}

/** While something on the page plays (an album, a song, a tape or a CD), count the seconds,
 * and tell the link's maker every half minute (and as the page goes) how long it was
 * listened to. Only the time: nothing about who's listening. */
function useListened(token: string) {
  useEffect(() => {
    let pending = 0
    const send = (leaving = false) => {
      while (pending > 0) {
        const now = Math.min(60, pending)
        pending -= now
        reportListened(token, now, leaving)
      }
    }
    // (By the clock, not by ticks: a hidden tab's timers run late.)
    let last = Date.now()
    const tick = window.setInterval(() => {
      const now = Date.now()
      const playing = [...document.querySelectorAll('audio')].some((a) => !a.paused && !a.ended && a.readyState > 2)
      if (playing) pending += Math.min(65, Math.round((now - last) / 1000))
      last = now
      if (pending >= 30) send()
    }, 1000)
    const away = () => {
      if (document.visibilityState === 'hidden') send(true)
    }
    const leave = () => send(true)
    document.addEventListener('visibilitychange', away)
    window.addEventListener('pagehide', leave)
    return () => {
      window.clearInterval(tick)
      document.removeEventListener('visibilitychange', away)
      window.removeEventListener('pagehide', leave)
      send()
    }
  }, [token])
}
