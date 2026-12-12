import { useQuery } from '@tanstack/react-query'
import { api, unwrap } from './client'
import { useMe } from './hooks'

/** The browser's day, as "YYYY-MM-DD" (its own time zone). */
export function localDay(now = new Date()): string {
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`
}

/** Today in music: your library's anniversaries and music's, for the browser's day. Asked
 * again every 20 s while the server is still fetching (`pending`). */
export function useToday(libraryId: number) {
  const charts = useMe().data?.preferences?.today_charts
  const date = localDay()
  return useQuery({
    queryKey: ['today', libraryId, date, charts?.join(',') ?? ''],
    queryFn: () => unwrap(api.GET('/api/today', { params: { query: { library_id: libraryId, date } } })),
    staleTime: 30 * 60_000,
    refetchInterval: (q) => (q.state.data?.pending ? 20_000 : false),
  })
}
