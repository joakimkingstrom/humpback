import { useMutation } from '@tanstack/react-query'
import type { HeaderChoice, LogoAdjust } from './artistLogos'
import type { RoundPick, SourceSpec, Transform } from './artwork'
import { api, unwrap } from './client'

/** A round picture's colours, as a header logo's adjustments. */
export const adjustOf = (t: Transform): LogoAdjust => ({
  contrast: t.contrast ?? 1,
  invert: t.invert ?? false,
  greyscale: t.greyscale ?? false,
  white: t.white ?? false,
  tint: t.tint ?? null,
})

const isFile = (choice: HeaderChoice | undefined): choice is File => choice instanceof File

/** The header's logo as a source for the artist's round picture, and how it's adjusted: what's
 * chosen in the editor and not saved yet (`logo`), else the one the header has (its own
 * adjustments come with it: `adjust` null means as they were saved). */
export function useHeaderLogoAsSource(libraryId: number, artist: number) {
  return useMutation({
    mutationFn: async ({
      logo,
      upload,
    }: {
      logo: HeaderChoice | undefined
      upload: (file: File) => Promise<string>
    }): Promise<{ source: SourceSpec; file?: File; adjust: LogoAdjust | null }> => {
      if (isFile(logo)) return { source: { kind: 'upload', upload_id: await upload(logo) }, file: logo, adjust: null }
      if (logo && typeof logo === 'object') {
        if ('text' in logo) return { source: { kind: 'text', text: logo.text }, adjust: null }
        if ('token' in logo) return { source: { kind: 'candidate', token: logo.token }, adjust: null }
      }
      const given = await unwrap(
        api.POST('/api/libraries/{library_id}/library/artists/{item_key}/fanart/logo/source', {
          params: { path: { library_id: libraryId, item_key: artist } },
          body: typeof logo === 'string' ? { id: logo } : logo ? { version: logo.version } : {},
        }),
      )
      return { source: given.source, adjust: given.adjust }
    },
  })
}

/** The logo the artist's round picture is made from, for the header, and its colours: what's
 * chosen in the editor and not saved yet (`pick`, with `transform`), else the one it has. */
export function useRoundLogoForHeader(libraryId: number, artist: number) {
  return useMutation({
    mutationFn: async ({
      pick,
      transform,
    }: {
      pick: RoundPick | undefined
      transform: Transform
    }): Promise<{ logo: HeaderChoice; adjust: LogoAdjust }> => {
      if (pick && 'source' in pick && pick.source.kind !== 'current') {
        const { source, id, file } = pick
        const adjust = adjustOf(transform)
        if (id) return { logo: id, adjust }
        if (file) return { logo: file, adjust }
        if (source.text) return { logo: { text: source.text }, adjust }
        if (source.token) return { logo: { token: source.token, thumb: '' }, adjust }
      }
      const version = pick && 'version' in pick ? pick.version : undefined
      const path = { library_id: libraryId, item_key: artist }
      const made = await unwrap(
        api.GET('/api/libraries/{library_id}/artwork/artists/{item_key}/source', { params: { path, query: { version } } }),
      )
      const adjust = adjustOf(made.transform)
      if (made.id) return { logo: made.id, adjust }
      if (made.text) return { logo: { text: made.text }, adjust }
      if (made.token) return { logo: { token: made.token, thumb: '' }, adjust }
      const got = await fetch(
        `/api/libraries/${libraryId}/artwork/artists/${artist}/original${version === undefined ? '' : `?version=${version}`}`,
      )
      if (!got.ok) throw new Error('The logo wasn’t loaded. Try again.')
      return { logo: new File([await got.blob()], 'The artist logo', { type: 'image/png' }), adjust }
    },
  })
}
