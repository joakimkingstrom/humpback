import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { api, unwrap, type Schemas } from './client'

export type EditorFolder = Schemas['EditorFolderOut']
export type EditorFile = Schemas['EditorFileOut']
export type EditorSelection = Schemas['EditorSelectionIn']

/** A folder's key among those chosen. */
export const folderKey = (f: { folder_id: number | null; path: string }) => `${f.folder_id ?? ''}:${f.path}`

const editorKey = (libraryId: number) => ['servers', libraryId, 'files', 'editor'] as const

/** The folders in one (none named: the music folders themselves). */
export function useEditorFolders(libraryId: number, folderId: number | null, path: string, enabled = true) {
  return useQuery({
    queryKey: [...editorKey(libraryId), 'folders', folderId, path],
    enabled,
    queryFn: () =>
      unwrap(
        api.GET('/api/libraries/{library_id}/files/editor/folders', {
          params: { path: { library_id: libraryId }, query: folderId === null ? {} : { folder_id: folderId, path } },
        }),
      ),
    staleTime: 60_000,
  })
}

/** The files chosen, with every tag. Files whose every tag hasn't been read yet are read
 * by the worker on asking; until they are, this asks again every second and a half. */
export function useEditorSelection(libraryId: number, selection: EditorSelection | null) {
  return useQuery({
    queryKey: [...editorKey(libraryId), 'selection', selection],
    enabled: selection !== null,
    placeholderData: keepPreviousData,
    queryFn: async () => {
      const data = await unwrap(
        api.POST('/api/libraries/{library_id}/files/editor/selection', {
          params: { path: { library_id: libraryId } },
          body: selection!,
        }),
      )
      const unread = data.files.filter((f) => !f.complete && !f.error).map((f) => f.file_id)
      if (unread.length)
        await unwrap(
          api.POST('/api/libraries/{library_id}/files/editor/read', {
            params: { path: { library_id: libraryId } },
            body: { file_ids: unread.slice(0, 5000) },
          }),
        )
      return data
    },
    refetchInterval: (query) => ((query.state.data?.unread ?? 0) > 0 ? 1500 : false),
  })
}

export type EditorFill = Schemas['EditorFillOut']

/** What the library knows about these files that their tags don't say (asked once a dialog
 * opens; not kept, as the tags may change under it). */
export function useEditorFill(libraryId: number, fileIds: number[]) {
  return useQuery({
    queryKey: [...editorKey(libraryId), 'fill', fileIds],
    queryFn: () =>
      unwrap(
        api.POST('/api/libraries/{library_id}/files/editor/fill', {
          params: { path: { library_id: libraryId } },
          body: { file_ids: fileIds },
        }),
      ),
    gcTime: 0,
    staleTime: 0,
  })
}
