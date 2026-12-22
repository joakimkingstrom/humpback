import type { Command, NowPlaying } from './bridge'

/**
 * Ratings as the person rates (You → Profile → Ratings, told by Play): five stars with halves,
 * five whole stars, or likes and dislikes. Kept 0 to 10 whichever it is: a like as three, four
 * or five stars (their choice), a dislike as one star. An older Play doesn't say: whole stars,
 * as the app always had them.
 */
export type Scale = { scale: 'half' | 'whole' | 'thumbs'; like: number }

export const DISLIKE = 2
const WHOLE: Scale = { scale: 'whole', like: 6 }

/** How the person playing rates (whole stars when Play doesn't say). */
export function scaleOf(now: NowPlaying | null): Scale {
  if (!now?.scale) return WHOLE
  return { scale: now.scale, like: now.like ?? 6 }
}

/** "★★★½" for a rating of 7 (0 to 10), or null for none. */
export function starsFor(rating: number | null): string | null {
  if (!rating) return null
  return '★'.repeat(Math.floor(rating / 2)) + (rating % 2 ? '½' : '')
}

/** A rating read as a like: over two and a half stars. */
export const liked = (rating: number) => rating > 5

/** A rating in words, as the person rates: "★★★½", or "liked" and "disliked". */
export function ratingWords(rating: number | null, { scale }: Scale): string | null {
  if (!rating) return null
  if (scale === 'thumbs') return liked(rating) ? 'liked' : 'disliked'
  return starsFor(rating)
}

/** What the tray and the Playback menu offer: halves, whole stars, or Dislike and Like. */
export function choices({ scale, like }: Scale): { rating: number; label: string }[] {
  if (scale === 'thumbs') {
    return [
      { rating: DISLIKE, label: 'Dislike' },
      { rating: like, label: 'Like' },
    ]
  }
  const ratings = scale === 'half' ? [1, 2, 3, 4, 5, 6, 7, 8, 9, 10] : [2, 4, 6, 8, 10]
  return ratings.map((rating) => ({ rating, label: starsFor(rating) ?? '' }))
}

/** Whether a choice is the rating the track has (with likes, which side it's on). */
export function isCurrent(choice: number, current: number | null, { scale }: Scale): boolean {
  if (!current) return false
  return scale === 'thumbs' ? liked(choice) === liked(current) : choice === current
}

/** What a rating shortcut (1 to 5) gives: its stars; with likes, 1 dislikes and 2 likes (the
 * rest give nothing: null). */
export function shortcutRating(stars: number, { scale, like }: Scale): number | null {
  if (scale !== 'thumbs') return stars * 2
  return stars === 1 ? DISLIKE : stars === 2 ? like : null
}

/** The command for a rating: the rating itself, and its whole stars for an older Play. */
export function rateCommand(rating: number, id?: number): Command {
  const stars = Math.min(5, Math.max(1, Math.ceil(rating / 2))) as 1 | 2 | 3 | 4 | 5
  return { kind: 'rate', stars, rating, ...(id === undefined ? {} : { id }) }
}
