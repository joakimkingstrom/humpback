import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, unwrap } from './client'

const keys = {
  all: ['news'] as const,
  stories: (libraryId: number, about: 'all' | 'artists') => ['news', 'stories', libraryId, about] as const,
  admin: ['news', 'admin'] as const,
  mine: ['news', 'mine'] as const,
  sources: ['news', 'sources'] as const,
}

/** The latest stories (yours first and marked; `artists`: only those). */
export function useNews(libraryId: number, about: 'all' | 'artists' = 'all') {
  return useQuery({
    queryKey: keys.stories(libraryId, about),
    queryFn: () => unwrap(api.GET('/api/news', { params: { query: { library_id: libraryId, about } } })),
    staleTime: 10 * 60_000,
  })
}

/** The feeds your news comes from, and which you've left out. */
export function useNewsSources() {
  return useQuery({ queryKey: keys.sources, queryFn: () => unwrap(api.GET('/api/news/sources')) })
}

/** News on or off, and everyone's feeds (admins). */
export function useNewsAdmin() {
  return useQuery({ queryKey: keys.admin, queryFn: () => unwrap(api.GET('/api/news/admin')) })
}

export function useSwitchNews() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (enabled: boolean) => unwrap(api.PUT('/api/news/admin', { body: { enabled } })),
    onSuccess: (data) => {
      qc.setQueryData(keys.admin, data)
      qc.invalidateQueries({ queryKey: keys.all })
    },
  })
}

export function useSwitchSuggested() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ key, enabled }: { key: string; enabled: boolean }) =>
      unwrap(api.PUT('/api/news/admin/suggested/{key}', { params: { path: { key } }, body: { enabled } })),
    onSuccess: (data) => {
      qc.setQueryData(keys.admin, data)
      qc.invalidateQueries({ queryKey: keys.all })
    },
  })
}

/** Whether news is on, and your own feeds. */
export function useMyNews() {
  return useQuery({ queryKey: keys.mine, queryFn: () => unwrap(api.GET('/api/news/mine')) })
}

export function useAddNewsFeed() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ url, everyone = false }: { url: string; everyone?: boolean }) =>
      unwrap(api.POST('/api/news/feeds', { body: { url, everyone } })),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.all }),
  })
}

export function useRemoveNewsFeed() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (id: number) => unwrap(api.DELETE('/api/news/feeds/{feed_id}', { params: { path: { feed_id: id } } })),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.all }),
  })
}
