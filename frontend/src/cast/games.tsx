import '@fontsource/bricolage-grotesque/latin-600.css'
import '@fontsource/bricolage-grotesque/latin-700.css'
import './games.css'
import { createRoot, type Root } from 'react-dom/client'
import { TvGameView } from '../components/TvGame'
import { TvPictures, type TvPicture } from '../components/tvPictures'
import type { TvGame } from '../player/tvGame'

/**
 * A game on a Chromecast: the TV window's own view of it (components/TvGame.tsx), built on its
 * own into cast/games.js and cast/games.css (vite.cast.config.ts), which the receiver
 * (public/cast/receiver.js) loads and shows each `game` message with.
 */

/** What the computer sends (player/castGame.ts): the view, signed links for its pictures (the
 * Chromecast can't sign in), and when it was sent. */
export type CastGame = { view: TvGame | null; pictures: Record<string, string>; sentAt: number }

let root: Root | null = null
let shownIn: HTMLElement | null = null

/** Show the game in `el` (or nothing, for a view of null). */
export function show(el: HTMLElement, message: CastGame, now = Date.now()) {
  if (shownIn !== el) {
    root?.unmount()
    root = createRoot(el)
    shownIn = el
  }
  const { view, pictures } = message
  if (!view) {
    root!.render(null)
    return
  }
  // The countdown goes by this clock: the TV's and the computer's can differ by a second or two.
  const late = Math.max(0, now - message.sentAt)
  const shown = view.clock ? { ...view, clock: { ...view.clock, startedAt: view.clock.startedAt + late } } : view
  const picture: TvPicture = (_, path, size) => (path && pictures[path] ? `${pictures[path]}?size=${size}` : null)
  root!.render(
    <TvPictures value={picture}>
      <TvGameView view={shown} />
    </TvPictures>,
  )
}
