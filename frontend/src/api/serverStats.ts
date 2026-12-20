import { useQuery } from '@tanstack/react-query'
import { api, unwrap, type Schemas } from './client'

export type ServerStats = Schemas['ServerStatsOut']
export type PlayingNow = Schemas['PlayingNowOut']
export type PublicLinkPlaying = Schemas['PublicLinkPlayingOut']
export type ServerPart = Schemas['ServerPartOut']
export type TopListener = Schemas['TopListenerOut']
export type TopPeriod = 'today' | '7' | '30' | 'all'

const keys = {
  stats: ['server-stats'] as const,
  streams: ['server-stats', 'streams'] as const,
  history: ['server-stats', 'history'] as const,
  top: (period: TopPeriod) => ['server-stats', 'top', period] as const,
}

/** What's playing now, the public links being played, the machine and the containers: read
 * again every few seconds while `live`. */
export function useServerStats(live: boolean) {
  return useQuery({
    queryKey: keys.stats,
    queryFn: () => unwrap(api.GET('/api/server-stats')),
    refetchInterval: live ? 5000 : false,
  })
}

/** How many streams are playing (the header's icon): admins only. */
export function useStreamCount(enabled: boolean) {
  return useQuery({
    queryKey: keys.streams,
    queryFn: () => unwrap(api.GET('/api/server-stats/streams')),
    enabled,
    refetchInterval: 30_000,
  })
}

/** The last 24 hours, five minutes a point (the samples are written each minute). */
export function useServerHistory(live: boolean) {
  return useQuery({
    queryKey: keys.history,
    queryFn: () => unwrap(api.GET('/api/server-stats/history')),
    refetchInterval: live ? 60_000 : false,
  })
}

export function useTopListeners(period: TopPeriod) {
  return useQuery({
    queryKey: keys.top(period),
    queryFn: () => unwrap(api.GET('/api/server-stats/top', { params: { query: { period } } })),
    staleTime: 60_000,
  })
}
