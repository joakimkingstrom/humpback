import { api, unwrap } from '../api/client'
import { fetchSample, type GameMode } from '../api/game'
import { playClip, playSample, stopAudio, type Preview } from '../audio'
import { castsGames, hearFromReceiver, tellReceiver } from './cast'
import type { TvGame } from './tvGame'

/**
 * A game on a Chromecast whose receiver shows games (cast.ts asks it): the same TV view the TV
 * window gets (tvGame.ts), with signed links for its pictures, since the Chromecast can't sign
 * in. The receiver draws it with the TV window's own components (cast/games.tsx). The game's
 * music plays there too, as a clip by signed link.
 */

/** How long a round waits for the Chromecast to say its music has started (an older receiver
 * never says): then the clock starts anyway. */
export const ROUND_WAIT_MS = 5000

/** The library's pictures a view shows (a band member's photo is a web address already). */
export function picturesOf(view: TvGame): string[] {
  const paths =
    view.game === 'quiz'
      ? [view.question, ...view.question.choices].flatMap((shown) => [shown.picture, shown.whole])
      : view.game === 'intro'
        ? [view.thumb]
        : [view.round.start, view.round.goal, ...view.round.path, ...view.round.choices, ...(view.end?.way ?? [])].map((a) => a.thumb)
  return [...new Set(paths.filter((p): p is string => Boolean(p)))]
}

// Each picture's link, once signed (they work for 12 hours: longer than a game).
const signed = new Map<string, string | null>()
const at = (libraryId: number, path: string) => `${libraryId}:${path}`

async function sign(libraryId: number, paths: string[]): Promise<Record<string, string>> {
  const missing = paths.filter((p) => !signed.has(at(libraryId, p))).slice(0, 64)
  if (missing.length)
    try {
      const out = await unwrap(
        api.POST('/api/libraries/{library_id}/cast/pictures', { params: { path: { library_id: libraryId } }, body: { paths: missing } }),
      )
      missing.forEach((p, i) => signed.set(at(libraryId, p), out.urls[i] ?? null))
    } catch {
      // The game shows without them.
    }
  const links: Record<string, string> = {}
  for (const p of paths) {
    const link = signed.get(at(libraryId, p))
    if (link) links[p] = link
  }
  return links
}

let sent = ''
let asked = 0

/** Send the game's view to the Chromecast (null: the game's over), when it changes. */
export async function castGame(view: TvGame | null): Promise<void> {
  if (!castsGames()) {
    sent = ''
    return
  }
  const json = JSON.stringify(view)
  if (json === sent) return
  sent = json
  const n = ++asked
  const pictures = view ? await sign(view.libraryId, picturesOf(view)) : {}
  if (n !== asked) return // a newer view came meanwhile
  tellReceiver({ type: 'game', view, pictures, sentAt: Date.now() })
  if (!view) stopGameSample()
}

let clipAsked = 0

/** A game's music: on the Chromecast while the game's there, else here. */
export async function playGameSample(libraryId: number, mode: GameMode, itemKey: number): Promise<void> {
  if (!castsGames()) return playSample(libraryId, mode, itemKey)
  stopAudio()
  const n = ++clipAsked
  try {
    const sample = await fetchSample(libraryId, mode, itemKey)
    if (!sample.playable || !sample.preview || n !== clipAsked) return
    const clip = await unwrap(
      api.POST('/api/libraries/{library_id}/cast/clip', {
        params: { path: { library_id: libraryId } },
        body: { item_key: sample.preview.item_key },
      }),
    )
    if (n === clipAsked) tellReceiver({ type: 'clip', url: clip.url, start: clip.start_ms / 1000 })
  } catch {
    // The game goes on without it.
  }
}

/**
 * A round's music (Guess the intro): on the Chromecast while the game's there, else here. Done
 * once the music has started, so the round's clock starts with it: on a Chromecast, when the
 * receiver says so (or after ROUND_WAIT_MS, if it doesn't).
 */
export async function playRoundClip(libraryId: number, key: string, preview: Preview): Promise<void> {
  if (!castsGames()) return playClip(key, preview)
  stopAudio()
  const n = ++clipAsked
  const clip = await unwrap(
    api.POST('/api/libraries/{library_id}/cast/clip', {
      params: { path: { library_id: libraryId } },
      body: { item_key: preview.item_key },
    }),
  )
  if (n !== clipAsked) return // another took over (the caller knows)
  const id = `${key}#${n}`
  const started = hearFromReceiver((msg) => msg.type === 'clip' && msg.playing === id, ROUND_WAIT_MS)
  tellReceiver({ type: 'clip', url: clip.url, start: clip.start_ms / 1000, id })
  await started
}

/** Stop a game's music, here and on the Chromecast. */
export function stopGameSample() {
  stopAudio()
  if (!castsGames()) return
  clipAsked++
  tellReceiver({ type: 'clip', url: null })
}
