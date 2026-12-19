import { useQuery } from '@tanstack/react-query'
import { api, unwrap, type Schemas } from './client'

/** The info panel (Info… in a track's or an album's menu): what an album's files say, the
 * credits MusicBrainz has, and its Tags tab's comparison with MusicBrainz. */

export type LinerNotes = Schemas['LinerNotesOut']
export type LinerTrack = Schemas['LinerTrackOut']
export type LinerFile = Schemas['LinerFileOut']
export type Credit = Schemas['CreditOut']
export type MbCredits = Schemas['MbCreditsOut']
export type MbTrackCredits = Schemas['MbTrackCreditsOut']
export type MbCompare = Schemas['MbCompareOut']
export type MbCompareFile = Schemas['MbCompareFileOut']

const infoKey = (libraryId: number, albumKey: number) => ['servers', libraryId, 'files', 'info', albumKey] as const

/** What the album's files say: each track's credits and file, the release, its sound. */
export function useLinerNotes(libraryId: number, albumKey: number) {
  return useQuery({
    queryKey: [...infoKey(libraryId, albumKey), 'liner'],
    queryFn: () =>
      unwrap(
        api.GET('/api/libraries/{library_id}/library/albums/{item_key}/liner-notes', {
          params: { path: { library_id: libraryId, item_key: albumKey } },
        }),
      ),
    staleTime: 60_000,
  })
}

/** MusicBrainz's credits for the release the album's files name (asked of MusicBrainz:
 * slower, so the panel shows the rest first). */
export function useMbCredits(libraryId: number, albumKey: number) {
  return useQuery({
    queryKey: [...infoKey(libraryId, albumKey), 'credits'],
    queryFn: () =>
      unwrap(
        api.GET('/api/libraries/{library_id}/library/albums/{item_key}/credits', {
          params: { path: { library_id: libraryId, item_key: albumKey } },
        }),
      ),
    staleTime: 60 * 60_000,
    retry: false,
  })
}

/** Every tag MusicBrainz has for the album's files, compared with theirs (asked once the
 * owner checks; `releaseId`: a release they picked, else the likeliest). */
export function useMbCompare(libraryId: number, albumKey: number, ask: { releaseId: string | null } | null) {
  return useQuery({
    queryKey: [...infoKey(libraryId, albumKey), 'compare', ask?.releaseId ?? null],
    enabled: ask !== null,
    queryFn: () =>
      unwrap(
        api.POST('/api/libraries/{library_id}/files/albums/{album_key}/musicbrainz/compare', {
          params: { path: { library_id: libraryId, album_key: albumKey } },
          body: { release_id: ask?.releaseId ?? null },
        }),
      ),
    staleTime: Infinity,
    gcTime: 5 * 60_000,
    retry: false,
  })
}
