/** Play mode's home: the standard set of widgets, for those who haven't changed theirs. */
export const STANDARD = ['played', 'radios', 'repeat', 'artists', 'rediscover', 'added']

/** The widgets shown, in order: the person's own, or the standard set (unknown and repeated
 * ones left out). */
export function shownWidgets(saved: string[] | null | undefined, known: string[]): string[] {
  return (saved ?? STANDARD).filter((id, i, all) => known.includes(id) && all.indexOf(id) === i)
}
