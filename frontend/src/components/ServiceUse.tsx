import { useServiceUse } from '../api/services'
import { formatBytes, formatCount, formatRelative } from '../format'

/** How much this server asked of a service in the last 30 days, in a line: requests, what
 * came back and when the last was. For the bottom of its card. */
export function ServiceUse({ service, className = '' }: { service: string; className?: string }) {
  const used = useServiceUse()
  if (!used.data) return null
  const now = used.data.get(service)
  return (
    <span className={`block text-xs text-muted ${className}`}>
      {now && now.requests > 0
        ? `Last 30 days: ${formatCount(now.requests)} ${now.requests === 1 ? 'request' : 'requests'} · ${formatBytes(now.bytes)}${now.last_at ? ` · last request ${formatRelative(now.last_at)}` : ''}`
        : 'Not asked in the last 30 days'}
    </span>
  )
}
