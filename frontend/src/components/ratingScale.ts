import { createContext, useContext } from 'react'
import { starsText } from '../swipe'

/**
 * How the person rates (You → Profile → Ratings): five stars with halves, five whole stars, or
 * likes and dislikes. Ratings are kept 0-10 whichever it is: a like saves three, four, or five
 * stars (the person's choice), a dislike one star. Read back, over 5 is a like, and 5 or under
 * a dislike. (The server's side: humpback.ratings.scale; the provider: RatingScale.tsx.)
 */
export type RatingScale = { scale: 'half' | 'whole' | 'thumbs'; like: 6 | 8 | 10 }

export const DISLIKE = 2
export const STARS: RatingScale = { scale: 'half', like: 6 }
export const ScaleContext = createContext<RatingScale>(STARS)

export function useRatingScale() {
  return useContext(ScaleContext)
}

/** A rating read as likes and dislikes: over two and a half stars is a like. */
export function liked(rating: number) {
  return rating > 5
}

/** A rating from a gesture (a swipe, a click on a cover: in half stars) as the person rates:
 * whole stars rounded, likes and dislikes by which side of the middle. */
export function fitted(rating: number, { scale, like }: RatingScale): number {
  if (scale === 'thumbs') return liked(rating) ? like : DISLIKE
  if (scale === 'whole') return Math.max(2, Math.round(rating / 2) * 2)
  return rating
}

/** "3½ ★", or "Liked" for someone who rates with likes. */
export function ratingText(rating: number, { scale }: RatingScale): string {
  if (scale === 'thumbs') return liked(rating) ? 'Liked' : 'Disliked'
  return `${starsText(rating)} ★`
}

/** How strong an empty star is: seen, but not taken for a filled one. */
export const EMPTY_STAR = 0.38
