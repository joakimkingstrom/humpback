import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, unwrap } from './client'

const KEY = ['notifications'] as const

export function useNotifications() {
  return useQuery({
    queryKey: KEY,
    queryFn: () => unwrap(api.GET('/api/notifications')),
    refetchInterval: 2 * 60_000,
  })
}

/** Several shown as one: what's done to it is done to each. */
const each = (ids: number[], post: (id: number) => Parameters<typeof unwrap>[0]) => Promise.all(ids.map((id) => unwrap(post(id))))

/** What's done to a notification, given all it stands for (`ids`). */
export function useNotificationActions() {
  const qc = useQueryClient()
  const done = () => qc.invalidateQueries({ queryKey: KEY })
  const read = useMutation({
    mutationFn: (ids: number[]) => unwrap(api.POST('/api/notifications/read', { body: { ids } })),
    onSuccess: done,
  })
  const dismiss = useMutation({
    mutationFn: (ids: number[]) =>
      each(ids, (id) => api.POST('/api/notifications/{notification_id}/dismiss', { params: { path: { notification_id: id } } })),
    onSettled: done,
  })
  const hide = useMutation({
    mutationFn: (ids: number[]) =>
      each(ids, (id) => api.POST('/api/notifications/{notification_id}/hide', { params: { path: { notification_id: id } } })),
    onSettled: done,
  })
  return { read, dismiss, hide }
}
