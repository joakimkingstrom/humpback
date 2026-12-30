import type { components } from './api/schema'

export type About = components['schemas']['AboutTextOut']

/** The text shown for an artist or album: its own, else what a source has written. */
export function aboutText(item: { summary: string | null; about?: About | null }): string | null {
  return item.summary || item.about?.text || null
}

/** When a band formed: the year the first of its members joined (MusicBrainz). */
export function formedIn(band: { begin: string | null }[]): number | undefined {
  return band
    .map((m) => Number(m.begin?.slice(0, 4)))
    .filter((y) => y > 0)
    .sort((x, y) => x - y)[0]
}
