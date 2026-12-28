import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, unwrap, type Schemas } from './client'

export type FilesSummary = Schemas['FilesSummaryOut']
export type TrackFile = Schemas['TrackFileOut']

const filesKeys = {
  all: (libraryId: number) => ['servers', libraryId, 'files'] as const,
  summary: (libraryId: number) => ['servers', libraryId, 'files', 'summary'] as const,
  album: (libraryId: number, key: number) => ['servers', libraryId, 'files', 'album', key] as const,
}

/** `reading`: the library says it's being read, so ask again till the scan shows here too;
 * no `libraryId` (no library yet): nothing to ask. */
export function useFilesSummary(libraryId: number | undefined, { reading = false }: { reading?: boolean } = {}) {
  const qc = useQueryClient()
  return useQuery({
    queryKey: filesKeys.summary(libraryId ?? 0),
    enabled: libraryId !== undefined,
    queryFn: async () => {
      const id = libraryId ?? 0
      const data = await unwrap(api.GET('/api/libraries/{library_id}/files/summary', { params: { path: { library_id: id } } }))
      // A scan just finished: albums' file views may have changed.
      const previous = qc.getQueryData<FilesSummary>(filesKeys.summary(id))
      if (previous?.active && !data.active) void qc.invalidateQueries({ queryKey: filesKeys.all(id) })
      return data
    },
    // (Asked on every artist's and album's page: not each time, it counts every file.)
    staleTime: 30_000,
    refetchInterval: (query) => (query.state.data?.active || reading ? 1500 : false),
  })
}

/** The files that couldn't be scanned, and why (not those ignored). */
export function useFileErrors(libraryId: number, enabled: boolean) {
  return useQuery({
    queryKey: [...filesKeys.summary(libraryId), 'errors'],
    queryFn: () => unwrap(api.GET('/api/libraries/{library_id}/files/errors', { params: { path: { library_id: libraryId } } })),
    enabled,
  })
}

/** Stop counting files as not scanned until they change: these, or (null) every one. */
export function useIgnoreFileErrors(libraryId: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (ids: number[] | null) =>
      unwrap(api.POST('/api/libraries/{library_id}/files/errors/ignore', { params: { path: { library_id: libraryId } }, body: { ids } })),
    // (The list is under the summary's key: both are asked again.)
    onSuccess: () => qc.invalidateQueries({ queryKey: filesKeys.summary(libraryId) }),
  })
}

/** What's arrived in the folders whose arrivals are tagged: how many are waiting, how many
 * were tagged lately, and the albums left to check. */
export function useArrivals(libraryId: number) {
  return useQuery({
    queryKey: [...filesKeys.summary(libraryId), 'arrivals'],
    queryFn: () => unwrap(api.GET('/api/libraries/{library_id}/files/arrivals', { params: { path: { library_id: libraryId } } })),
    refetchInterval: 60_000,
  })
}

/** Mark new arrivals checked: they leave the list. */
export function useArrivalsChecked(libraryId: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (ids: number[]) =>
      unwrap(
        api.POST('/api/libraries/{library_id}/files/arrivals/checked', { params: { path: { library_id: libraryId } }, body: { ids } }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: [...filesKeys.summary(libraryId), 'arrivals'] }),
  })
}

export function useStartScan(libraryId: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () => unwrap(api.POST('/api/libraries/{library_id}/files/scans', { params: { path: { library_id: libraryId } } })),
    onSuccess: () => qc.invalidateQueries({ queryKey: filesKeys.summary(libraryId) }),
  })
}

export function useAlbumFiles(libraryId: number, albumKey: number, enabled: boolean) {
  return useQuery({
    queryKey: filesKeys.album(libraryId, albumKey),
    enabled,
    queryFn: () =>
      unwrap(
        api.GET('/api/libraries/{library_id}/files/albums/{album_key}', {
          params: { path: { library_id: libraryId, album_key: albumKey } },
        }),
      ),
  })
}

export type TagChangeSet = Schemas['TagChangeSetOut']
export type TagChange = Schemas['TagChangeOut']
export type TagEdit = Schemas['TagEditChange']

export function useSetTagEditing(libraryId: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (on: boolean) =>
      unwrap(
        api.PUT('/api/libraries/{library_id}/files/settings', {
          params: { path: { library_id: libraryId } },
          body: { tag_editing: on },
        }),
      ),
    onSuccess: (data) => qc.setQueryData(filesKeys.summary(libraryId), data),
  })
}

const busy = (sets: TagChangeSet[] | undefined) => sets?.some((s) => s.status === 'queued' || s.status === 'running')

/** Edits that touched an album's or an artist's files, newest first (polled while the
 * worker is writing; the files' tags are refreshed when it's done). */
export function useTagHistory(libraryId: number, filter: { album?: number; artist?: number }) {
  const qc = useQueryClient()
  const key = [...filesKeys.all(libraryId), 'history', filter] as const
  return useQuery({
    queryKey: key,
    queryFn: async () => {
      const data = await unwrap(
        api.GET('/api/libraries/{library_id}/files/changes', {
          params: { path: { library_id: libraryId }, query: filter },
        }),
      )
      if (busy(qc.getQueryData<TagChangeSet[]>(key)) && !busy(data)) {
        // The worker finished: the files' tags changed.
        void qc.invalidateQueries({ queryKey: [...filesKeys.all(libraryId), 'album'] })
        void qc.invalidateQueries({ queryKey: [...filesKeys.all(libraryId), 'unknown'] })
        void qc.invalidateQueries({ queryKey: [...filesKeys.all(libraryId), 'artwork-summary'] })
        void qc.invalidateQueries({ queryKey: [...filesKeys.all(libraryId), 'editor'] })
      }
      return data
    },
    refetchInterval: (query) => (busy(query.state.data) ? 1500 : false),
  })
}

function useQueueTags<T>(libraryId: number, request: (body: T) => Promise<TagChangeSet>) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: request,
    onSuccess: () => qc.invalidateQueries({ queryKey: [...filesKeys.all(libraryId), 'history'] }),
  })
}

export function useEditTags(libraryId: number) {
  return useQueueTags(libraryId, (body: { description: string | null; changes: TagEdit[] }) =>
    unwrap(api.POST('/api/libraries/{library_id}/files/edits', { params: { path: { library_id: libraryId } }, body })),
  )
}

/** Undo picked changes, or a whole edit (`{ setId }`, any size). */
export function useUndoTags(libraryId: number) {
  return useQueueTags(libraryId, (what: number[] | { setId: number }) =>
    unwrap(
      api.POST('/api/libraries/{library_id}/files/undo', {
        params: { path: { library_id: libraryId } },
        body: Array.isArray(what) ? { change_ids: what } : { set_id: what.setId },
      }),
    ),
  )
}

/** What a bulk tag edit would change (nothing is written). */
export type TagsPreview = Schemas['TagsPreviewOut']

/** Write the original artist into the files of covers, as one edit. */
export function useWriteCoverTags(libraryId: number) {
  return useQueueTags<void>(libraryId, () =>
    unwrap(api.POST('/api/libraries/{library_id}/files/cover-tags', { params: { path: { library_id: libraryId } } })),
  )
}

export type MbRelease = Schemas['MbReleaseSummary']
export type MbApply = Schemas['MbApplyIn']
export type MbPreview = Schemas['MbPreviewOut']

/** Releases on MusicBrainz (by album and artist, or a pasted release link). */
export function useMbSearch(libraryId: number, search: { album: string; artist: string } | null) {
  return useQuery({
    queryKey: [...filesKeys.all(libraryId), 'musicbrainz', 'search', search],
    enabled: search !== null && search.album.trim() !== '',
    staleTime: Infinity,
    retry: false,
    queryFn: () =>
      unwrap(
        api.GET('/api/libraries/{library_id}/files/musicbrainz/search', {
          params: {
            path: { library_id: libraryId },
            query: { album: search!.album.trim(), artist: search!.artist.trim() || undefined },
          },
        }),
      ),
  })
}

/** Which file is which track of a release, and the tags that would change (nothing written). */
export function useMbPreview(libraryId: number, albumKey: number, body: MbApply | null) {
  return useQuery({
    queryKey: [...filesKeys.album(libraryId, albumKey), 'musicbrainz', body],
    enabled: body !== null,
    staleTime: Infinity,
    retry: false,
    placeholderData: keepPreviousData,
    queryFn: () =>
      unwrap(
        api.POST('/api/libraries/{library_id}/files/albums/{album_key}/musicbrainz/preview', {
          params: { path: { library_id: libraryId, album_key: albumKey } },
          body: body!,
        }),
      ),
  })
}

export function useMbApply(libraryId: number, albumKey: number) {
  return useQueueTags(libraryId, (body: MbApply) =>
    unwrap(
      api.POST('/api/libraries/{library_id}/files/albums/{album_key}/musicbrainz', {
        params: { path: { library_id: libraryId, album_key: albumKey } },
        body,
      }),
    ),
  )
}

export function mbCoverUrl(libraryId: number, releaseId: string) {
  return `/api/libraries/${libraryId}/files/musicbrainz/cover/${releaseId}`
}

// --- identifying files by sound ---------------------------------------------------------------

export type UnknownKind = Schemas['IdentifyIn']['kind'] & string
export type UnknownFile = Schemas['UnknownFileOut']
export type IdentityChoice = Schemas['IdentityChoice']
export type IdentifyStatus = Schemas['IdentifyStatusOut']

const identifyKeys = {
  status: (libraryId: number) => [...filesKeys.all(libraryId), 'identify'] as const,
  unknown: (libraryId: number, kind: string) => [...filesKeys.all(libraryId), 'unknown', kind] as const,
}

/** Whether an AcoustID key is set, and the latest identify job (polled while one runs). When
 * a job finishes, the lists of files and the album suggestions are fetched again. */
export function useIdentifyStatus(libraryId: number) {
  const qc = useQueryClient()
  return useQuery({
    queryKey: identifyKeys.status(libraryId),
    queryFn: async () => {
      const before = qc.getQueryData<IdentifyStatus>(identifyKeys.status(libraryId))
      const data = await unwrap(api.GET('/api/libraries/{library_id}/files/identify', { params: { path: { library_id: libraryId } } }))
      if (before?.active && !data.active) {
        qc.invalidateQueries({ queryKey: [...filesKeys.all(libraryId), 'unknown'] })
        qc.invalidateQueries({ queryKey: [...filesKeys.all(libraryId), 'suggested'] })
      }
      return data
    },
    refetchInterval: (query) => (query.state.data?.active ? 1500 : false),
  })
}

export function useStartIdentify(libraryId: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: Schemas['IdentifyIn']) =>
      unwrap(api.POST('/api/libraries/{library_id}/files/identify', { params: { path: { library_id: libraryId } }, body })),
    onSuccess: () => qc.invalidateQueries({ queryKey: identifyKeys.status(libraryId) }),
  })
}

/** Unknown files of a kind: how many, and the folders they're in; with `folder`, the files
 * in that folder ('' for the music folder itself; `musicFolder`: which, where there are several). */
export function useUnknownFiles(libraryId: number, kind: UnknownKind, folder: string | null = null, musicFolder: number | null = null) {
  return useQuery({
    queryKey: [...identifyKeys.unknown(libraryId, kind), folder, musicFolder],
    placeholderData: keepPreviousData,
    queryFn: () =>
      unwrap(
        api.GET('/api/libraries/{library_id}/files/unknown', {
          params: { path: { library_id: libraryId }, query: { kind, folder: folder ?? undefined, music_folder: musicFolder ?? undefined } },
        }),
      ),
  })
}

/** The tags the chosen matches would change (nothing written). */
export function useIdentifyPreview(libraryId: number, choices: IdentityChoice[]) {
  return useQuery({
    queryKey: [...filesKeys.all(libraryId), 'identify-preview', choices],
    gcTime: 0,
    retry: false,
    queryFn: () =>
      unwrap(
        api.POST('/api/libraries/{library_id}/files/identify/preview', {
          params: { path: { library_id: libraryId } },
          body: { choices },
        }),
      ),
  })
}

export function useIdentifyApply(libraryId: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (choices: IdentityChoice[]) =>
      unwrap(
        api.POST('/api/libraries/{library_id}/files/identify/apply', {
          params: { path: { library_id: libraryId } },
          body: { choices },
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: [...filesKeys.all(libraryId), 'history'] }),
  })
}

/** Releases an album's files sound like (once identified). */
export function useMbSuggested(libraryId: number, albumKey: number) {
  return useQuery({
    queryKey: [...filesKeys.all(libraryId), 'suggested', albumKey],
    queryFn: () =>
      unwrap(
        api.GET('/api/libraries/{library_id}/files/albums/{album_key}/musicbrainz/suggested', {
          params: { path: { library_id: libraryId, album_key: albumKey } },
        }),
      ),
  })
}

export function useAcoustIdKey(enabled: boolean) {
  return useQuery({ queryKey: ['admin', 'acoustid'], enabled, queryFn: () => unwrap(api.GET('/api/admin/acoustid')) })
}

/** The token ListenBrainz is asked with for how popular tracks are. */
export function useListenBrainzToken() {
  return useQuery({ queryKey: ['admin', 'listenbrainz'], queryFn: () => unwrap(api.GET('/api/admin/listenbrainz')) })
}

export function useSetListenBrainzToken() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (token: string | null) => unwrap(api.PUT('/api/admin/listenbrainz', { body: { api_key: token } })),
    onSuccess: (data) => {
      qc.setQueryData(['admin', 'listenbrainz'], data)
      qc.invalidateQueries({ queryKey: ['servers'] })
    },
  })
}

export function useSetAcoustIdKey() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (apiKey: string | null) => unwrap(api.PUT('/api/admin/acoustid', { body: { api_key: apiKey } })),
    onSuccess: (data) => {
      qc.setQueryData(['admin', 'acoustid'], data)
      qc.invalidateQueries({ queryKey: ['servers'] })
    },
  })
}

// --- renaming and moving files ----------------------------------------------------------------

export type RenamePlan = Schemas['RenamePlanOut']
export const DEFAULT_TEMPLATE = '{albumartist}/{album}/[{disc}-][{track:02} - ]{title}'

/** Start a dry run: where an album's or an artist's files would go (nothing moves). */
export function usePlanRenames(libraryId: number) {
  return useMutation({
    mutationFn: (body: Schemas['RenameIn']) =>
      unwrap(api.POST('/api/libraries/{library_id}/files/renames', { params: { path: { library_id: libraryId } }, body })),
  })
}

/** A dry run's result (polled until the worker has worked it out). */
export function useRenamePlan(libraryId: number, jobId: number | null) {
  return useQuery({
    queryKey: [...filesKeys.all(libraryId), 'renames', jobId],
    enabled: jobId !== null,
    queryFn: () =>
      unwrap(
        api.GET('/api/libraries/{library_id}/files/renames/{job_id}', {
          params: { path: { library_id: libraryId, job_id: jobId! } },
        }),
      ),
    refetchInterval: (query) => {
      const status = query.state.data?.job.status
      return status === 'queued' || status === 'running' ? 1000 : false
    },
  })
}

export function useApplyRenames(libraryId: number) {
  return useQueueTags(libraryId, (jobId: number) =>
    unwrap(
      api.POST('/api/libraries/{library_id}/files/renames/{job_id}/apply', {
        params: { path: { library_id: libraryId, job_id: jobId } },
      }),
    ),
  )
}

// --- .nfo files ---------------------------------------------------------------------------------

export type Nfo = Schemas['NfoOut']

/** The album.nfo in an album's folder, if there is one. */
export function useAlbumNfo(libraryId: number, albumKey: number) {
  return useQuery({
    queryKey: [...filesKeys.album(libraryId, albumKey), 'nfo'],
    queryFn: () =>
      unwrap(
        api.GET('/api/libraries/{library_id}/files/albums/{album_key}/nfo', {
          params: { path: { library_id: libraryId, album_key: albumKey } },
        }),
      ),
  })
}

/** The artist.nfo above an artist's albums, if there is one. */
export function useArtistNfo(libraryId: number, artistKey: number) {
  return useQuery({
    queryKey: [...filesKeys.all(libraryId), 'artist-nfo', artistKey],
    queryFn: () =>
      unwrap(
        api.GET('/api/libraries/{library_id}/files/artists/{artist_key}/nfo', {
          params: { path: { library_id: libraryId, artist_key: artistKey } },
        }),
      ),
  })
}

// --- artwork in the files -------------------------------------------------------------------

export type AlbumArtwork = Schemas['AlbumArtworkOut']

/** A cover's thumbnail (by its SHA-1). */
export function pictureUrl(libraryId: number, sha1: string) {
  return `/api/libraries/${libraryId}/files/pictures/${sha1}.jpg`
}

export function useAlbumArtwork(libraryId: number, albumKey: number) {
  return useQuery({
    queryKey: [...filesKeys.album(libraryId, albumKey), 'artwork'],
    queryFn: () =>
      unwrap(
        api.GET('/api/libraries/{library_id}/files/albums/{album_key}/artwork', {
          params: { path: { library_id: libraryId, album_key: albumKey } },
        }),
      ),
  })
}

export function useEmbedCover(libraryId: number, albumKey: number) {
  return useQueueTags(libraryId, (body: Schemas['EmbedCoverIn']) =>
    unwrap(
      api.POST('/api/libraries/{library_id}/files/albums/{album_key}/artwork/embed', {
        params: { path: { library_id: libraryId, album_key: albumKey } },
        body,
      }),
    ),
  )
}

export function useSaveFolderCover(libraryId: number, albumKey: number) {
  return useQueueTags(libraryId, (body: Schemas['FolderCoverIn']) =>
    unwrap(
      api.POST('/api/libraries/{library_id}/files/albums/{album_key}/artwork/folder', {
        params: { path: { library_id: libraryId, album_key: albumKey } },
        body,
      }),
    ),
  )
}

export function useArtworkSummary(libraryId: number) {
  return useQuery({
    queryKey: [...filesKeys.all(libraryId), 'artwork-summary'],
    queryFn: () => unwrap(api.GET('/api/libraries/{library_id}/files/artwork/summary', { params: { path: { library_id: libraryId } } })),
  })
}

export function useShrinkCovers(libraryId: number) {
  return useQueueTags(libraryId, (maxPx: number) =>
    unwrap(
      api.POST('/api/libraries/{library_id}/files/artwork/shrink', {
        params: { path: { library_id: libraryId } },
        body: { max_px: maxPx },
      }),
    ),
  )
}

// --- Library → Edit → Tags: albums that need a look, fixed several at a time ---------------------

export type AlbumIssue = 'any' | 'differs' | 'no_mbid' | 'missing' | 'errors' | 'all'
export type AlbumIssues = Schemas['AlbumIssues']
export type MbBest = Schemas['MbBestOut']

/** Albums skipped in a MusicBrainz lookup this recently are left out (when asked). */
export const SKIPPED_DAYS = 90

export function useAlbumIssues(libraryId: number, issue: AlbumIssue, q: string, offset: number, limit = 50, skippedWithin = 0) {
  return useQuery({
    queryKey: [...filesKeys.all(libraryId), 'album-issues', { issue, q, offset, limit, skippedWithin }],
    placeholderData: keepPreviousData,
    queryFn: () =>
      unwrap(
        api.GET('/api/libraries/{library_id}/files/albums', {
          params: { path: { library_id: libraryId }, query: { issue, q: q || undefined, offset, limit, skipped_within: skippedWithin } },
        }),
      ),
  })
}

/** Which songs a lyrics lookup asks LRCLIB about. */
export type LyricsLookupMode = NonNullable<Schemas['LyricsLookupIn']['mode']>

/** Plain calls for the bulk actions, which go through albums one at a time. */
export const bulk = {
  albumIssues: (libraryId: number, issue: AlbumIssue, q: string, offset: number, limit: number, skippedWithin = 0) =>
    unwrap(
      api.GET('/api/libraries/{library_id}/files/albums', {
        params: { path: { library_id: libraryId }, query: { issue, q: q || undefined, offset, limit, skipped_within: skippedWithin } },
      }),
    ),
  /** Remember that these albums were looked up and skipped (now). */
  skipAlbums: (libraryId: number, albumKeys: number[]) =>
    unwrap(
      api.POST('/api/libraries/{library_id}/files/albums/skipped', {
        params: { path: { library_id: libraryId } },
        body: { album_keys: albumKeys },
      }),
    ),
  unskipAlbum: (libraryId: number, albumKey: number) =>
    unwrap(
      api.DELETE('/api/libraries/{library_id}/files/albums/skipped/{album_key}', {
        params: { path: { library_id: libraryId, album_key: albumKey } },
      }),
    ),
  best: (libraryId: number, albumKey: number) =>
    unwrap(
      api.POST('/api/libraries/{library_id}/files/albums/{album_key}/musicbrainz/best', {
        params: { path: { library_id: libraryId, album_key: albumKey } },
      }),
    ),
  applyRelease: (libraryId: number, albumKey: number, releaseId: string) =>
    unwrap(
      api.POST('/api/libraries/{library_id}/files/albums/{album_key}/musicbrainz', {
        params: { path: { library_id: libraryId, album_key: albumKey } },
        body: { release_id: releaseId },
      }),
    ),
  planRenames: (libraryId: number, albumKey: number, template: string) =>
    unwrap(
      api.POST('/api/libraries/{library_id}/files/renames', {
        params: { path: { library_id: libraryId } },
        body: { scope: 'album', key: albumKey, template },
      }),
    ),
  renamePlan: (libraryId: number, jobId: number) =>
    unwrap(
      api.GET('/api/libraries/{library_id}/files/renames/{job_id}', {
        params: { path: { library_id: libraryId, job_id: jobId } },
      }),
    ),
  applyRenames: (libraryId: number, jobId: number) =>
    unwrap(
      api.POST('/api/libraries/{library_id}/files/renames/{job_id}/apply', {
        params: { path: { library_id: libraryId, job_id: jobId } },
      }),
    ),
  /** `write`: write lyrics as they're found (to these places), instead of after the lookup. */
  lookUpLyrics: (
    libraryId: number,
    albums: number[],
    mode: LyricsLookupMode,
    write: (LyricsDestinations & { overwrite: boolean }) | null = null,
  ) =>
    unwrap(
      api.POST('/api/libraries/{library_id}/files/lyrics', {
        params: { path: { library_id: libraryId } },
        body: { albums, mode, again: mode === 'all', write },
      }),
    ),
  /** Stop a lyrics lookup (keeping what it found), or cancel it (throwing that away, and with
   * `undo` taking out what it wrote). */
  stopLyrics: (libraryId: number, jobId: number, cancel: boolean, undo: boolean) =>
    unwrap(
      api.POST('/api/libraries/{library_id}/files/lyrics/{job_id}/stop', {
        params: { path: { library_id: libraryId, job_id: jobId } },
        body: { cancel, undo },
      }),
    ),
  findDuplicates: (libraryId: number) =>
    unwrap(api.POST('/api/libraries/{library_id}/files/duplicates', { params: { path: { library_id: libraryId } } })),
  removeDuplicates: (libraryId: number, jobId: number, remove: number[]) =>
    unwrap(
      api.POST('/api/libraries/{library_id}/files/duplicates/{job_id}/apply', {
        params: { path: { library_id: libraryId, job_id: jobId } },
        body: { remove },
      }),
    ),
  writeLyrics: (libraryId: number, jobId: number, to: LyricsDestinations, overwrite: boolean) =>
    unwrap(
      api.POST('/api/libraries/{library_id}/files/lyrics/{job_id}/apply', {
        params: { path: { library_id: libraryId, job_id: jobId } },
        body: { ...to, overwrite },
      }),
    ),
}

/** Where lyrics are written: next to each song (.lrc / .txt, and/or a Lyricsfile), and/or
 * in its tags. */
export type LyricsDestinations = { sidecar: boolean; lyricsfile: boolean; embedded: boolean }

/** A lyrics lookup: found so far, and what writing would change (polled while it runs). */
export function useLyricsPlan(libraryId: number, jobId: number | null, to: LyricsDestinations, overwrite: boolean) {
  return useQuery({
    queryKey: [...filesKeys.all(libraryId), 'lyrics', jobId, to, overwrite],
    enabled: jobId !== null,
    queryFn: () =>
      unwrap(
        api.GET('/api/libraries/{library_id}/files/lyrics/{job_id}', {
          params: { path: { library_id: libraryId, job_id: jobId! }, query: { ...to, overwrite } },
        }),
      ),
    refetchInterval: (query) => {
      const status = query.state.data?.job.status
      return status === 'queued' || status === 'running' ? 1500 : false
    },
    placeholderData: keepPreviousData,
  })
}

/** After bulk writes: the lists, album pages and history show what changed. */
export function useRefreshFiles(libraryId: number) {
  const qc = useQueryClient()
  return () => qc.invalidateQueries({ queryKey: filesKeys.all(libraryId) })
}

export type Duplicates = Schemas['DuplicatesOut']

/** The last duplicates check (polled while it runs). */
export function useDuplicates(libraryId: number) {
  return useQuery({
    queryKey: [...filesKeys.all(libraryId), 'duplicates'],
    queryFn: () => unwrap(api.GET('/api/libraries/{library_id}/files/duplicates/latest', { params: { path: { library_id: libraryId } } })),
    refetchInterval: (query) => {
      const status = query.state.data?.job.status
      return status === 'queued' || status === 'running' ? 1500 : false
    },
  })
}

/** Albums that don't sound as good as their format says, by Humpback's own analysis. */
export function useSoundQuality(libraryId: number) {
  return useQuery({
    queryKey: [...filesKeys.all(libraryId), 'sound-quality'],
    queryFn: () => unwrap(api.GET('/api/libraries/{library_id}/files/sound-quality', { params: { path: { library_id: libraryId } } })),
  })
}

/** How many of the music folder's songs have which kind of lyrics. */
export function useLyricsCoverage(libraryId: number) {
  return useQuery({
    queryKey: [...filesKeys.all(libraryId), 'lyrics', 'coverage'],
    queryFn: () => unwrap(api.GET('/api/libraries/{library_id}/files/lyrics/coverage', { params: { path: { library_id: libraryId } } })),
  })
}

/** The last lyrics lookup for the whole library (to come back to its results), or of any
 * kind (`any`: the bell, which polls it: often while it runs, else every minute). */
export function useLatestLyricsLookup(libraryId: number, scope: 'library' | 'any' = 'library', enabled = true) {
  return useQuery({
    queryKey: [...filesKeys.all(libraryId), 'lyrics', 'latest', scope],
    enabled,
    queryFn: () =>
      unwrap(
        api.GET('/api/libraries/{library_id}/files/lyrics/latest', {
          params: { path: { library_id: libraryId }, query: { scope } },
        }),
      ),
    refetchInterval:
      scope === 'any'
        ? (query) => {
            const status = query.state.data?.status
            return status === 'queued' || status === 'running' ? 5000 : 60_000
          }
        : false,
  })
}

export type TagWriting = Schemas['TagWritingOut']
export type TagWritingChange = Schemas['TagWritingIn']

const writingKey = (libraryId: number) => [...filesKeys.all(libraryId), 'writing'] as const

/** When what the library knows is written into the files by itself, and which fields. */
export function useTagWriting(libraryId: number | undefined) {
  return useQuery({
    queryKey: writingKey(libraryId ?? 0),
    enabled: libraryId !== undefined,
    queryFn: () => unwrap(api.GET('/api/libraries/{library_id}/files/writing', { params: { path: { library_id: libraryId! } } })),
  })
}

export function useSetTagWriting(libraryId: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: TagWritingChange) =>
      unwrap(api.PUT('/api/libraries/{library_id}/files/writing', { params: { path: { library_id: libraryId } }, body })),
    onSuccess: (data) => qc.setQueryData(writingKey(libraryId), data),
  })
}

/** Write it now: the worker works it out, and it's in the history as one edit. */
export function useWriteNow(libraryId: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () => unwrap(api.POST('/api/libraries/{library_id}/files/writing/now', { params: { path: { library_id: libraryId } } })),
    onSuccess: () => {
      // (The edit shows up in the history once the worker has made it.)
      for (const wait of [3000, 10000, 30000]) setTimeout(() => void qc.invalidateQueries({ queryKey: filesKeys.all(libraryId) }), wait)
    },
  })
}
