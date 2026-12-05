/** Play mode's home: the standard set of widgets, for those who haven't changed theirs (the two
 * half-width track lists side by side). */
export const STANDARD = ['played', 'mixes', 'radios', 'repeat', 'rediscover', 'artists', 'added']

/** Widgets split since: one saved is shown as the ones it became, in its place. ("today",
 * Today in music, became four on 5 Dec.) */
const SPLIT: Record<string, string[]> = { today: ['todayreleases', 'todaypeople', 'todaynumberones', 'todaymore'] }

/** The widgets shown, in order: the person's own, or the standard set (unknown and repeated
 * ones left out). */
export function shownWidgets(saved: string[] | null | undefined, known: string[]): string[] {
  return (saved ?? STANDARD).flatMap((id) => SPLIT[id] ?? [id]).filter((id, i, all) => known.includes(id) && all.indexOf(id) === i)
}
