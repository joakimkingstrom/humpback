import type { CSSProperties } from 'react'
import { NavLink } from 'react-router'
import { useMe } from '../api/hooks'
import { useStreamCount } from '../api/serverStats'
import { iconButton } from './looks'
import { Tooltip } from './Tooltip'

const TRACE = 'M3 12h4l3-8 4 16 3-8h4'
/** The glow around each dot: how far it reaches either side (of the trace's 100) and how
 * strongly; together they fade out from the dot. */
const GLOW: [number, number][] = [
  [16, 0.15],
  [10, 0.25],
  [5, 0.4],
]

/** One beat, in seconds: a slow, steady heart for one stream, quicker for each one more, up to
 * four. */
function beatSeconds(streams: number) {
  return 1.2 - 0.17 * (Math.min(Math.max(streams, 1), 4) - 1)
}

/** The pulse: Server stats' icon, in the header and on its page. While streams play it beats
 * (da-dum), with a dot a stream (up to four) running along the trace each beat. */
export function PulseIcon({ className = 'size-5', streams = 0 }: { className?: string; streams?: number }) {
  const dots = Math.min(streams, 4)
  return (
    <svg
      viewBox="0 0 24 24"
      className={`${className} ${dots ? 'heartbeat' : ''}`}
      style={dots ? ({ '--beat': `${beatSeconds(streams)}s` } as CSSProperties) : undefined}
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden
    >
      <path d={TRACE} />
      {Array.from({ length: dots }, (_, i) => (
        <g key={i} style={{ '--dot': i } as CSSProperties}>
          {/* The line lit up around the dot, brightest at it: a few lengths of it, one over
           * another, each centred on the dot. */}
          {GLOW.map(([half, strength]) => (
            <path
              key={half}
              d={TRACE}
              pathLength={100}
              className="heartbeat-glow"
              style={{ strokeDasharray: `${half} ${400 - 2 * half} ${half} 0`, strokeOpacity: strength }}
            />
          ))}
          <path d={TRACE} pathLength={100} className="heartbeat-dot" />
        </g>
      ))}
    </svg>
  )
}

/** Server stats, in the header: admins only. It beats while someone else plays (the admin's own
 * players don't count, links' listeners do), unless the admin turned that off (on the page). */
export function ServerStatsButton() {
  const me = useMe().data
  const admin = Boolean(me?.is_admin)
  const counted = admin && me?.preferences?.server_stats_count !== false
  const count = useStreamCount(counted).data
  const streams = count?.streams ?? 0
  const others = count?.others ?? 0
  if (!admin) return null
  const shown = counted && streams > 0
  return (
    <Tooltip content={streams > 0 ? `Server stats · ${streams} ${streams === 1 ? 'stream' : 'streams'}` : 'Server stats'}>
      <NavLink
        to="/server"
        aria-label={shown ? `Server stats: ${streams} ${streams === 1 ? 'stream' : 'streams'} playing` : 'Server stats'}
        className={({ isActive }) => `relative ${iconButton} ${isActive ? 'bg-surface-2 text-accent' : ''}`}
      >
        <PulseIcon streams={shown ? others : 0} />
      </NavLink>
    </Tooltip>
  )
}
