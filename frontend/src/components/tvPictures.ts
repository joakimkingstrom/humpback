import { createContext } from 'react'
import { imageUrl } from '../api/library'

/** Where the TV view's library pictures come from: the app's image route, or on a Chromecast
 * (which can't sign in), the signed links it was sent with the view (cast/games.tsx). */
export type TvPicture = (libraryId: number, path: string | null | undefined, size: number) => string | null

export const TvPictures = createContext<TvPicture>(imageUrl)
