import { NavLink } from 'react-router'
import { useMe } from '../api/hooks'
import { useStreamCount } from '../api/serverStats'
import { iconButton } from './looks'
import { Tooltip } from './Tooltip'

/** The pulse: Server stats' icon, in the header and on its page. */
export function PulseIcon({ className = 'size-5' }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 24 24"
      className={className}
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden
    >
      <path d="M3 12h4l3-8 4 16 3-8h4" />
    </svg>
  )
}

/** Server stats, in the header: admins only. How many streams are playing shows on it,
 * unless the admin turned that off (on the page). */
export function ServerStatsButton() {
  const me = useMe().data
  const admin = Boolean(me?.is_admin)
  const counted = admin && me?.preferences?.server_stats_count !== false
  const streams = useStreamCount(counted).data?.streams ?? 0
  if (!admin) return null
  const shown = counted && streams > 0
  return (
    <Tooltip content={streams > 0 ? `Server stats · ${streams} ${streams === 1 ? 'stream' : 'streams'}` : 'Server stats'}>
      <NavLink
        to="/server"
        aria-label={shown ? `Server stats: ${streams} ${streams === 1 ? 'stream' : 'streams'} playing` : 'Server stats'}
        className={({ isActive }) => `relative ${iconButton} ${isActive ? 'bg-surface-2 text-accent' : ''}`}
      >
        <PulseIcon />
        {shown && (
          <span className="absolute -right-0.5 -top-0.5 flex min-w-4 items-center justify-center rounded-full bg-accent px-1 text-[10px] font-bold leading-4 text-on-accent tabular-nums">
            {streams > 99 ? '99+' : streams}
          </span>
        )}
      </NavLink>
    </Tooltip>
  )
}
