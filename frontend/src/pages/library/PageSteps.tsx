import { usePlayMode } from '../../player/mode'
import { setPageSteps } from '../../player/pageSteps'
import { useEffect, useLayoutEffect, useState } from 'react'
import { Link } from 'react-router'
import { useArtist, useArtistNeighbours, useArtistsAhead } from '../../api/library'
import { releaseGroups } from './shared'

type Step = { item_key: number; title: string }

/** Previous and next, as subtle arrows in the margins either side of the page, halfway down
 * the window: placed from where the page's content really starts and ends (measured, so
 * nothing wide can end up under them), and left out when the margins are too narrow. */
function PageSteps({
  what,
  path,
  previous,
  next,
}: {
  /** "artist" or "album": for the labels. */
  what: string
  /** Where a step goes, e.g. "/library/artists". */
  path: string
  previous: Step | null | undefined
  next: Step | null | undefined
}) {
  // (Play: the page is the whole width, with no margin outside it: it makes room for them on
  // its sides while they're there.)
  const play = usePlayMode()
  useLayoutEffect(() => {
    const main = document.querySelector('main')
    if (!play || !main) return
    main.dataset.steps = ''
    return () => {
      delete main.dataset.steps
    }
  }, [play])
  // (For the keyboard too: , and . step, whether or not the arrows fit.)
  const before = previous ? `${path}/${previous.item_key}` : null
  const after = next ? `${path}/${next.item_key}` : null
  useEffect(() => {
    setPageSteps({ previous: before, next: after })
    return () => setPageSteps(null)
  }, [before, after])
  const margins = usePageMargins()
  const fits = margins !== null && margins.left >= ARROW_ROOM && margins.right >= ARROW_ROOM
  const step = (to: Step | null | undefined, side: 'previous' | 'next') =>
    to && fits ? (
      <Link
        to={`${path}/${to.item_key}`}
        aria-label={`${side === 'previous' ? 'Previous' : 'Next'} ${what}: ${to.title}`}
        title={to.title}
        style={side === 'previous' ? { left: margins.left - ARROW_ROOM + ARROW_GAP } : { right: margins.right - ARROW_ROOM + ARROW_GAP }}
        className="fixed top-1/2 z-20 flex -translate-y-1/2 items-center justify-center rounded-full p-2 text-muted/60 transition-colors hover:bg-surface-2 hover:text-text"
      >
        <svg viewBox="0 0 24 24" className="size-8" aria-hidden>
          <path
            d={side === 'previous' ? 'M15 4l-8 8 8 8' : 'M9 4l8 8-8 8'}
            fill="none"
            stroke="currentColor"
            strokeWidth="1.5"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      </Link>
    ) : null
  return (
    <nav aria-label={`Other ${what}s`}>
      {step(previous, 'previous')}
      {step(next, 'next')}
    </nav>
  )
}

/** Previous and next artist, by name as the library lists them. */
export function ArtistSteps({ libraryId, artistKey }: { libraryId: number; artistKey: number }) {
  const found = useArtistNeighbours(libraryId, artistKey)
  useArtistsAhead(libraryId, [found.data?.previous?.item_key, found.data?.next?.item_key])
  return <PageSteps what="artist" path="/library/artists" previous={found.data?.previous} next={found.data?.next} />
}

/** Previous and next of the artist's releases, in the order their page shows them: by type
 * (albums, EPs, singles…), each oldest first. */
export function AlbumSteps({ libraryId, albumKey, artistKey }: { libraryId: number; albumKey: number; artistKey: number }) {
  const artist = useArtist(libraryId, artistKey)
  const order = releaseGroups(artist.data?.albums ?? []).flatMap(([, items]) => items)
  const i = order.findIndex((al) => al.item_key === albumKey)
  if (i < 0) return null
  return <PageSteps what="album" path="/library/albums" previous={order[i - 1]} next={order[i + 1]} />
}

const ARROW_GAP = 8 // px between an arrow and the content, and the window's edge
const ARROW_ROOM = 48 + ARROW_GAP * 2 // an arrow (p-2 around 32 px) with its gaps

/** How much room there is left and right of the page's content (<main>, without its
 * padding, and however wide its content really is), kept up to date as the window and the
 * page change size. Null before it's measured. */
function usePageMargins(): { left: number; right: number } | null {
  const [margins, setMargins] = useState<{ left: number; right: number } | null>(null)
  useLayoutEffect(() => {
    const main = document.querySelector('main')
    if (!main) return
    const measure = () => {
      const box = main.getBoundingClientRect()
      const style = getComputedStyle(main)
      const left = box.left + parseFloat(style.paddingLeft || '0')
      const right = box.left + Math.max(box.width, main.scrollWidth) - parseFloat(style.paddingRight || '0')
      const next = { left: Math.round(left), right: Math.round(window.innerWidth - right) }
      setMargins((m) => (m && m.left === next.left && m.right === next.right ? m : next))
    }
    measure()
    const observer = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(measure)
    observer?.observe(main)
    window.addEventListener('resize', measure)
    return () => {
      observer?.disconnect()
      window.removeEventListener('resize', measure)
    }
  }, [])
  return margins
}
