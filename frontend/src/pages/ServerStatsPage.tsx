import { useEffect, useState, type ReactNode } from 'react'
import { Navigate } from 'react-router'
import { useMe, useSetPreferences } from '../api/hooks'
import { imageUrl, useActiveLibrary } from '../api/library'
import {
  useServerHistory,
  useServerStats,
  useTopListeners,
  type PlayingNow,
  type PublicLinkPlaying,
  type ServerPart,
  type ServerStats,
  type TopListener,
  type HistorySpan,
  type TopPeriod,
} from '../api/serverStats'
import { AreaChart, type AreaPoint } from '../components/charts'
import { FlagIcon } from '../components/Flag'
import { Segmented } from '../components/Segmented'
import { PulseIcon } from '../components/ServerStatsButton'
import { SwitchRow } from '../components/Switch'
import { CutText, Tooltip } from '../components/Tooltip'
import { Avatar, Help, PageTitle, Spinner } from '../components/ui'
import { formatBytes, formatCount, formatCountInText, formatDuration } from '../format'
import { useStoredChoice } from '../storedChoice'

const VIEWS = ['cards', 'list'] as const
const PERIODS: [TopPeriod, string][] = [
  ['today', 'Today'],
  ['7', '7 days'],
  ['30', '30 days'],
  ['all', 'All time'],
]
const SPANS = ['5m', '1h', '8h', '24h', '7d'] as const
const SPAN_NAMES: [HistorySpan, string][] = [
  ['5m', '5 min'],
  ['1h', '1 hour'],
  ['8h', '8 hours'],
  ['24h', '24 hours'],
  ['7d', '7 days'],
]
/** Each span: its words ("the last hour"), the minutes between its points, and between the
 * times on its charts' axis. */
const SPAN_SHOWN: Record<HistorySpan, { last: string; within: string; step: number; axis: number }> = {
  '5m': { last: 'the last five minutes', within: 'five minutes', step: 1, axis: 1 },
  '1h': { last: 'the last hour', within: 'an hour', step: 1, axis: 15 },
  '8h': { last: 'the last eight hours', within: 'eight hours', step: 5, axis: 120 },
  '24h': { last: 'the last 24 hours', within: '24 hours', step: 5, axis: 360 },
  '7d': { last: 'the last seven days', within: 'seven days', step: 60, axis: 1440 },
}
const SORTS = ['scrobbles', 'hours', 'sent'] as const
type Sort = (typeof SORTS)[number]

const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1)

/** 2840 → "2.8 Mbit/s", 256 → "256 kbit/s". */
function formatRate(kbps: number): string {
  return kbps >= 1000 ? `${(kbps / 1000).toFixed(1)} Mbit/s` : `${Math.round(kbps)} kbit/s`
}

/** 4,800,000 bytes → "4.8 GB" where the GB matter, as memory is told. */
function gigabytes(bytes: number): string {
  return `${(bytes / 1e9).toFixed(1)} GB`
}

// --- Icons ---------------------------------------------------------------------------------

function Icon({ children, className = 'size-4' }: { children: ReactNode; className?: string }) {
  return (
    <svg
      viewBox="0 0 24 24"
      className={`shrink-0 ${className}`}
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden
    >
      {children}
    </svg>
  )
}
const WaveIcon = () => (
  <Icon className="size-4 text-muted">
    <path d="M3 12h2M7 8v8M11 5v14M15 8v8M19 10v4" />
  </Icon>
)
const DeviceIcon = ({ phone }: { phone: boolean }) => (
  <Icon className="size-4 text-muted">
    {phone ? (
      <>
        <rect x="6" y="2" width="12" height="20" rx="2.5" />
        <path d="M11 18h2" />
      </>
    ) : (
      <>
        <rect x="3" y="4" width="18" height="12" rx="2" />
        <path d="M8 20h8M12 16v4" />
      </>
    )}
  </Icon>
)
const AddressIcon = () => (
  <Icon className="size-4 text-muted">
    <path d="M12 20V10M8 14l4-4 4 4M5 5h14" />
  </Icon>
)
const PinIcon = () => (
  <Icon className="size-4 text-muted">
    <path d="M12 21s7-6.2 7-11.5A7 7 0 0 0 5 9.5C5 14.8 12 21 12 21Z" />
    <circle cx="12" cy="9.5" r="2.3" />
  </Icon>
)
const BoxIcon = () => (
  <Icon className="size-4 text-muted">
    <path d="M12 3 4 7v10l8 4 8-4V7z" />
    <path d="m4 7 8 4 8-4M12 11v10" />
  </Icon>
)
const LinkIcon = () => (
  <Icon className="size-5 text-muted">
    <path d="M10 14a5 5 0 0 0 7 0l3-3a5 5 0 0 0-7-7l-1 1" />
    <path d="M14 10a5 5 0 0 0-7 0l-3 3a5 5 0 0 0 7 7l1-1" />
  </Icon>
)
function PauseIcon() {
  return (
    <svg viewBox="0 0 24 24" className="size-4 text-muted" fill="currentColor" aria-hidden>
      <rect x="6" y="5" width="4" height="14" rx="1" />
      <rect x="14" y="5" width="4" height="14" rx="1" />
    </svg>
  )
}
function SpeakerIcon({ className = 'size-4' }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" className={className} fill="currentColor" aria-hidden>
      <path d="M4 9h4l5-4v14l-5-4H4z" />
      <path d="M16 9a4 4 0 0 1 0 6" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
    </svg>
  )
}
const ViewCardsIcon = (
  <Icon>
    <rect x="3.5" y="3.5" width="7" height="7" rx="1.5" />
    <rect x="13.5" y="3.5" width="7" height="7" rx="1.5" />
    <rect x="3.5" y="13.5" width="7" height="7" rx="1.5" />
    <rect x="13.5" y="13.5" width="7" height="7" rx="1.5" />
  </Icon>
)
const ViewListIcon = (
  <Icon>
    <path d="M4 6h16M4 12h16M4 18h16" />
  </Icon>
)

// --- Small parts ---------------------------------------------------------------------------

/** A small pill beside a line of text, centred on it. */
function Pill({ tone = 'plain', tip, children }: { tone?: 'plain' | 'converted' | 'home' | 'good'; tip?: string; children: ReactNode }) {
  const tones = {
    plain: 'border-border text-muted',
    converted: 'border-warn/50 text-warn',
    home: 'border-accent/45 text-accent',
    good: 'border-ok/45 text-ok',
  }
  const pill = (
    <span
      className={`pop-pill inline-flex h-[18px] shrink-0 items-center whitespace-nowrap rounded-full border px-1.5 text-[11px] leading-none ${tones[tone]}`}
    >
      {children}
    </span>
  )
  return tip ? <Tooltip content={tip}>{pill}</Tooltip> : pill
}

/** A line of text that's cut short where there's no room, with what goes beside it. */
function Line({ children, className = '' }: { children: ReactNode; className?: string }) {
  return <span className={`flex min-w-0 items-center gap-1.5 ${className}`}>{children}</span>
}
function Cut({ children, className = '' }: { children: ReactNode; className?: string }) {
  // (Words: all of them in a tooltip when they're cut short.)
  if (typeof children === 'string') return <CutText text={children} className={`flex ${className}`} />
  return <span className={`min-w-0 truncate ${className}`}>{children}</span>
}

function Bar({ share, tone = 'accent', className = 'h-1' }: { share: number; tone?: 'accent' | 'faint' | 'warn'; className?: string }) {
  const fill = { accent: 'bg-accent', faint: 'bg-muted/50', warn: 'bg-warn' }[tone]
  return (
    <div className={`overflow-hidden rounded-full bg-surface-2 ${className}`}>
      <div
        className={`h-full rounded-full ${fill} transition-[width] duration-700 ease-linear`}
        style={{ width: `${Math.max(0, Math.min(1, share)) * 100}%` }}
      />
    </div>
  )
}

function Cover({
  libraryId,
  thumb,
  className = 'size-14',
}: {
  libraryId: number | null
  thumb: string | null | undefined
  className?: string
}) {
  const url = libraryId !== null ? imageUrl(libraryId, thumb, 128) : null
  return url ? (
    <img src={url} alt="" className={`shrink-0 rounded-lg object-cover ${className}`} />
  ) : (
    <div className={`shrink-0 rounded-lg bg-surface-2 ${className}`} />
  )
}

function Quality({ p }: { p: PlayingNow }) {
  const q = p.quality
  if (!q) return <span className="text-muted">Not known yet</span>
  return (
    <Line>
      <Cut>{q.text}</Cut>
      {q.original ? (
        <Pill tip="Sent as the original file.">Original</Pill>
      ) : (
        <Pill tone="converted" tip={q.source ? `Converted from ${q.source}.` : 'Converted.'}>
          Converted
        </Pill>
      )}
    </Line>
  )
}

function Player({ p }: { p: PlayingNow }) {
  return (
    <Line>
      <Cut>{p.client ?? 'A player'}</Cut>
      {p.subsonic && <Pill tip="Plays through the Subsonic API.">Subsonic</Pill>}
    </Line>
  )
}

function Where({ p }: { p: PlayingNow }) {
  if (p.network === 'lan') return <Pill tone="home">Home network</Pill>
  if (!p.location) return <span className="text-muted">–</span>
  return (
    <Line className="justify-end">
      {p.country_code && <FlagIcon code={p.country_code} className="h-3.5" />}
      <Cut>{p.location}</Cut>
    </Line>
  )
}

function looksLikePhone(client: string | null | undefined): boolean {
  return /iphone|ipad|android|phone|mobile/i.test(client ?? '')
}

// --- Playing now ---------------------------------------------------------------------------

/** Where each player is: on from where it said, by the time since. */
function useTicking(updatedAt: number) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(timer)
  }, [])
  return (p: PlayingNow) => {
    const at = p.state === 'paused' ? p.position_ms : p.position_ms + Math.max(0, now - updatedAt)
    return p.duration_ms ? Math.min(at, p.duration_ms) : at
  }
}

function PlayingCard({ p, at, libraryId }: { p: PlayingNow; at: number; libraryId: number | null }) {
  const paused = p.state === 'paused'
  return (
    <div className="pop-card flex min-w-0 flex-col gap-3 rounded-2xl border border-border bg-surface p-4">
      <div className="flex items-center gap-2 text-sm text-muted">
        <span className="size-5 shrink-0 overflow-hidden rounded-full [&>*]:size-5 [&>*]:text-[10px]">
          <Avatar url={p.thumb_url} name={p.username} />
        </span>
        <span className="font-semibold text-text">{p.username}</span>
        {paused && (
          <Tooltip content="Paused" className="ml-auto flex">
            <PauseIcon />
          </Tooltip>
        )}
      </div>
      <div className="flex items-center gap-3">
        <Cover libraryId={libraryId} thumb={p.thumb} />
        <div className="flex min-w-0 flex-1 flex-col gap-0.5">
          <div className="truncate font-semibold">
            {p.artist ? (
              <>
                {p.artist} <span className="font-normal text-muted">·</span> {p.title}
              </>
            ) : (
              p.title
            )}
          </div>
          <div className="truncate text-xs text-muted">{[p.album, p.year].filter(Boolean).join(' · ')}</div>
          <div className="mt-1.5">
            <Bar share={p.duration_ms ? at / p.duration_ms : 0} tone={paused ? 'faint' : 'accent'} />
            <div className="mt-1 flex justify-between text-[11px] tabular-nums text-muted">
              <span>{formatDuration(at) || '0:00'}</span>
              <span>{formatDuration(p.duration_ms)}</span>
            </div>
          </div>
        </div>
      </div>
      <div className="grid grid-cols-2 gap-x-3.5 gap-y-2 text-xs">
        <Fact tip="Quality" wide icon={<WaveIcon />}>
          <Quality p={p} />
        </Fact>
        <Fact tip="Player" wide icon={<DeviceIcon phone={looksLikePhone(p.client)} />}>
          <Player p={p} />
        </Fact>
        <Fact tip="IP address" icon={<AddressIcon />}>
          <Cut className="tabular-nums">{p.address ?? '–'}</Cut>
        </Fact>
        <Fact tip="IP address location" end icon={<PinIcon />}>
          <Where p={p} />
        </Fact>
      </div>
    </div>
  )
}

/** One of a card's facts, its icon saying which (and its tooltip, in words). The location's
 * icon goes after it, at the right. */
function Fact({
  tip,
  icon,
  wide = false,
  end = false,
  children,
}: {
  tip: string
  icon: ReactNode
  wide?: boolean
  end?: boolean
  children: ReactNode
}) {
  return (
    <div className={`flex min-w-0 items-center gap-1.5 ${wide ? 'col-span-2' : ''} ${end ? 'justify-end text-right' : ''}`}>
      {!end && (
        <Tooltip content={tip} className="flex">
          {icon}
        </Tooltip>
      )}
      <span className={`flex min-w-0 ${end ? 'justify-end' : ''}`}>{children}</span>
      {end && (
        <Tooltip content={tip} className="flex">
          {icon}
        </Tooltip>
      )}
    </div>
  )
}

const ROW = 'grid gap-3.5 border-t border-border px-3.5 py-2.5 text-sm first:border-t-0 lg:items-center'
const HEAD = 'text-[11px] uppercase tracking-wider text-muted max-lg:hidden'
const PLAYING_COLUMNS =
  'lg:grid-cols-[8rem_minmax(11rem,1.6fr)_minmax(9rem,1fr)_minmax(8rem,1fr)_minmax(7rem,0.8fr)_minmax(8rem,1fr)_5.5rem]'

function PlayingRows({ playing, at, libraryId }: { playing: PlayingNow[]; at: (p: PlayingNow) => number; libraryId: number | null }) {
  return (
    <div className="pop-card rounded-2xl border border-border bg-surface py-1">
      <div className={`${ROW} ${HEAD} ${PLAYING_COLUMNS}`}>
        <span>Who</span>
        <span>Track</span>
        <span>Quality</span>
        <span>Player</span>
        <span>IP address</span>
        <span className="text-right">Location</span>
        <span className="text-right">Bitrate</span>
      </div>
      {playing.map((p) => {
        const paused = p.state === 'paused'
        return (
          <div key={`${p.user_id}:${p.player}`} className={`${ROW} ${PLAYING_COLUMNS}`}>
            <span className="flex min-w-0 items-center gap-2">
              <span className="size-5 shrink-0 overflow-hidden rounded-full [&>*]:size-5 [&>*]:text-[10px]">
                <Avatar url={p.thumb_url} name={p.username} />
              </span>
              <Cut className="font-semibold">{p.username}</Cut>
              {paused && (
                <Tooltip content="Paused" className="flex">
                  <PauseIcon />
                </Tooltip>
              )}
            </span>
            <span className="flex min-w-0 items-center gap-2.5">
              <Cover libraryId={libraryId} thumb={p.thumb} className="size-8" />
              <span className="flex min-w-0 flex-1 flex-col">
                <Cut className="font-semibold">{p.artist ? `${p.artist} · ${p.title}` : p.title}</Cut>
                <Bar share={p.duration_ms ? at(p) / p.duration_ms : 0} tone={paused ? 'faint' : 'accent'} className="mt-1 h-0.5" />
              </span>
            </span>
            <Quality p={p} />
            <Player p={p} />
            <Cut className="tabular-nums text-muted">{p.address ?? '–'}</Cut>
            <span className="flex min-w-0 lg:justify-end">
              <Where p={p} />
            </span>
            <span className="tabular-nums text-muted lg:text-right">{paused || !p.quality?.kbps ? '–' : formatRate(p.quality.kbps)}</span>
          </div>
        )
      })}
    </div>
  )
}

function PlayingNowSection({ stats, updatedAt, libraryId }: { stats: ServerStats; updatedAt: number; libraryId: number | null }) {
  const [view, setView] = useStoredChoice('server-stats-view', VIEWS, 'cards')
  const at = useTicking(updatedAt)
  const playing = stats.playing
  const paused = playing.filter((p) => p.state === 'paused').length
  const kbps = playing.filter((p) => p.state !== 'paused').reduce((sum, p) => sum + (p.quality?.kbps ?? 0), 0)
  const going = playing.length - paused
  const count =
    playing.length === 0
      ? null
      : `${going ? cap(formatCountInText(going)) : 'None'} playing${paused ? `, ${formatCountInText(paused)} paused` : ''}${kbps ? ` · ${formatRate(kbps)}` : ''}`
  return (
    <section className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="text-lg font-semibold">Playing now</h2>
        {count && <span className="text-sm text-muted">{count}</span>}
        <Segmented
          className="ml-auto"
          size="sm"
          label="View"
          value={view}
          onChange={setView}
          options={[
            ['cards', ViewCardsIcon],
            ['list', ViewListIcon],
          ]}
          tips={{ cards: 'Cards', list: 'List' }}
        />
      </div>
      {playing.length === 0 ? (
        <div className="pop-card flex flex-col items-center gap-2 rounded-2xl border border-border bg-surface p-7 text-sm text-muted">
          <SpeakerIcon className="size-7 opacity-60" />
          Nothing’s playing right now.
        </div>
      ) : view === 'cards' ? (
        <div className="grid grid-cols-[repeat(auto-fill,minmax(min(22rem,100%),1fr))] gap-3">
          {playing.map((p) => (
            <PlayingCard key={`${p.user_id}:${p.player}`} p={p} at={at(p)} libraryId={libraryId} />
          ))}
        </div>
      ) : (
        <PlayingRows playing={playing} at={at} libraryId={libraryId} />
      )}
    </section>
  )
}

// --- Public links --------------------------------------------------------------------------

const LINK_KINDS: Record<string, string> = { album: 'Album', song: 'Track', tape: 'Mix tape', cd: 'CD', soniverse: 'Soniverse' }
const LINK_COLUMNS = 'lg:grid-cols-[minmax(13rem,1.4fr)_8rem_minmax(9rem,1fr)_8rem_minmax(10rem,1fr)_5rem]'

function linkQuality(quality: string): string {
  if (quality === 'original') return 'Original'
  if (quality === 'cd') return 'CD quality'
  return `AAC ${quality} kbps`
}

function LinksSection({ links }: { links: PublicLinkPlaying[] }) {
  const listening = links.reduce((sum, l) => sum + l.listening, 0)
  return (
    <section className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="text-lg font-semibold">Public links</h2>
        <span className="text-sm text-muted">
          {cap(formatCountInText(links.length))} being played · {formatCountInText(listening)} listening
        </span>
      </div>
      <div className="pop-card rounded-2xl border border-border bg-surface py-1">
        <div className={`${ROW} ${HEAD} ${LINK_COLUMNS}`}>
          <span>Link</span>
          <span>Made by</span>
          <span>Listening now</span>
          <span>Quality</span>
          <span>Bandwidth limit</span>
          <span className="text-right">Plays</span>
        </div>
        {links.map((l) => {
          const limit = l.bandwidth_mb ? l.bandwidth_mb * 1e6 : null
          const share = limit ? l.sent_today / limit : 0
          return (
            <div key={l.id} className={`${ROW} max-lg:grid-cols-2 ${LINK_COLUMNS}`}>
              <span className="flex min-w-0 items-center gap-2.5 max-lg:col-span-2">
                <span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-surface-2">
                  <LinkIcon />
                </span>
                <span className="flex min-w-0 flex-col">
                  <Cut className="font-semibold">{l.subtitle ? `${l.subtitle} · ${l.title}` : l.title}</Cut>
                  <span className="text-xs text-muted">{LINK_KINDS[l.kind] ?? cap(l.kind)}</span>
                </span>
              </span>
              <span className="flex min-w-0 items-center gap-2">
                <span className="size-5 shrink-0 overflow-hidden rounded-full [&>*]:size-5 [&>*]:text-[10px]">
                  <Avatar url={l.maker_thumb_url} name={l.maker} />
                </span>
                <Cut>{l.maker}</Cut>
              </span>
              <Line>
                <span className="tabular-nums">{cap(formatCountInText(l.listening))}</span>
                {l.countries.length > 0 && (
                  <Tooltip content="IP address location" className="flex items-center gap-1">
                    {l.countries.map((code) => (
                      <FlagIcon key={code} code={code} className="h-3.5" />
                    ))}
                  </Tooltip>
                )}
              </Line>
              <span className="text-muted">{linkQuality(l.quality)}</span>
              {limit ? (
                <Tooltip content="Bandwidth limit" className="flex flex-col gap-1 text-xs text-muted">
                  <Bar share={share} tone={share > 0.8 ? 'warn' : 'accent'} />
                  <span className="tabular-nums">
                    {formatBytes(l.sent_today)} of {formatBytes(limit)}
                  </span>
                </Tooltip>
              ) : (
                <span className="text-xs text-muted">{formatBytes(l.sent_today)} today, no limit</span>
              )}
              <span className="tabular-nums lg:text-right">{formatCount(l.plays)}</span>
            </div>
          )
        })}
      </div>
    </section>
  )
}

// --- The host machine ----------------------------------------------------------------------

function chartPoints(at: string[], values: (number | null)[], span: HistorySpan, scale = 1): AreaPoint[] {
  const { step, axis } = SPAN_SHOWN[span]
  return at.map((iso, i) => {
    const time = new Date(iso)
    const hhmm = time.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
    const day = time.toLocaleDateString([], { weekday: 'short' })
    // (Within a step of the time: a time zone half an hour off still gets its labels. None at
    // the right end: it would be cut off.)
    const onAxis = (time.getHours() * 60 + time.getMinutes()) % axis < step && i < at.length - 1
    return {
      label: span === '7d' ? `${day} ${hhmm}` : hhmm,
      axis: onAxis ? (span === '7d' ? day : hhmm) : '',
      value: values[i] === null || values[i] === undefined ? null : values[i]! / scale,
    }
  })
}

function Tile({
  title,
  help,
  big,
  unit,
  aside,
  share,
  children,
}: {
  title: string
  help: string
  big: string
  unit: string
  aside: ReactNode
  share?: number | null
  children: ReactNode
}) {
  return (
    <div className="pop-card flex min-w-0 flex-col gap-1.5 rounded-2xl border border-border bg-surface p-4 pb-2.5">
      <h3 className="text-sm font-semibold text-muted">
        <Help text={help}>{title}</Help>
      </h3>
      <div className="flex items-baseline gap-2">
        <span className="font-display text-3xl font-semibold tabular-nums">{big}</span>
        <span className="text-sm text-muted">{unit}</span>
        <span className="ml-auto text-right text-xs text-muted max-sm:hidden">{aside}</span>
      </div>
      {share !== undefined && share !== null && <Bar share={share / 100} tone={share > 80 ? 'warn' : 'accent'} className="h-1.5" />}
      <div className="mt-1.5">{children}</div>
    </div>
  )
}

function Peak({ values, show, span }: { values: (number | null)[]; show: (n: number) => string; span: HistorySpan }) {
  const known = values.filter((v): v is number => v !== null)
  return known.length ? (
    <>
      Peak {show(Math.max(...known))} in {SPAN_SHOWN[span].within}
    </>
  ) : null
}

function ServerTiles({ stats, live, span }: { stats: ServerStats; live: boolean; span: HistorySpan }) {
  const history = useServerHistory(live, span).data
  const at = history?.at ?? []
  const total = stats.memory_total ?? history?.memory_total ?? null
  const cpuPoints = chartPoints(at, history?.cpu ?? [], span)
  const memoryPoints = chartPoints(at, history?.memory ?? [], span, 1e9)
  const ratePoints = chartPoints(at, history?.mbps ?? [], span)
  const last = SPAN_SHOWN[span].last
  const mbps = stats.kbps / 1000
  return (
    <div className="grid gap-3 lg:grid-cols-3">
      <Tile
        title="CPU"
        help={`How busy the machine’s ${formatCountInText(stats.cores)} cores are, all together.`}
        big={stats.cpu === null ? '–' : `${Math.round(stats.cpu)}`}
        unit="%"
        share={stats.cpu}
        aside={
          <>
            {formatCount(stats.cores)} cores
            <br />
            <Peak values={history?.cpu ?? []} show={(n) => `${Math.round(n)}%`} span={span} />
          </>
        }
      >
        <AreaChart points={cpuPoints} top={100} height={110} unit={(n) => `${Math.round(n)}%`} caption={`The machine’s CPU, ${last}`} />
      </Tile>
      <Tile
        title="Memory"
        help="Memory in use on the whole machine, not counting the system’s cache."
        big={stats.memory === null ? '–' : (stats.memory / 1e9).toFixed(1)}
        unit={total ? `of ${gigabytes(total)}` : 'GB'}
        share={stats.memory !== null && total ? (stats.memory / total) * 100 : null}
        aside={
          <>
            {stats.memory !== null && total ? `${Math.round((stats.memory / total) * 100)}% in use` : ''}
            <br />
            <Peak values={history?.memory ?? []} show={gigabytes} span={span} />
          </>
        }
      >
        <AreaChart
          points={memoryPoints}
          top={total ? Math.ceil(total / 1e9) : undefined}
          height={110}
          unit={(n) => `${n.toFixed(1)} GB`}
          caption={`The machine’s memory in use, ${last}`}
        />
      </Tile>
      <Tile
        title="Streaming"
        help="The audio Humpback sends to players and public links."
        big={mbps.toFixed(1)}
        unit="Mbit/s"
        aside={
          <>
            {stats.streams === 0 ? 'No streams' : stats.streams === 1 ? 'One stream' : `${cap(formatCountInText(stats.streams))} streams`}
            <br />
            {formatBytes(stats.sent_today)} today
          </>
        }
      >
        <AreaChart points={ratePoints} height={110} unit={(n) => `${n.toFixed(1)} Mbit/s`} caption={`The audio sent, ${last}`} />
      </Tile>
    </div>
  )
}

const PART_NAMES: Record<string, [string, string]> = {
  web: ['Web', 'Pages, the API, and passing the audio on (converting it when asked).'],
  worker: ['Worker', 'Background jobs: scanning, artwork, history, and the DJs’ lists.'],
  analyser: ['Analyser', 'Sound analysis.'],
  database: ['Database', 'PostgreSQL. Timed by the web app, as each answer comes back.'],
  media: ['Media', 'Reads the music files for the web app. Timed from asking for a file to its first bytes.'],
  tailscale: ['Tailscale', 'Tailscale’s container, asked through its socket.'],
  cloudflare: ['Cloudflare', 'Seen from the requests that come through Cloudflare.'],
}
const PART_COLUMNS = 'lg:grid-cols-[15rem_3rem_1fr_5.5rem_1fr]'

function ms(n: number | null | undefined): string {
  if (n === null || n === undefined) return '–'
  return n < 10 ? `${n.toFixed(1)} ms` : `${Math.round(n)} ms`
}

function PartName({ part, pill }: { part: string; pill?: ReactNode }) {
  const [name, help] = PART_NAMES[part] ?? [cap(part), '']
  return (
    <span className="flex min-w-0 items-center gap-2 max-lg:col-span-2">
      <BoxIcon />
      {help ? <Help text={help}>{name}</Help> : name}
      {pill}
    </span>
  )
}

function Stats({ items }: { items: [string, string, string?][] }) {
  return (
    <span className="flex flex-wrap items-center gap-x-5 gap-y-1.5 text-muted max-lg:col-span-2 lg:col-span-4">
      {items.map(([label, value, help]) => (
        <span key={label} className="inline-flex items-baseline gap-1.5">
          {help ? <Help text={help}>{label}</Help> : label} <b className="font-semibold tabular-nums text-text">{value}</b>
        </span>
      ))}
    </span>
  )
}

/** CPU and memory, each its number then its bar on a wide window (the bar filling the rest of
 * its column), each its bar then its number on a narrow one. */
function Usage({ part, memoryTotal }: { part: ServerPart; memoryTotal: number | null }) {
  return (
    <>
      <Bar share={(part.cpu ?? 0) / 100} className="h-1.5 lg:order-2" />
      <span className="text-right tabular-nums lg:order-1">
        {part.cpu === null || part.cpu === undefined ? '–' : `${Math.round(part.cpu)}%`}
        <span className="text-muted lg:hidden"> CPU</span>
      </span>
      <Bar share={part.memory && memoryTotal ? part.memory / memoryTotal : 0} className="h-1.5 lg:order-4" />
      <span className="text-right tabular-nums lg:order-3">
        {part.memory === null || part.memory === undefined ? '–' : formatBytes(part.memory)}
        <span className="text-muted lg:hidden"> memory</span>
      </span>
    </>
  )
}

/** How often the web app kept things waiting in the last hour, when it did: in amber from
 * where the admins are told about it (and asked to think about WEB_WORKERS). */
function BusyPill({ part }: { part: ServerPart }) {
  const busy = part.busy_minutes ?? 0
  if (!busy) return null
  const often = part.busy_from != null && busy >= part.busy_from
  return (
    <Pill
      tone={often ? 'converted' : 'plain'}
      tip={`Minutes in the last hour when pages or the player waited over half a second for the web app.${
        part.busy_from != null
          ? ` From ${part.busy_from}, admins get a notification saying whether another web process (WEB_WORKERS) would help.`
          : ''
      }`}
    >
      {`Busy ${busy} min of 60`}
    </Pill>
  )
}

function Containers({ stats }: { stats: ServerStats }) {
  const byName = new Map(stats.parts.map((p) => [p.part, p]))
  const total = stats.memory_total ?? null
  const row = `${ROW} max-lg:grid-cols-[1fr_7rem] ${PART_COLUMNS}`
  const ts = stats.tailscale
  const cloudflare = byName.get('cloudflare')
  return (
    <div className="pop-card rounded-2xl border border-border bg-surface py-1">
      <div className={`${ROW} ${HEAD} ${PART_COLUMNS}`}>
        <span>Containers</span>
        {/* Over the numbers, lined up with them on the right. */}
        <span className="text-right">CPU</span>
        <span />
        <span className="text-right">Memory</span>
        <span />
      </div>
      {(['web', 'worker', 'analyser'] as const).map((name) => {
        const part = byName.get(name)
        if (!part) return null
        const left = name === 'analyser' && part.note ? Number(part.note) : null
        return (
          <div key={name} className={row}>
            <PartName
              part={name}
              pill={
                left ? (
                  <Pill>{`${formatCount(left)} ${left === 1 ? 'track' : 'tracks'} left`}</Pill>
                ) : name === 'web' ? (
                  <BusyPill part={part} />
                ) : undefined
              }
            />
            <Usage part={part} memoryTotal={total} />
          </div>
        )
      })}
      {byName.get('database') && (
        <div className={row}>
          <PartName part="database" />
          <Stats
            items={[
              [
                'Typical answer',
                ms(byName.get('database')!.typical_ms),
                'Half of the database’s answers in the last few minutes came back faster than this.',
              ],
              ['Slowest 1 in 20', ms(byName.get('database')!.slow_ms), '95 in 100 answers came back faster than this.'],
              [
                'Connections',
                byName.get('database')!.connections_max
                  ? `${byName.get('database')!.connections} of ${byName.get('database')!.connections_max}`
                  : String(byName.get('database')!.connections ?? '–'),
              ],
            ]}
          />
        </div>
      )}
      {byName.get('media') && (
        <div className={row}>
          <PartName part="media" />
          <Stats
            items={[
              [
                'Typical start',
                ms(byName.get('media')!.typical_ms),
                'Time from asking for a file to its first bytes, over the last few minutes.',
              ],
              [
                'Slowest 1 in 20',
                ms(byName.get('media')!.slow_ms),
                'Slow starts often mean the music is on a disk that had gone to sleep, or over the network.',
              ],
              ...(byName.get('media')!.files_open !== null && byName.get('media')!.files_open !== undefined
                ? [
                    [
                      'Files open',
                      formatCount(byName.get('media')!.files_open!),
                      'Files the media service is reading now: tracks being sent, and tracks being converted.',
                    ] as [string, string, string],
                  ]
                : []),
            ]}
          />
        </div>
      )}
      {ts && (
        <div className={row}>
          <PartName
            part="tailscale"
            pill={<Pill tone={ts.state === 'Running' ? 'good' : 'converted'}>{ts.state === 'Running' ? 'Connected' : ts.state}</Pill>}
          />
          <Stats
            items={[
              ['Devices online', `${ts.online} of ${ts.devices}`],
              ...(ts.relay
                ? [
                    ['Nearest relay', ts.relay.toUpperCase(), 'Tailscale’s nearest relay. Direct connections don’t go through it.'] as [
                      string,
                      string,
                      string,
                    ],
                  ]
                : []),
              ['Funnel', ts.funnel ? 'On' : 'Off', 'Funnel lets people outside your tailnet reach Humpback, for public links.'],
              ts.sent_today !== null && ts.sent_today !== undefined
                ? ['Sent today', formatBytes(ts.sent_today), 'Sent to the tailnet’s devices since midnight.']
                : ['Sent', formatBytes(ts.sent), 'Sent to the tailnet’s devices since Tailscale started.'],
            ]}
          />
        </div>
      )}
      {cloudflare && (
        <div className={row}>
          <PartName
            part="cloudflare"
            pill={
              cloudflare.tunnel === null || cloudflare.tunnel === undefined ? undefined : cloudflare.tunnel ? (
                <Pill tone="good">Tunnel connected</Pill>
              ) : (
                <Pill tone="converted" tip="cloudflared is running, but has no connection to Cloudflare.">
                  Tunnel down
                </Pill>
              )
            }
          />
          <Stats
            items={[
              ['Through Cloudflare', `${formatCount(cloudflare.requests ?? 0)} requests in the last hour`],
              ...(cloudflare.through_today !== null && cloudflare.through_today !== undefined
                ? [
                    [
                      'Bandwidth used',
                      formatBytes(cloudflare.through_today),
                      'Everything through cloudflared’s tunnel since midnight, both ways: music, pages and pictures.',
                    ] as [string, string, string],
                  ]
                : []),
              ...(cloudflare.connections !== null && cloudflare.connections !== undefined
                ? [
                    [
                      'Tunnel connections',
                      formatCount(cloudflare.connections),
                      'cloudflared keeps several connections to nearby Cloudflare data centres, in case one goes.',
                    ] as [string, string, string],
                  ]
                : []),
              ...(cloudflare.note
                ? [['Edge', cloudflare.note, 'The Cloudflare data centre the latest requests came through.'] as [string, string, string]]
                : []),
            ]}
          />
        </div>
      )}
    </div>
  )
}

function HostMachine({ stats, live }: { stats: ServerStats; live: boolean }) {
  const [span, setSpan] = useStoredChoice('server-stats-span', SPANS, '24h')
  return (
    <section className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="text-lg font-semibold">
          <Help text="CPU and memory are the whole machine’s: Humpback’s and anything else running on it. The containers below are Humpback’s own.">
            Host machine
          </Help>
        </h2>
        <Segmented className="ml-auto" size="sm" label="Time span" value={span} onChange={setSpan} options={SPAN_NAMES} />
      </div>
      <ServerTiles stats={stats} live={live} span={span} />
      <Containers stats={stats} />
    </section>
  )
}

// --- Top listeners -------------------------------------------------------------------------

const SORT_NAMES: Record<Sort, string> = { scrobbles: 'Scrobbles', hours: 'Hours', sent: 'Data' }
const TOP_COLUMNS = 'grid-cols-[1.5rem_1fr_5.5rem] lg:grid-cols-[1.75rem_12rem_1fr_7rem_7rem_7rem]'

function sortValue(t: TopListener, sort: Sort): number {
  return sort === 'scrobbles' ? t.scrobbles : sort === 'hours' ? t.hours : t.sent
}
function showValue(t: TopListener, sort: Sort): string {
  if (sort === 'scrobbles') return formatCount(t.scrobbles)
  if (sort === 'hours') return t.hours >= 100 ? formatCount(Math.round(t.hours)) : t.hours.toFixed(1)
  return formatBytes(t.sent)
}

function TopListeners({ playingNow }: { playingNow: Set<number> }) {
  const [period, setPeriod] = useState<TopPeriod>('7')
  const [sort, setSort] = useState<Sort>('scrobbles')
  const top = useTopListeners(period)
  const rows = [...(top.data ?? [])].sort((a, b) => sortValue(b, sort) - sortValue(a, sort))
  return (
    <section className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="text-lg font-semibold">Top listeners</h2>
        <Segmented className="ml-auto" size="sm" label="Period" value={period} onChange={setPeriod} options={PERIODS} />
      </div>
      <div className="pop-card rounded-2xl border border-border bg-surface py-1">
        <div className={`${ROW} ${HEAD} ${TOP_COLUMNS}`}>
          <span />
          <span>Who</span>
          <span>
            <Help text="How many of their scrobbles were by the one artist they played most.">One artist</Help>
          </span>
          {SORTS.map((s) => (
            <span key={s} className="text-right">
              <Tooltip content={`Rank by ${SORT_NAMES[s].toLowerCase()}`}>
                <button
                  type="button"
                  aria-pressed={s === sort}
                  onClick={() => setSort(s)}
                  className={`uppercase tracking-wider ${s === sort ? 'text-accent' : 'hover:text-text'}`}
                >
                  {SORT_NAMES[s]}
                  {s === sort ? ' ↓' : ''}
                </button>
              </Tooltip>
            </span>
          ))}
        </div>
        {top.isPending ? (
          <div className="flex justify-center p-6">
            <Spinner />
          </div>
        ) : rows.length === 0 ? (
          <p className="p-6 text-center text-sm text-muted">Nobody has listened in this time.</p>
        ) : (
          rows.map((t, n) => (
            <div key={t.user_id} className={`${ROW} ${TOP_COLUMNS} items-center`}>
              <span className="tabular-nums text-muted">{n + 1}</span>
              <span className="flex min-w-0 items-center gap-2.5">
                <span className="size-6 shrink-0 overflow-hidden rounded-full [&>*]:size-6 [&>*]:text-[11px]">
                  <Avatar url={t.thumb_url} name={t.username} />
                </span>
                <Cut>{t.username}</Cut>
                {playingNow.has(t.user_id) && (
                  <Tooltip content="Playing now" className="flex text-accent">
                    <SpeakerIcon className="size-3.5" />
                  </Tooltip>
                )}
              </span>
              <span className="flex min-w-0 items-center gap-2.5 max-lg:hidden">
                {t.top_artist_share !== null && t.top_artist_share !== undefined && (
                  <>
                    <span className="w-10 shrink-0 text-right text-xs tabular-nums text-muted">
                      {Math.round(t.top_artist_share * 100)}%
                    </span>
                    <Bar share={t.top_artist_share} className="h-2 flex-1" />
                  </>
                )}
              </span>
              {SORTS.map((s) => (
                <span key={s} className={`text-right tabular-nums ${s === sort ? 'font-semibold text-text' : 'text-muted max-lg:hidden'}`}>
                  {showValue(t, s)}
                </span>
              ))}
            </div>
          ))
        )}
      </div>
    </section>
  )
}

// --- The page ------------------------------------------------------------------------------

/** Server stats, for admins: what's playing now and how, the public links being played, the
 * machine and Humpback's containers, up to the last seven days, and the top listeners. */
export function ServerStatsPage() {
  const me = useMe().data
  const admin = Boolean(me?.is_admin)
  const stats = useServerStats(admin)
  const { active } = useActiveLibrary()
  const savePreferences = useSetPreferences()
  if (me && !admin) return <Navigate to="/" replace />
  const counted = me?.preferences?.server_stats_count !== false
  const data = stats.data
  return (
    <div className="flex flex-col gap-8">
      <div className="-mb-6 flex flex-wrap items-start gap-x-4">
        <PageTitle
          subtitle={
            <span className="inline-flex items-center gap-1.5">
              <span className="relative flex size-2">
                <span className="absolute inline-flex size-full animate-ping rounded-full bg-ok opacity-60 motion-reduce:hidden" />
                <span className="relative inline-flex size-2 rounded-full bg-ok" />
              </span>
              Live
            </span>
          }
        >
          <span className="inline-flex items-center gap-2">
            <PulseIcon className="size-6 text-accent" />
            Server stats
          </span>
        </PageTitle>
        <SwitchRow
          className="ml-auto mt-1.5 text-sm"
          label="Icon pulse"
          labelFirst
          help="The Server stats icon beats while something plays: quicker, and with more dots, the more streams there are. Only for you."
          on={counted}
          onChange={(on) => savePreferences.mutate({ server_stats_count: on })}
        />
      </div>
      {!data ? (
        <div className="flex justify-center p-10">
          <Spinner large />
        </div>
      ) : (
        <>
          <PlayingNowSection stats={data} updatedAt={stats.dataUpdatedAt} libraryId={active?.id ?? null} />
          {data.links.length > 0 && <LinksSection links={data.links} />}
          <HostMachine stats={data} live={admin} />
          <TopListeners playingNow={new Set(data.playing.filter((p) => p.state !== 'paused').map((p) => p.user_id))} />
        </>
      )}
    </div>
  )
}
