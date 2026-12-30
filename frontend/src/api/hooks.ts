import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ApiError, api, postRaw, unwrap, type Schemas } from './client'

export const keys = {
  me: ['me'] as const,
  health: ['health'] as const,
  servers: ['servers'] as const,
  available: ['servers', 'available'] as const,
  sections: (id: number) => ['servers', id, 'sections'] as const,
  adminUsers: ['admin', 'users'] as const,
  librarySettings: ['admin', 'library'] as const,
  ownLibrary: ['own-library'] as const,
  lastImport: ['own-library', 'import'] as const,
}

/** The signed-in user, or null when signed out. */
export function useMe() {
  return useQuery({
    queryKey: keys.me,
    queryFn: async () => {
      try {
        return await unwrap(api.GET('/api/auth/me'))
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) return null
        throw e
      }
    },
    staleTime: 5 * 60_000,
  })
}

export function useLogout() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () => unwrap(api.POST('/api/auth/logout')),
    onSuccess: () => {
      qc.clear()
      qc.setQueryData(keys.me, null)
    },
  })
}

export function useHealth() {
  return useQuery({
    queryKey: keys.health,
    queryFn: () => unwrap(api.GET('/api/health')),
    refetchInterval: 60_000,
  })
}

/** Whether the server runs in dev mode (MODE=dev): settings still being tried out are shown and
 * used (see private/dev-mode.md). Asked once; off when it can't be told. */
export function useDevMode(): boolean {
  const { data } = useQuery({
    queryKey: ['dev-mode'],
    queryFn: async () => {
      const r = await fetch(new Request(new URL('/api/dev', window.location.origin), { credentials: 'same-origin' }))
      return r.ok && ((await r.json()) as { dev?: unknown }).dev === true
    },
    staleTime: Infinity,
    retry: false,
  })
  return data === true
}

export function useLibraries() {
  return useQuery({
    queryKey: keys.servers,
    queryFn: () => unwrap(api.GET('/api/libraries')),
  })
}

/** Everything (your music and the libraries shared with you, as one) or only your own. All
 * that's been asked of the library is asked again: it's another library now. */
export function useShowShared(libraryId: number) {
  const qc = useQueryClient()
  return useMutation({
    // (shown: everything, or with friend that friend's library on its own; not: only mine.)
    mutationFn: (view: { shown: boolean; friend?: number }) =>
      unwrap(api.PUT('/api/libraries/{library_id}/shared', { params: { path: { library_id: libraryId } }, body: view })),
    onSuccess: () => qc.invalidateQueries(),
  })
}

const writing = (d?: Schemas['OwnLibraryOut']) =>
  Boolean((d?.artist_jpg?.requested_at && !d.artist_jpg.at) || (d?.cover_jpg?.requested_at && !d.cover_jpg.at))
const reading = (data: Schemas['OwnLibraryOut'] | undefined) => data?.scan_status === 'queued' || data?.scan_status === 'running'

/** The library of Humpback's own (admins): its folder, how much it holds, how its last
 * scan went. Asked often while the folder's being read; once that's done, the servers and
 * everything of the library's are asked again. */
export function useOwnLibrary(enabled: boolean) {
  const qc = useQueryClient()
  return useQuery({
    queryKey: keys.ownLibrary,
    enabled,
    queryFn: async () => {
      const data = await unwrap(api.GET('/api/own-library'))
      if (reading(qc.getQueryData<Schemas['OwnLibraryOut']>(keys.ownLibrary)) && !reading(data)) {
        void qc.invalidateQueries({ queryKey: keys.servers })
        void qc.invalidateQueries({ queryKey: ['library'] })
      }
      return data
    },
    refetchInterval: (query) => (reading(query.state.data) || writing(query.state.data) ? 3000 : false),
  })
}

/** Write every artist's current picture as artist.jpg in their folder (the worker does it). */
export function useWriteArtistPictures() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () => unwrap(api.POST('/api/own-library/artist-pictures')),
    onSuccess: (data) => qc.setQueryData(keys.ownLibrary, data),
  })
}

/** Write every cover chosen here as cover.jpg in its album's folder (the worker does it). */
export function useWriteAlbumCovers() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () => unwrap(api.POST('/api/own-library/album-covers')),
    onSuccess: (data) => qc.setQueryData(keys.ownLibrary, data),
  })
}

/** Set the library up for a folder or choose the size its covers are kept at (and read the
 * folder), or with nothing: read the folder again. */
export function useReadOwnLibrary() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (to: Schemas['OwnLibraryIn'] | null) =>
      unwrap(to === null ? api.POST('/api/own-library/scan') : api.PUT('/api/own-library', { body: to })),
    onSuccess: (data) => {
      qc.setQueryData(keys.ownLibrary, data)
      void qc.invalidateQueries({ queryKey: keys.servers })
    },
  })
}

/** The library's own settings (the covers' size, which artist's picture comes first),
 * changed without pointing it anywhere: a scan under way applies them, else one starts. */
export function useSetOwnSettings() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: Schemas['OwnSettingsIn']) => unwrap(api.PUT('/api/own-library/settings', { body })),
    onSuccess: (data) => qc.setQueryData(keys.ownLibrary, data),
  })
}

/** Where this server is, for plays at home on the listens map (admins). */
export function useHomeAddress() {
  return useQuery({
    queryKey: ['own-library', 'home-address'],
    queryFn: () => unwrap(api.GET('/api/own-library/home-address')),
  })
}

/** Set the address by hand, or (null) go back to looking it up. */
export function useSetHomeAddress() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (address: string | null) => unwrap(api.PUT('/api/own-library/home-address', { body: { address } })),
    onSuccess: (data) => qc.setQueryData(['own-library', 'home-address'], data),
  })
}

/** How an artist's header picture and logo are picked where nobody here chose them. */
export function useSetPicturePick() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: Partial<Schemas['PicturePickIn']>) =>
      unwrap(api.PUT('/api/own-library/picture-pick', { body: { again: false, ...body } })),
    onSuccess: (data) => {
      qc.setQueryData(keys.ownLibrary, data)
      // (Headers open in the editor say how they're picked.)
      void qc.invalidateQueries({ queryKey: ['artist-header'] })
    },
  })
}

/** Add a music folder to the library ({path}), take one out ({remove}), read one again
 * ({scan}), say whether its files may be changed ({allow, on}), whether what arrives in it is tagged
 * by itself ({arrivals, on}), whether it's re-scanned on the
 * schedule ({auto, on}) or has quick scans ({quick, on}), name it ({rename, name}), put it first ({first}), say whether the actions on import run for it ({actions, on}), or how often that scan runs ({every}: hours). */
export function useMusicFolder() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (
      to:
        | { path: string }
        | { remove: number }
        | { scan: number }
        | { allow: number; on: boolean }
        | { arrivals: number; on: boolean }
        | { auto: number; on: boolean }
        | { quick: number; on: boolean }
        | { actions: number; on: boolean }
        | { rename: number; name: string }
        | { first: number }
        | { every: 24 | 168 | 720 },
    ) =>
      unwrap(
        'path' in to
          ? api.POST('/api/own-library/folders', { body: { path: to.path } })
          : 'every' in to
            ? api.PUT('/api/own-library/schedule', { body: { scan_every: to.every } })
            : 'rename' in to
              ? api.PUT('/api/own-library/folders/{folder_id}', { params: { path: { folder_id: to.rename } }, body: { name: to.name } })
              : 'first' in to
                ? api.PUT('/api/own-library/folders/{folder_id}', { params: { path: { folder_id: to.first } }, body: { first: true } })
                : 'actions' in to
                  ? api.PUT('/api/own-library/folders/{folder_id}', {
                      params: { path: { folder_id: to.actions } },
                      body: { new_music: to.on },
                    })
                  : 'auto' in to
                    ? api.PUT('/api/own-library/folders/{folder_id}', {
                        params: { path: { folder_id: to.auto } },
                        body: { scan_auto: to.on },
                      })
                    : 'quick' in to
                      ? api.PUT('/api/own-library/folders/{folder_id}', {
                          params: { path: { folder_id: to.quick } },
                          body: { quick_auto: to.on },
                        })
                      : 'allow' in to
                        ? api.PUT('/api/own-library/folders/{folder_id}', {
                            params: { path: { folder_id: to.allow } },
                            body: { tag_editing: to.on },
                          })
                        : 'arrivals' in to
                          ? api.PUT('/api/own-library/folders/{folder_id}', {
                              params: { path: { folder_id: to.arrivals } },
                              body: { tag_arrivals: to.on },
                            })
                          : 'remove' in to
                            ? api.DELETE('/api/own-library/folders/{folder_id}', { params: { path: { folder_id: to.remove } } })
                            : api.POST('/api/own-library/folders/{folder_id}/scan', { params: { path: { folder_id: to.scan } } }),
      ),
    onSuccess: (data) => {
      qc.setQueryData(keys.ownLibrary, data)
      void qc.invalidateQueries({ queryKey: keys.servers })
    },
  })
}

export type ImportPart = NonNullable<Schemas['OwnImportIn']['parts']>[number]

/** Bring things over from a Plex server's library to the own one: the parts chosen (ratings,
 * play counts, playlists, artists' pictures and the rest). */
export function useImportFromPlex() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ libraryId, parts }: { libraryId: number; parts: ImportPart[] }) =>
      unwrap(api.POST('/api/own-library/import/{library_id}', { params: { path: { library_id: libraryId } }, body: { parts } })),
    onSuccess: () => qc.invalidateQueries(),
  })
}

/** Bring over your own ratings and play counts from a Plex server you've connected (anyone
 * can, for themselves: the whole import is the admin's). */
export function useImportMineFromPlex() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (libraryId: number) =>
      unwrap(api.POST('/api/own-library/import/{library_id}/mine', { params: { path: { library_id: libraryId } } })),
    onSuccess: () => qc.invalidateQueries(),
  })
}

/** The Plex library's tracks that are no track here (so nothing of theirs came over), a page
 * at a time; asked only once someone wants to see them. */
export function useUnpairedFromPlex(libraryId: number, limit: number, enabled: boolean) {
  return useQuery({
    queryKey: ['unpaired-from-plex', libraryId, limit],
    enabled,
    placeholderData: (before) => before,
    queryFn: () =>
      unwrap(api.GET('/api/own-library/import/{library_id}/unpaired', { params: { path: { library_id: libraryId }, query: { limit } } })),
  })
}

/** The last time things were brought over from Plex (null: never); asked again every few
 * seconds while the artists' pictures are still being fetched. */
export function useLastImport(enabled = true) {
  return useQuery({
    queryKey: keys.lastImport,
    enabled,
    queryFn: () => unwrap(api.GET('/api/own-library/import')),
    refetchInterval: (query) => (query.state.data && !query.state.data.pictures_done ? 4000 : false),
  })
}

export function useAvailableServers() {
  return useQuery({
    queryKey: keys.available,
    queryFn: () => unwrap(api.GET('/api/libraries/available')),
  })
}

export function useConnectServer() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (machineIdentifier: string) =>
      unwrap(
        api.POST('/api/libraries', {
          body: { machine_identifier: machineIdentifier },
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.servers }),
  })
}

export function useDisconnectServer() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (id: number) =>
      unwrap(
        api.DELETE('/api/libraries/{library_id}', {
          params: { path: { library_id: id } },
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.servers }),
  })
}

export function useSections(libraryId: number) {
  return useQuery({
    queryKey: keys.sections(libraryId),
    queryFn: () =>
      unwrap(
        api.GET('/api/libraries/{library_id}/sections', {
          params: { path: { library_id: libraryId } },
        }),
      ),
  })
}

export function useSelectSections(libraryId: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (sectionKeys: string[]) =>
      unwrap(
        api.PUT('/api/libraries/{library_id}/sections', {
          params: { path: { library_id: libraryId } },
          body: { keys: sectionKeys },
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.servers }),
  })
}

// --- admin -------------------------------------------------------------------------

export function useAdminUsers() {
  return useQuery({
    queryKey: keys.adminUsers,
    queryFn: () => unwrap(api.GET('/api/admin/users')),
  })
}

export function useUpdateUser() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ id, isAdmin }: { id: number; isAdmin: boolean }) =>
      unwrap(
        api.PUT('/api/admin/users/{user_id}', {
          params: { path: { user_id: id } },
          body: { is_admin: isAdmin },
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.adminUsers }),
  })
}

export function useRemoveUser() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (id: number) =>
      unwrap(
        api.DELETE('/api/admin/users/{user_id}', {
          params: { path: { user_id: id } },
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: keys.adminUsers }),
  })
}

// --- library settings (admin) ----------------------------------------------------------

export function useLibrarySettings() {
  return useQuery({
    queryKey: keys.librarySettings,
    queryFn: () => unwrap(api.GET('/api/admin/library')),
  })
}

export function useUpdateLibrarySettings() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: Schemas['LibrarySettings']) => unwrap(api.PUT('/api/admin/library', { body })),
    onSuccess: (data) => {
      qc.setQueryData(keys.librarySettings, data)
      // Sync status shows the schedule; library pages show popularity.
      void qc.invalidateQueries({ queryKey: ['servers'] })
    },
  })
}

export function usePopularityPreview(libraryId: number | null, artistTopN: number) {
  return useQuery({
    queryKey: [...keys.librarySettings, 'preview', libraryId, artistTopN],
    enabled: libraryId !== null && artistTopN >= 1 && artistTopN <= 50,
    queryFn: () =>
      unwrap(
        api.GET('/api/admin/library/preview', {
          params: {
            query: {
              library_id: libraryId!,
              artist_top_n: artistTopN,
              limit: 15,
            },
          },
        }),
      ),
    placeholderData: (previous) => previous,
  })
}

const DEFAULT_PREFERENCES: Schemas['Preferences'] = {
  accent: null,
  skip_threshold: 80,
  phone_start: 'rate',
  fonts: { heading: null, display: null, text: null },
  theme: null,
  backdrop_moves: false,
  style: null,
  achievements: true,
  lyrics_icons: false,
  track_previews: false,
  ignore_articles: false,
  search_shared: false,
  instance_notifications: true,
  server_stats_count: true,
  cover_source: 'deezer',
  cover_tabs: [],
  cover_plugin_default: null,
  cover_plugin_tabs: [],
  square_covers: false,
  cover_colours: false,
}

export type PlayerSettings = Schemas['PlayerSettings']
export const DEFAULT_PLAYER: PlayerSettings = {
  tap: 'one',
  hold: 'next',
  hold_ms: 1000,
  hold_swap: false,
  mini_size: 'm',
  cover_side: 'left',
  track_list: 'flip',
  sidebar: true,
  artist_hero: 'standard',
  artist_logo: 'standard',
  hide_artist_picture: false,
  autoplay: true,
  history: true,
  autoplay_albums: 'next',
  autoplay_recent: false,
  sound_curve: false,
  whose_names: true,
  whose_colours: {},
  moar_mode: 'artist',
  moar_pick: 0.5,
  bridge_min: 0,
  bridge_max: 5,
  quality: 'original',
  quality_mobile: 'original',
  tracks_ahead: 1,
  tracks_ahead_mobile: 1,
  speed_limit_mbps: 0,
  loudness: false,
  preamp_db: 0,
  limiter: true,
  dsd_gain_db: 0,
  headroom_db: 0,
  downmix: false,
  fades: true,
  fade_seconds: 15,
  fade_end_db: -20,
  fade_start_db: -16,
  fade_silent_intro: false,
  sound_level_panel: false,
  skip_fade: false,
  hold_fade: true,
  skip_fade_seconds: 3,
  skip_talk: false,
}

/** The player's settings (Settings → Play), with their defaults. */
export function usePlayerSettings(): PlayerSettings {
  return { ...DEFAULT_PLAYER, ...useMe().data?.preferences?.player }
}

/** Whether the person wants the lyrics icons on song and album rows (their profile). */
export function useLyricsIcons(): boolean {
  return useMe().data?.preferences?.lyrics_icons === true
}

/** Whether the person wants a preview button on each song row (their profile). */
export function useTrackPreviews(): boolean {
  return useMe().data?.preferences?.track_previews === true
}

/** Change some preferences (the rest stay as saved). */
/** Upload a profile picture (a file) or take it away (null). */
export function useSetPicture() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (file: File | null) =>
      file === null
        ? unwrap(api.DELETE('/api/auth/me/picture'))
        : postRaw<Schemas['UserOut']>('/api/auth/me/picture', file, 'application/octet-stream'),
    onSuccess: (me) => {
      qc.setQueryData(keys.me, me)
      qc.invalidateQueries({ queryKey: ['me', 'profile'] })
    },
  })
}

export function useSetPreferences() {
  const qc = useQueryClient()
  const merged = (patch: Partial<Schemas['Preferences']>): Schemas['Preferences'] => ({
    ...DEFAULT_PREFERENCES,
    ...qc.getQueryData<Schemas['UserOut'] | null>(keys.me)?.preferences,
    ...patch,
  })
  return useMutation({
    mutationFn: (patch: Partial<Schemas['Preferences']>) => unwrap(api.PUT('/api/auth/me/preferences', { body: merged(patch) })),
    onMutate: (patch) => {
      // Show the change straight away; the server's answer replaces it.
      const previous = qc.getQueryData<Schemas['UserOut'] | null>(keys.me)
      if (previous) qc.setQueryData(keys.me, { ...previous, preferences: merged(patch) })
      return { previous }
    },
    onError: (_e, _body, context) => {
      if (context?.previous) qc.setQueryData(keys.me, context.previous)
    },
    onSuccess: (data) => qc.setQueryData(keys.me, data),
  })
}

export type ConnectionStatus = Schemas['ConnectionStatus']

/** Every connection's state, the user's own first (the Home page's Status card). */
export function useConnections() {
  return useQuery({
    queryKey: ['status', 'connections'],
    queryFn: () => unwrap(api.GET('/api/status/connections')),
    refetchInterval: 5 * 60_000,
  })
}
