import type { components } from './api/schema'

export type About = components['schemas']['AboutTextOut']

/** The text shown for an artist or album: its own, else what a source has written. */
export function aboutText(item: { summary: string | null; about?: About | null }): string | null {
  return item.summary || item.about?.text || null
}
