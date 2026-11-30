import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, unwrap, type Schemas } from './client'

export type Tailscale = Schemas['TailscaleOut']

/** Tailscale's container: how it is (asked again every few seconds until it's running). */
export function useTailscale() {
  return useQuery({
    queryKey: ['admin', 'tailscale'],
    queryFn: () => unwrap(api.GET('/api/admin/tailscale')),
    // Asked again until it's running with HTTPS (both are done outside Plekstender).
    refetchInterval: (query) => {
      const t = query.state.data
      // Not answering (or not there): again until it is, as its container may be restarting.
      if (t && (!t.available || t.error)) return 5000
      // Not while it's disconnected on purpose: nothing will change by itself.
      return t?.available && !t.disconnected && (t.state !== 'Running' || !t.https) ? 5000 : false
    },
  })
}

/** Serve (the tailnet) and Funnel (the internet) on or off. */
export function useSetTailscale() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: Schemas['TailscaleIn']) => unwrap(api.PUT('/api/admin/tailscale', { body })),
    onSuccess: (data) => qc.setQueryData(['admin', 'tailscale'], data),
  })
}

/** Disconnect (still signed in), connect again, or sign out (off the tailnet for good). */
export function useTailscaleAction() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (action: 'disconnect' | 'connect' | 'sign-out') =>
      unwrap(api.POST('/api/admin/tailscale/{action}', { params: { path: { action } } })),
    onSuccess: (data) => qc.setQueryData(['admin', 'tailscale'], data),
  })
}
