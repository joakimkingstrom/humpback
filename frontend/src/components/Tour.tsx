import { useEffect, useId, useLayoutEffect, useRef, useState } from 'react'
import { useLocation, useNavigate } from 'react-router'
import { useMe, useLibraries, useSetPreferences } from '../api/hooks'
import { useGetStartedAsked } from '../getStarted'
import { showNote } from '../player/engine'
import { leavePlay, switchMode, usePlayMode } from '../player/mode'
import { EDGE, endTour, placeBubble, startTour, useTour, type Box, type TourId } from '../tour'
import { Button, Card } from './ui'

/**
 * Getting started: a guided tour of Play or of Explore. The page is dimmed but for one thing,
 * with a bubble beside it saying what it is (Next, Back, Skip; "2 of 9"). Steps whose thing
 * isn't on screen (nothing playing, a narrow window) are left out. Offered once to a new
 * account (`TourOffer`), and started again from Settings → About or your profile
 * (`TourButtons`). Arrow keys go back and forth, Esc ends it; the bubble takes the focus, so a
 * screen reader reads each step.
 */

/** `target`: CSS selectors, the first match that's showing (some things are in one place on a
 * wide window and another on a narrow one). */
type Step = { target: string; title: string; body: string }

const TOURS: Record<TourId, { name: string; home: string; steps: Step[] }> = {
  play: {
    name: 'Play',
    home: '/play',
    steps: [
      {
        target: 'main [data-widget]',
        title: 'Your home',
        body: "Play's home is made of widgets: what you've played lately, your radios, mixes, and more. Everyone has their own.",
      },
      {
        target: '[aria-label="Change what\'s here"]',
        title: 'Make it yours',
        body: 'The pencil adds widgets, and moves, sizes and hides them.',
      },
      {
        target: 'main [data-widget] li',
        title: 'Quick menu',
        body: 'Right-click anything (or hold it, or use its ⋯ button) for its menu: play it next, add it to the queue, start a radio from it, go to the artist, rate it.',
      },
      {
        target: 'aside[aria-label="Sidebar"]',
        title: 'The sidebar',
        body: "What you've pinned, what you've played lately, your radios and your playlists. Its pencil chooses what it shows.",
      },
      {
        target: 'aside section[aria-label="Your radios"]',
        title: 'Radios',
        body: 'Your own stations, and the radios for your library. Tune a station with the DJ dials.',
      },
      {
        target: 'section[aria-label="Now playing"]',
        title: 'The player',
        body: "What's playing, with its controls. MOAR! slips in another track like the one that's playing, without changing what the DJ's doing.",
      },
      {
        target: 'section[aria-label="Now playing"] [aria-label="Queue"]',
        title: 'The queue',
        body: "What's coming up next: drag tracks to reorder them. Double-click to pin it to the side.",
      },
      {
        target: '[aria-label="Open now playing"]',
        title: 'Now playing',
        body: 'The big picture: the cover, lyrics as they are sung, karaoke, and who is in the band.',
      },
      {
        target: 'header input, header [aria-label="Search"]',
        title: 'Search',
        body: 'Find any artist, album, track or playlist. Press / to jump here from anywhere.',
      },
      {
        target: '[data-tour="mode"]',
        title: 'Explore',
        body: "The rest of Humpback: your library's details, your stats and history, gigs, and tools to tidy up tags, lyrics and artwork.",
      },
    ],
  },
  explore: {
    name: 'Explore',
    home: '/',
    steps: [
      {
        target: 'nav[aria-label="Main"] a[href="/"]',
        title: 'Home',
        body: 'Your music at a glance: what you play most, what was added lately, and gigs coming up.',
      },
      {
        target: 'nav[aria-label="Main"] a[href="/library"]',
        title: 'Library',
        body: 'Your artists, albums, tracks and playlists, with their tags, lyrics and artwork to tidy up, and stats about it all.',
      },
      {
        target: 'nav[aria-label="Main"] a[href="/history"]',
        title: 'History',
        body: "Everything you've played: scrobbles, a map, your taste, and Rediscover for the tracks you've forgotten.",
      },
      {
        target: 'nav[aria-label="Main"] a[href="/gigs"]',
        title: 'Gigs',
        body: "Gigs near you by the artists you listen to, and the ones you've been to.",
      },
      {
        target: 'nav[aria-label="Main"] a[href="/settings"]',
        title: 'Settings',
        body: 'Your server and library, the player, scrobbling and other services, and what Humpback looks like.',
      },
      {
        target: 'header [aria-label^="Notifications"]',
        title: 'Notifications',
        body: "What's happened while you were away: syncs, new releases, jobs that are done.",
      },
      {
        target: 'header input, header [aria-label="Search"]',
        title: 'Search',
        body: 'Find any artist, album, track or playlist. Press / to jump here from anywhere.',
      },
      {
        target: '[data-tour="mode"]',
        title: 'Play',
        body: 'The player: your music with radios and DJs, smooth fades, lyrics and karaoke.',
      },
    ],
  },
}

/** The first match that's showing. */
function find(selectors: string): Element | null {
  for (const el of document.querySelectorAll(selectors)) {
    const r = el.getBoundingClientRect()
    if (r.width < 4 || r.height < 4) continue
    const cs = getComputedStyle(el)
    if (cs.visibility === 'hidden' || cs.display === 'none') continue
    return el
  }
  return null
}

const PAD = 6 // around what's lit

/** What's lit: the thing, a little bigger, within the window. */
function lit(el: Element): Box {
  const r = el.getBoundingClientRect()
  const top = Math.max(EDGE / 2, r.top - PAD)
  const left = Math.max(EDGE / 2, r.left - PAD)
  const bottom = Math.min(innerHeight - EDGE / 2, r.bottom + PAD)
  const right = Math.min(innerWidth - EDGE / 2, r.right + PAD)
  return { top, left, width: Math.max(0, right - left), height: Math.max(0, bottom - top) }
}

const same = (a: Box | null, b: Box) =>
  a !== null &&
  Math.abs(a.top - b.top) < 0.5 &&
  Math.abs(a.left - b.left) < 0.5 &&
  Math.abs(a.width - b.width) < 0.5 &&
  Math.abs(a.height - b.height) < 0.5

/** The tour running, if one is (in the layout). */
export function TourHost() {
  const id = useTour()
  return id ? <TourRun key={id} id={id} /> : null
}

function TourRun({ id }: { id: TourId }) {
  const tour = TOURS[id]
  const navigate = useNavigate()
  const { pathname } = useLocation()
  const [steps, setSteps] = useState<Step[] | null>(null)
  const [at, setAt] = useState(0)
  const [box, setBox] = useState<Box | null>(null)
  const [height, setHeight] = useState(180)
  const bubble = useRef<HTMLDivElement>(null)
  const back = useRef<Element | null>(null)
  const titleId = useId()
  const bodyId = useId()

  // To the tour's home (in its mode), then the steps whose things are showing once the page
  // has settled (it's done when it has them all, or nothing new for half a second).
  useEffect(() => {
    back.current = document.activeElement
    if (pathname !== tour.home) {
      if (id === 'explore') leavePlay()
      switchMode(() => navigate(tour.home))
    }
    let tries = 0
    let last = -1
    let still = 0
    const timer = window.setInterval(() => {
      tries++
      const found = tour.steps.filter((s) => find(s.target))
      still = found.length === last ? still + 1 : 0
      last = found.length
      if (found.length === tour.steps.length || (tries >= 6 && still >= 5) || tries >= 40) {
        window.clearInterval(timer)
        if (found.length) setSteps(found)
        else {
          endTour()
          showNote('The tour needs a wider window.')
        }
      }
    }, 100)
    return () => {
      window.clearInterval(timer)
      if (back.current instanceof HTMLElement && document.contains(back.current)) back.current.focus()
    }
    // (Once, as it starts.)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const step = steps?.[at]
  // What's lit follows its thing (scrolled into view, and as the page moves).
  useEffect(() => {
    if (!step) return
    const el = find(step.target)
    if (!el) return
    const smooth = !window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
    el.scrollIntoView({ block: 'nearest', inline: 'nearest', behavior: smooth ? 'smooth' : 'auto' })
    let frame = 0
    const follow = () => {
      const now = document.contains(el) ? lit(el) : null
      if (now) setBox((b) => (same(b, now) ? b : now))
      frame = requestAnimationFrame(follow)
    }
    follow()
    return () => cancelAnimationFrame(frame)
  }, [step])

  // Each step's bubble takes the focus (a screen reader reads it), once it's there.
  const shown = box !== null
  useEffect(() => {
    if (shown) bubble.current?.focus()
  }, [step, shown])

  useLayoutEffect(() => {
    if (bubble.current) setHeight(bubble.current.offsetHeight)
  }, [step, box?.width])

  // The keys: ← and → go back and forth, Esc ends it; Tab stays in the bubble.
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (!steps) return
      const inBubble = bubble.current?.contains(document.activeElement)
      if (e.key === 'Escape') endTour()
      else if (e.key === 'ArrowRight' && at < steps.length - 1) setAt(at + 1)
      else if (e.key === 'ArrowLeft' && at > 0) setAt(at - 1)
      else if (e.key === 'Tab') {
        const stops = [...(bubble.current?.querySelectorAll<HTMLElement>('button:not([disabled])') ?? [])]
        if (!stops.length) return
        const i = stops.indexOf(document.activeElement as HTMLElement)
        if (!inBubble || (e.shiftKey ? i <= 0 : i === stops.length - 1)) {
          e.preventDefault()
          stops[e.shiftKey ? stops.length - 1 : 0].focus()
        } else return
      } else if (!inBubble || !['Enter', ' '].includes(e.key)) {
        // (The app's own shortcuts wait till the tour's done.)
        e.preventDefault()
      } else return
      e.stopPropagation()
    }
    document.addEventListener('keydown', key, true)
    return () => document.removeEventListener('keydown', key, true)
  }, [steps, at])

  if (!steps || !step || !box) return null
  const spot = placeBubble(box, height)
  const last = at === steps.length - 1
  return (
    <div className="fixed inset-0 z-[100]" data-tour-running>
      {/* (Clicks wait till the tour's done.) */}
      <div className="absolute inset-0" onPointerDown={(e) => e.preventDefault()} aria-hidden />
      <div
        aria-hidden
        className="pointer-events-none absolute rounded-xl ring-2 ring-accent transition-all duration-300 ease-out motion-reduce:transition-none"
        style={{ ...box, boxShadow: '0 0 0 9999px rgb(0 0 0 / 0.6)' }}
      />
      <div
        ref={bubble}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        aria-describedby={bodyId}
        tabIndex={-1}
        className="absolute rounded-2xl border border-border bg-surface p-4 shadow-2xl outline-none transition-[top,left] duration-300 ease-out motion-reduce:transition-none"
        style={spot}
      >
        <p className="text-xs font-semibold uppercase tracking-wide text-accent">{tour.name}</p>
        <h2 id={titleId} className="mt-1 font-display text-lg font-bold tracking-tight">
          {step.title}
        </h2>
        <p id={bodyId} className="mt-1 text-sm text-muted">
          {step.body}
        </p>
        <div className="mt-4 flex items-center gap-2">
          <span className="text-xs tabular-nums text-muted">
            {at + 1} of {steps.length}
          </span>
          <button
            type="button"
            onClick={endTour}
            className="ml-auto rounded-lg px-2 py-1.5 text-sm text-muted hover:bg-surface-2 hover:text-text"
          >
            Skip
          </button>
          <Button variant="ghost" size="sm" disabled={at === 0} onClick={() => setAt(at - 1)}>
            Back
          </Button>
          <Button size="sm" variant="primary" onClick={() => (last ? endTour() : setAt(at + 1))}>
            {last ? 'Done' : 'Next'}
          </Button>
        </div>
      </div>
    </div>
  )
}

/** The tour offered, once, to a new account: once it has a library to show and Get started
 * is done (it pops up as Done closes it; never over Get started, nor while that's put away
 * unfinished). */
export function TourOffer() {
  const me = useMe()
  const servers = useLibraries()
  const save = useSetPreferences()
  const play = usePlayMode()
  const running = useTour()
  const asked = useGetStartedAsked()
  const ready = Boolean(servers.data?.some((s) => s.music_section_keys.length > 0))
  // (An account from before Get started kept its place: nothing to wait for.)
  const started = me.data?.preferences?.get_started
  const setUp = started ? started.done : true
  if (me.data?.preferences?.tour_offered !== false || !ready || !setUp || asked || running) return null
  const answered = () => save.mutate({ tour_offered: true })
  return (
    <div
      role="dialog"
      aria-labelledby="tour-offer"
      className="fixed bottom-28 right-4 z-40 w-80 rounded-2xl border border-border bg-surface p-4 shadow-2xl max-md:bottom-20 max-md:left-4 max-md:w-auto"
    >
      <p id="tour-offer" className="font-display text-lg font-bold tracking-tight">
        New here?
      </p>
      <p className="mt-1 text-sm text-muted">
        {play ? "A quick look around Play: what's where, in a minute." : "A quick look around Humpback: what's where, in a minute."}
      </p>
      <div className="mt-3 flex justify-end gap-2">
        <Button variant="ghost" size="sm" onClick={answered}>
          No thanks
        </Button>
        <Button
          variant="primary"
          size="sm"
          onClick={() => {
            answered()
            startTour(play ? 'play' : 'explore')
          }}
        >
          Show me around
        </Button>
      </div>
    </div>
  )
}

/** "Show me around" again: either tour (Settings → About, and your profile). */
export function TourButtons() {
  return (
    <Card title="Show me around">
      <p className="text-sm text-muted">A guided look at what&rsquo;s where, a step at a time.</p>
      <div className="mt-3 flex flex-wrap gap-2">
        <Button onClick={() => startTour('play')}>Play</Button>
        <Button onClick={() => startTour('explore')}>Explore</Button>
      </div>
    </Card>
  )
}
