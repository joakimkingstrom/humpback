import { lazy, useEffect, useState, type ComponentType, type LazyExoticComponent } from 'react'
import { Button, Notice } from './components/ui'
import { getPlayerState } from './player/engine'

/**
 * Pages loaded when they're first opened, not with the app's first download: what's needed
 * to show the page you land on is a third of what the whole app is.
 *
 *   const { AlbumPage, ArtistPage } = pages(() => import('./pages/LibraryPage'), 'AlbumPage', 'ArtistPage')
 *
 * The rest follows in the background once the app is up (`loadTheRest`), one file at a time,
 * so going to another page doesn't wait for a download, the installed app has every page
 * when the connection goes, and a tab left open through an update still has the pages it
 * came with.
 */

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Page = ComponentType<any>
type Named<M> = { [K in keyof M]: M[K] extends Page ? K : never }[keyof M]

const loaders: (() => Promise<unknown>)[] = []

export function pages<M, K extends Named<M>>(
  load: () => Promise<M>,
  ...names: K[]
): { [P in K]: LazyExoticComponent<Extract<M[P], Page>> } {
  loaders.push(load)
  const made = names.map((name) => [
    name,
    lazy(() =>
      load().then(
        (module) => ({ default: module[name] as Page }),
        // (Not a rejection: a rejected lazy page takes the whole app down with it.)
        () => ({ default: NotLoaded }),
      ),
    ),
  ])
  return Object.fromEntries(made)
}

/** Every page not loaded yet, one after another, a moment after the app is up (the page
 * you landed on gets its data and its covers first) and when the browser has time. Not for
 * someone who's asked their browser to save data: they get pages as they open them. */
export function loadTheRest(after = 2000) {
  if ((navigator as { connection?: { saveData?: boolean } }).connection?.saveData) return
  const start = async () => {
    for (const load of loaders) await load().catch(() => undefined)
  }
  setTimeout(() => {
    if ('requestIdleCallback' in window) window.requestIdleCallback(() => void start(), { timeout: 10_000 })
    else void start()
  }, after)
}

/** (Named, so a test can stand in for it: jsdom has no reload.) */
export const browser = { reload: () => window.location.reload() }

const KEY = 'plekstender-page-reload'

/**
 * A page's file didn't come. Mostly that's an update: this tab is from before it, and the
 * server only has the new version's files. So the page is loaded again, once, unless music
 * is playing (a reload stops it) or there's no connection: then it says so, with a button.
 */
function NotLoaded() {
  const [asked] = useState(() => {
    const quiet = getPlayerState().status !== 'playing' && navigator.onLine !== false
    const before = Number(sessionStorage.getItem(KEY) ?? 0)
    return quiet && Date.now() - before > 60_000
  })
  useEffect(() => {
    if (!asked) return
    sessionStorage.setItem(KEY, String(Date.now()))
    browser.reload()
  }, [asked])
  if (asked) return null
  return (
    <div className="mx-auto max-w-md space-y-3 py-10 text-center">
      <Notice tone="warn">
        This page couldn&rsquo;t be loaded. If Plekstender has just been updated, reloading gets the new version (the music stops while it
        does).
      </Notice>
      <Button variant="primary" onClick={() => browser.reload()}>
        Reload
      </Button>
    </div>
  )
}
