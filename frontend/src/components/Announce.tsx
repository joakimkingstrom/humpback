import { useEffect, useState } from 'react'
import { useLocation } from 'react-router'
import { useCurrentPageName } from '../pageName'
import { useShownPlayer } from '../player/playingOn'

/** The id of the page's own part of the window, for "Skip to content". */
const CONTENT = 'content'

/** The focus, to the page's own part of the window. */
function toContent(scroll: boolean) {
  document.getElementById(CONTENT)?.focus({ preventScroll: !scroll })
}

/** The first thing Tab reaches: past the header (and Play's sidebar), to the page. */
export function SkipLink() {
  return (
    <a
      href={`#${CONTENT}`}
      onClick={(e) => {
        // (Not to an address of its own: Back would only come back here.)
        e.preventDefault()
        toContent(true)
      }}
      className="sr-only focus:not-sr-only focus:!fixed focus:!left-3 focus:!top-2 focus:z-50 focus:rounded-lg focus:bg-accent focus:!px-4 focus:!py-2 focus:text-sm focus:font-semibold focus:text-on-accent"
    >
      Skip to content
    </a>
  )
}

/** What a screen reader says as things change without the focus moving: the page's name as
 * another one opens, and each track as it starts. */
export function Announce() {
  const { pathname } = useLocation()
  const name = useCurrentPageName()
  const [first] = useState(pathname)
  const [moved, setMoved] = useState(false)
  if (pathname !== first && !moved) setMoved(true)
  // The link that led here often goes with its page, and the focus with it: on to the new page.
  useEffect(() => {
    if (moved && (document.activeElement === document.body || !document.activeElement)) toContent(false)
  }, [moved, pathname, name])

  const player = useShownPlayer()
  const item = player.status === 'playing' ? player.items[player.index] : undefined
  const track = item ? [item.artist, item.title].filter(Boolean).join(', ') : null
  // (Kept while it's paused: the same one carrying on isn't news.)
  const [last, setLast] = useState(track)
  if (track && track !== last) setLast(track)
  return (
    <div className="sr-only">
      <p aria-live="polite">{moved ? name : ''}</p>
      <p aria-live="polite">{last ? `Now playing: ${last}` : ''}</p>
    </div>
  )
}
