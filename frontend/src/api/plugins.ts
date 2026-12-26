import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useMemo } from 'react'
import { api, unwrap, type Schemas } from './client'

/** Plugins (humpback.plugins): sources other people describe. Admins add and set them up;
 * everyone sees which are on, to name what they found. */

export type PluginInfo = Schemas['PluginOut']
export type PluginCheck = Schemas['PluginCheckOut']
export type PluginIndex = Schemas['PluginIndexOut']
export type PluginIndexEntry = Schemas['PluginIndexEntryOut']

const admin = ['admin', 'plugins'] as const
const inUse = ['plugins', 'in-use'] as const
const index = ['admin', 'plugins', 'index'] as const

export function usePlugins() {
  return useQuery({ queryKey: admin, queryFn: () => unwrap(api.GET('/api/admin/plugins')) })
}

/** The plugins that are on (anyone signed in): their names, by where what they found is kept. */
export function usePluginsInUse() {
  return useQuery({ queryKey: inUse, queryFn: () => unwrap(api.GET('/api/about/plugins')), staleTime: 5 * 60_000 })
}

/** What the plugin index lists, each with whether it's added here and has an update (the
 * server fetches the index at most every ten minutes). */
export function usePluginIndex() {
  return useQuery({ queryKey: index, queryFn: () => unwrap(api.GET('/api/admin/plugins/index')), staleTime: 5 * 60_000 })
}

function useChanged() {
  const qc = useQueryClient()
  return () => {
    void qc.invalidateQueries({ queryKey: admin }) // (the index's "added" and "update" too)
    void qc.invalidateQueries({ queryKey: inUse })
  }
}

export function useAddFromIndex() {
  const changed = useChanged()
  return useMutation({
    mutationFn: (id: string) => unwrap(api.POST('/api/admin/plugins/index', { body: { id } })),
    onSuccess: changed,
  })
}

/** The version the index lists now, in place of the one added. */
export function useUpdatePlugin(id: string) {
  const changed = useChanged()
  return useMutation({
    mutationFn: () => unwrap(api.POST('/api/admin/plugins/{plugin_id}/update', { params: { path: { plugin_id: id } } })),
    onSuccess: changed,
  })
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

/** A picture plugin's tab where pictures are chosen: where what it finds is kept. */
export type PluginTab = `plugin:${string}`
export type PictureKind = NonNullable<Schemas['PluginInUseOut']['pictures']>

export const isPluginTab = (key: string): key is PluginTab => key.startsWith('plugin:')

/** The picture plugins that are on for covers, header pictures, or logos: a tab each, after
 * the built-in sources. */
export function usePicturePlugins(pictures: PictureKind): { tab: PluginTab; name: string }[] {
  const on = usePluginsInUse().data
  return useMemo(
    () =>
      (on ?? []).filter((p) => p.kind === 'picture' && p.pictures === pictures).map((p) => ({ tab: p.source as PluginTab, name: p.name })),
    [on, pictures],
  )
}

/** What a picture plugin finds for an album or an artist: asked when its tab is opened (one
 * of the plugin's day's requests), and chosen from as the image search's are. */
export function pluginPictures(libraryId: number, tab: PluginTab, of: { album: number } | { artist: number }) {
  const plugin_id = tab.slice('plugin:'.length)
  return 'album' in of
    ? unwrap(
        api.GET('/api/libraries/{library_id}/artwork/albums/{item_key}/plugins/{plugin_id}', {
          params: { path: { library_id: libraryId, item_key: of.album, plugin_id } },
        }),
      )
    : unwrap(
        api.GET('/api/libraries/{library_id}/artwork/artists/{item_key}/plugins/{plugin_id}', {
          params: { path: { library_id: libraryId, item_key: of.artist, plugin_id } },
        }),
      )
}
