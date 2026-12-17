import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, unwrap, type Schemas } from './client'

/** Plugins (humpback.plugins): sources other people describe. Admins add and set them up;
 * everyone sees which are on, to name what they found. */

export type PluginInfo = Schemas['PluginOut']
export type PluginCheck = Schemas['PluginCheckOut']

const admin = ['admin', 'plugins'] as const
const inUse = ['plugins', 'in-use'] as const

export function usePlugins() {
  return useQuery({ queryKey: admin, queryFn: () => unwrap(api.GET('/api/admin/plugins')) })
}

/** The plugins that are on (anyone signed in): their names, by where what they found is kept. */
export function usePluginsInUse() {
  return useQuery({ queryKey: inUse, queryFn: () => unwrap(api.GET('/api/about/plugins')), staleTime: 5 * 60_000 })
}

function useChanged() {
  const qc = useQueryClient()
  return () => {
    void qc.invalidateQueries({ queryKey: admin })
    void qc.invalidateQueries({ queryKey: inUse })
  }
}

export function useAddPlugin() {
  const changed = useChanged()
  return useMutation({
    mutationFn: (from: { url: string } | { text: string }) =>
      'url' in from
        ? unwrap(api.POST('/api/admin/plugins/address', { body: from }))
        : unwrap(api.POST('/api/admin/plugins/file', { body: from })),
    onSuccess: changed,
  })
}

export function useChangePlugin(id: string) {
  const changed = useChanged()
  return useMutation({
    mutationFn: (body: Schemas['PluginChangeIn']) =>
      unwrap(api.PUT('/api/admin/plugins/{plugin_id}', { params: { path: { plugin_id: id } }, body })),
    onSuccess: changed,
  })
}

export function useRemovePlugin(id: string) {
  const changed = useChanged()
  return useMutation({
    mutationFn: () => unwrap(api.DELETE('/api/admin/plugins/{plugin_id}', { params: { path: { plugin_id: id } } })),
    onSuccess: changed,
  })
}

export function useCheckPlugin(id: string) {
  const changed = useChanged()
  return useMutation({
    mutationFn: () => unwrap(api.POST('/api/admin/plugins/{plugin_id}/check', { params: { path: { plugin_id: id } } })),
    onSuccess: changed,
  })
}
