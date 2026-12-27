import { useEffect, useMemo, useState, type CSSProperties, type ReactNode } from 'react'
import { useParams } from 'react-router'
import { aboutText, formedIn, type About } from '../aboutText'
import { onAirArtist, onAirCover, useOnAirAbout, useOnAirLevels, useOnAirLyrics, type OnAir, type OnAirTrack } from '../api/broadcasts'
import { AboutCredit } from '../components/AboutCredit'
import { Facts, Members } from '../components/AboutParts'
import { FlagArea, FlagBackdrop } from '../components/Flag'
import { LyricLines } from '../components/LyricLines'
import { iconButton, pillClass } from '../components/looks'
import { Wordmark } from '../components/Mark'
import { OnAirMark } from '../components/OnAirMark'
import { OnAirRequests } from '../components/OnAirRequests'
import { OpenInApp } from '../components/OpenInApp'
import { PanelTabs } from '../components/TabNav'
import { Tooltip } from '../components/Tooltip'
import { formatCount } from '../format'
import { countryName } from '../places'
import { Along, followBroadcast } from '../player/along'
import { heights, outline } from '../player/levels'

/**
 * A broadcast's page (/live/{token}), outside the app and without signing in: what someone's
 * playing right now, from where they are (player/along.ts), with what's coming up, about the
 * artist and the album, and the lyrics; and when the broadcaster lets them, asking for tracks
 * and voting (OnAirRequests).
 */
export function BroadcastPage() {
  const token = useParams().token ?? ''
  return <Live key={token} token={token} />
}

type Phase = 'opening' | 'on' | 'full' | 'over'

function Live({ token }: { token: string }) {
  const [, redraw] = useState(0)
  const [along] = useState(() => new Along(token, () => redraw((n) => n + 1)))
  const [phase, setPhase] = useState<Phase>('opening')
  const [now, setNow] = useState<OnAir | null>(null)
  const [most, setMost] = useState(0)
  const [lost, setLost] = useState(false)
  const [me, setMe] = useState('')

  useEffect(() => {
    const stop = new AbortController()
    void followBroadcast(
      token,
      (said) => {
        setLost(said.kind === 'lost')
        if (said.kind === 'hello') {
          along.hello(said.listener)
          setMe(said.listener)
        }
        if (said.kind === 'now') {
          along.hear(said.now)
          setNow(said.now)
          setPhase('on')
        }
        if (said.kind === 'full') {
          setMost(said.most)
          setPhase('full')
        }
        if (said.kind === 'over') {
          along.stop()
          setPhase('over')
        }
      },
      stop.signal,
    )
    return () => {
      stop.abort()
      along.stop()
    }
  }, [along, token])

  const track = phase === 'on' && now?.state !== 'off' ? (now?.track ?? null) : null
  useEffect(() => {
    document.title = track ? `${[track.artist, track.title].filter(Boolean).join(' · ')} · Humpback` : 'Humpback'
    if (!('mediaSession' in navigator)) return
    navigator.mediaSession.metadata = track
      ? new MediaMetadata({
          title: track.title,
          artist: track.artist ?? '',
          album: track.album ?? '',
          artwork: [{ src: onAirCover(token, track.id, 512), sizes: '512x512' }],
        })
      : null
    navigator.mediaSession.setActionHandler('play', () => along.listen())
    navigator.mediaSession.setActionHandler('pause', () => along.stop())
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [track?.id, along, token])

  if (phase === 'opening')
    return (
      <div className="grid min-h-dvh place-items-center bg-bg p-6 text-muted">
        {lost && <p>The server can’t be reached. Trying again…</p>}
      </div>
    )
  if (phase === 'over') return <Message heading="This broadcast has ended">Ask whoever sent the link for a new one.</Message>
  if (phase === 'full')
    return (
      <Message heading="It’s full">
        {most === 1 ? 'Someone is' : `${formatCount(most)} people are`} listening, which is as many as this broadcast has room for. You’ll
        be let in when someone leaves.
      </Message>
    )
  if (!now || !track)
    return (
      <Message heading="Off air" mark>
        {now?.by} isn’t playing anything right now. Keep this page open: the music comes back when they do.
      </Message>
    )
  return <Playing token={token} me={me} along={along} now={now} track={track} lost={lost} />
}

function Message({ heading, mark = false, children }: { heading: string; mark?: boolean; children: ReactNode }) {
  return (
    <div className="flex min-h-dvh flex-col items-center justify-center gap-3 bg-bg p-6 text-center text-text">
      <Wordmark />
      {mark && <OnAirMark className="mt-4 size-10 text-muted" />}
      <h1 className="font-display text-2xl font-bold">{heading}</h1>
      <p className="max-w-sm text-sm text-muted">{children}</p>
    </div>
  )
}

type Tab = 'requests' | 'queue' | 'about' | 'lyrics'

function Playing({
  token,
  me,
  along,
  now,
  track,
  lost,
}: {
  token: string
  /** Who this listener is, to ask for tracks as. */
  me: string
  along: Along
  now: OnAir
  track: OnAirTrack
  lost: boolean
}) {
  const cover = onAirCover(token, track.id)
  const [tab, setTab] = useState<Tab | null>(null)
  const asks = now.can === 'request' || now.can === 'add'
  const theirs = now.can === 'add' ? 'Add tracks' : 'Requests'
  const waiting = now.requests?.length ?? 0
  const tabs: { value: Tab; label: string }[] = [
    ...(asks ? [{ value: 'requests' as const, label: waiting ? `${theirs} · ${waiting}` : theirs }] : []),
    ...(now.coming ? [{ value: 'queue' as const, label: 'Coming up' }] : []),
    { value: 'about', label: 'About' },
    { value: 'lyrics', label: 'Lyrics' },
  ]
  const shown = tab && tabs.some((t) => t.value === tab) ? tab : tabs[0].value
  const paused = now.state === 'paused'
  const who = `${now.by} is playing · ${formatCount(now.listeners)} listening`
  return (
    <div className="relative isolate min-h-dvh overflow-hidden bg-bg text-text lg:h-dvh">
      <div aria-hidden className="absolute inset-0 -z-10">
        <img src={cover} alt="" className="size-full scale-125 object-cover opacity-70 blur-[70px] saturate-125" />
        <div className="absolute inset-0 bg-[radial-gradient(120%_90%_at_30%_40%,color-mix(in_srgb,var(--color-bg)_35%,transparent),color-mix(in_srgb,var(--color-bg)_80%,transparent))]" />
      </div>
      <div className="flex min-h-dvh flex-col lg:h-dvh lg:pr-[24rem]">
        <header className="flex flex-wrap items-center gap-x-4 gap-y-2 px-6 py-4 text-sm text-muted">
          <Wordmark />
          <OnAirPill on={!paused}>{paused ? 'Paused' : 'On air'}</OnAirPill>
          <OpenInApp live token={token} className="ml-auto" />
          <span className="max-sm:order-last max-sm:w-full">{who}</span>
        </header>
        <main className="flex flex-1 flex-col items-center justify-center gap-8 px-6 py-4 md:flex-row md:gap-12">
          <Cover key={track.id} src={cover} />
          <div className="w-full max-w-md space-y-6">
            <div>
              <h1 className="font-display text-4xl font-bold leading-tight tracking-tight">{track.title}</h1>
              <p className="mt-2 text-lg text-muted">{[track.artist, track.album, track.year].filter(Boolean).join(' · ')}</p>
            </div>
            <Curve key={track.id} token={token} along={along} track={track} />
            <Controls along={along} />
            {!along.fades && (
              <p className="text-xs text-muted">
                An iPhone or iPad doesn’t let web pages change the volume, so tracks can’t fade smoothly into each other here. On a computer
                they do.
              </p>
            )}
            <p className="min-h-5 text-sm text-muted" aria-live="polite">
              {lost
                ? 'The server can’t be reached. Trying again…'
                : !track.playable
                  ? 'This track plays from another server, so it can’t be heard here. The sound comes back with the next one.'
                  : along.problem
                    ? 'This track can’t be played right now. Trying again in a moment.'
                    : paused
                      ? `${now.by} has paused the music. It carries on here when they do.`
                      : ''}
            </p>
          </div>
        </main>
        <footer className="px-6 py-4 text-center text-xs text-muted max-lg:order-last">
          {asks ? 'There’s' : 'Listen only: there’s'} nothing to download · made with Humpback
        </footer>
        <aside
          aria-label={asks ? `${theirs}, coming up, about, and lyrics` : 'Coming up, about, and lyrics'}
          className="relative isolate flex h-[70dvh] flex-col border-border/60 bg-surface/75 backdrop-blur-xl max-lg:border-t lg:absolute lg:inset-y-0 lg:right-0 lg:h-auto lg:w-96 lg:border-l"
        >
          <FlagArea>
            <PanelTabs tabs={tabs} value={shown} onChange={setTab} className="p-3" />
            <div className="relative min-h-0 flex-1 overflow-y-auto px-5 pb-6">
              {shown === 'requests' ? (
                <OnAirRequests token={token} listener={me} now={now} />
              ) : shown === 'queue' ? (
                <Coming token={token} tracks={now.coming ?? []} mark={now.can === 'add' ? 'Added' : 'Request'} />
              ) : shown === 'about' ? (
                <AboutIt key={track.id} token={token} item={track.id} />
              ) : (
                <LyricsOf key={track.id} token={token} along={along} item={track.id} />
              )}
            </div>
          </FlagArea>
        </aside>
      </div>
    </div>
  )
}

function OnAirPill({ on, children }: { on: boolean; children: ReactNode }) {
  return (
    <span className="inline-flex items-center gap-2 rounded-full bg-surface/60 px-2.5 py-1 text-xs font-semibold text-text">
      <span className={`size-2 rounded-full ${on ? 'bg-danger' : 'bg-muted'}`} aria-hidden />
      {children}
    </span>
  )
}

function Cover({ src }: { src: string }) {
  const [none, setNone] = useState(false)
  return (
    <div className="aspect-square w-[min(72vw,24rem)] shrink-0 overflow-hidden rounded-xl bg-surface-2 shadow-[0_30px_80px_rgba(0,0,0,.45)] md:w-[min(56vh,30vw)]">
      {!none && <img src={src} alt="" onError={() => setNone(true)} draggable={false} className="size-full object-cover" />}
    </div>
  )
}

/** Where the track is, again and again as it plays. */
function usePosition(along: Along): number {
  const [at, setAt] = useState(() => along.position())
  useEffect(() => {
    const timer = setInterval(() => setAt(along.position()), 250)
    return () => clearInterval(timer)
  }, [along])
  return at
}

function clock(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds))
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`
}

/** How far the track has come: its curve, as in now playing, or a line. Only to look at. */
function Curve({ token, along, track }: { token: string; along: Along; track: OnAirTrack }) {
  const at = usePosition(along)
  const levels = useOnAirLevels(token, track.id).data?.levels
  const curve = useMemo(() => outline(heights(levels ?? []), 1000), [levels])
  const length = (track.duration_ms ?? 0) / 1000
  const done = length ? Math.min(1, at / length) : 0
  return (
    <div>
      <div
        role="progressbar"
        aria-label="Where in the track"
        aria-valuemin={0}
        aria-valuemax={Math.round(length)}
        aria-valuenow={Math.round(Math.min(at, length))}
        aria-valuetext={`${clock(at)} of ${clock(length)}`}
        className="flex h-10 items-center"
      >
        {curve ? (
          <svg viewBox="0 0 1000 2" preserveAspectRatio="none" className="size-full overflow-visible" aria-hidden>
            <path d={curve} className="fill-text/20" />
            <path d={curve} className="fill-accent" style={{ clipPath: `inset(0 ${(1 - done) * 100}% 0 0)` }} />
          </svg>
        ) : (
          <div className="h-1 w-full rounded-full bg-text/15">
            <div className="h-full rounded-full bg-accent" style={{ width: `${done * 100}%` }} />
          </div>
        )}
      </div>
      <div className="mt-1 flex justify-between text-xs text-muted tabular-nums">
        <span>{clock(at)}</span>
        <span>-{clock(length - at)}</span>
      </div>
    </div>
  )
}

function Controls({ along }: { along: Along }) {
  if (!along.listening)
    return (
      <button
        type="button"
        onClick={() => along.listen()}
        className="inline-flex h-12 items-center gap-2.5 rounded-full bg-accent pl-5 pr-6 font-semibold text-on-accent shadow-lg hover:bg-accent-strong"
      >
        <svg viewBox="0 0 24 24" className="size-5" aria-hidden>
          <path d="M7 4.5v15l13-7.5z" fill="currentColor" />
        </svg>
        Listen
      </button>
    )
  const level = along.muted ? 0 : along.volume
  return (
    <div className="flex items-center gap-4">
      <button
        type="button"
        onClick={() => along.stop()}
        className="inline-flex h-12 items-center gap-2.5 rounded-full bg-surface/70 pl-5 pr-6 font-semibold hover:bg-surface"
      >
        <svg viewBox="0 0 24 24" className="size-5" aria-hidden>
          <rect x="6" y="6" width="12" height="12" rx="2" fill="currentColor" />
        </svg>
        Stop listening
      </button>
      {/* (A phone's volume is its buttons'.) */}
      <span className="flex items-center gap-1 pointer-coarse:hidden">
        <Tooltip content={along.muted ? 'Unmute' : 'Mute'}>
          <button
            type="button"
            aria-label={along.muted ? 'Unmute' : 'Mute'}
            onClick={() => along.setVolume(along.volume, !along.muted)}
            className={iconButton}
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
              <path d={level === 0 ? 'M11 5 6 9H2v6h4l5 4V5ZM22 9l-6 6M16 9l6 6' : 'M11 5 6 9H2v6h4l5 4V5ZM15.5 8.5a5 5 0 0 1 0 7'} />
            </svg>
          </button>
        </Tooltip>
        <input
          type="range"
          min={0}
          max={1}
          step={0.01}
          value={level}
          aria-label="Volume"
          onChange={(e) => along.setVolume(Number(e.target.value))}
          className="w-24"
          style={{ '--fill': `${level * 100}%` } as CSSProperties}
        />
      </span>
    </div>
  )
}

/** `mark`: what a listener's track is labelled. */
function Coming({ token, tracks, mark }: { token: string; tracks: OnAirTrack[]; mark: string }) {
  if (!tracks.length) return <p className="text-sm text-muted">Nothing lined up yet.</p>
  return (
    <ol className="space-y-1">
      {tracks.map((t) => (
        <li key={t.id} className="flex items-center gap-3 py-1.5 text-sm">
          <img
            src={onAirCover(token, t.id, 128)}
            alt=""
            loading="lazy"
            onError={(e) => (e.currentTarget.style.visibility = 'hidden')}
            className="size-10 shrink-0 rounded-md bg-surface-2 object-cover"
          />
          <span className="min-w-0 flex-1">
            <span className="block truncate font-medium">{t.title}</span>
            <span className="block truncate text-xs text-muted">{[t.artist, t.by].filter(Boolean).join(' · ')}</span>
          </span>
          {t.requested && <span className="shrink-0 rounded border border-border px-1 text-[10px] text-muted">{mark}</span>}
          {t.duration_ms !== null && <span className="text-xs text-muted tabular-nums">{clock(t.duration_ms / 1000)}</span>}
        </li>
      ))}
    </ol>
  )
}

/** A text as About shows it, with where it's from (no source: the library's own). */
function Written({ about, none }: { about: About | null | undefined; none: string }) {
  if (!about) return <p className="text-muted">{none}</p>
  const item = about.source ? { summary: null, about } : { summary: about.text }
  return (
    <>
      <p className="whitespace-pre-line text-muted">{aboutText(item)}</p>
      <AboutCredit item={item} className="mt-2" />
    </>
  )
}

function AboutIt({ token, item }: { token: string; item: number }) {
  const about = useOnAirAbout(token, item)
  const [noPicture, setNoPicture] = useState(false)
  const a = about.data
  if (!a) return <p className="text-sm text-muted">{about.isPending ? '' : 'Nothing to tell about this one.'}</p>
  const { genres = [], members = [], similar = [] } = a
  const formed = formedIn(members)
  const facts: [string, string][] = [
    ...(formed ? [['Formed', String(formed)] as [string, string]] : []),
    ...(a.country ? [['From', countryName(a.country)] as [string, string]] : []),
    ...(genres.length ? [[genres.length > 1 ? 'Genres' : 'Genre', genres.join(', ')] as [string, string]] : []),
  ]
  const label = 'mb-2 text-[11px] font-semibold uppercase tracking-wider text-muted'
  return (
    <div className="space-y-6 text-sm leading-relaxed">
      {a.artist && (
        <section>
          {a.picture && !noPicture && (
            <img
              src={onAirArtist(token, item)}
              alt=""
              onError={() => setNoPicture(true)}
              className="-mx-5 -mt-1 mb-4 aspect-[16/9] w-[calc(100%+2.5rem)] max-w-none object-cover object-[50%_30%] [mask-image:linear-gradient(black_60%,transparent)]"
            />
          )}
          <p className="text-[11px] font-semibold uppercase tracking-wider text-accent">About the artist</p>
          <h2 className="mb-2 font-display text-2xl font-bold">{a.artist}</h2>
          <Written about={a.artist_text} none="Nothing written about this artist yet." />
          <Facts facts={facts} />
        </section>
      )}
      <Members band={members} />
      {a.album && (
        <section>
          <h3 className={label}>The album</h3>
          <p className="mb-1.5">
            <span className="font-semibold">{a.album}</span>
            {a.year && <span className="text-muted"> · {a.year}</span>}
          </p>
          <Written about={a.album_text} none="No review of this album." />
        </section>
      )}
      {similar.length > 0 && (
        <section>
          <h3 className={label}>Similar</h3>
          <div className="flex flex-wrap gap-1.5">
            {similar.map((name) => (
              <span key={name} className={pillClass('plain')}>
                {name}
              </span>
            ))}
          </div>
        </section>
      )}
      {!a.artist && !a.album && <p className="text-muted">Nothing to tell about this one.</p>}
      <FlagBackdrop code={a.country} />
    </div>
  )
}

function LyricsOf({ token, along, item }: { token: string; along: Along; item: number }) {
  const lyrics = useOnAirLyrics(token, item)
  const at = usePosition(along)
  if (lyrics.isPending) return null
  if (!lyrics.data?.lines.length)
    return <p className="text-sm text-muted">{lyrics.data?.instrumental ? 'No lyrics: it’s instrumental.' : 'No lyrics for this track.'}</p>
  return <LyricLines lyrics={lyrics.data} ms={at * 1000} />
}
