/**
 * Where an artist's or an album's page steps to: the previous and next artist (by name), or
 * the artist's previous and next release. Set by the page while it's open (whether or not
 * its arrows fit beside it), and read by the keyboard shortcuts.
 */
export type PageSteps = { previous: string | null; next: string | null }

let steps: PageSteps | null = null

export function setPageSteps(next: PageSteps | null): void {
  steps = next
}

/** Where the page's previous or next step goes; null on other pages, or at either end. */
export function pageStep(side: 'previous' | 'next'): string | null {
  return steps?.[side] ?? null
}
