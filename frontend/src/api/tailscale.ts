import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, unwrap, type Schemas } from './client'

export type Tailscale = Schemas['TailscaleOut']

/** Tailscale's container: how it is (asked again every few seconds until it's running). */
export function useTailscale() {
  return useQuery({
    queryKey: ['admin', 'tailscale'],
    queryFn: () => unwrap(api.GET('/api/admin/tailscale')),
    refetchInterval: (query) => (query.state.data?.available && query.state.data.state !== 'Running' ? 5000 : false),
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
