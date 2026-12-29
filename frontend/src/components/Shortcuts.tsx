import { useEffect, useRef } from 'react'
import { useNavigate } from 'react-router'
import { cycleRepeat } from '../player/engine'
// (The player shown: another of yours while it's controlled from here.)
import {
  getShownPlayer as getPlayerState,
  next,
  previous,
  seek,
  setVolume,
  toggle,
  toggleMute,
  toggleShuffle,
  controlling,
} from '../player/playingOn'
import { openKaraoke, useKaraoke } from '../player/karaoke'
import { usePlayMode } from '../player/mode'
import { closeNowPlaying, openNowPlaying, setPanel, useNowPlayingView, type NowPlayingPanel } from '../player/nowPlaying'
import { pageStep } from '../player/pageSteps'
import { comboOf, shortcutFor, SONIVERSE_KEY, startsOne, useShortcuts, type ShortcutId } from '../player/shortcuts'
import { getPanels, infoTab, pinQueue, showInfo, showQueue } from '../player/sidePanels'

/** How long a first key (G) waits for its second (H), in ms. */
const SECOND_KEY_MS = 1200

/** Whether a key press is someone typing (a field, an editable bit, a slider's arrows): no
 * shortcut then. */
function typing(target: EventTarget | null): boolean {
  const el = target as HTMLElement | null
  if (!el?.closest) return false
  return Boolean(el.closest('input, textarea, select, [contenteditable=""], [contenteditable="true"], [role=slider], [role=combobox]'))
}

/** A dialog of its own is open (Rewind's story, a form): the shortcuts wait. Now playing and
 * karaoke aren't such: they're where you'd use them. */
function otherDialog(): boolean {
  return [...document.querySelectorAll('[role=dialog][aria-modal=true]')].some(
    (d) => !['Now playing', 'Karaoke', 'Sing along'].includes(d.getAttribute('aria-label') ?? ''),
  )
}

/** The site's keyboard shortcuts (Settings → Play → Keyboard shortcuts), listened for on
 * every page. Nothing to draw. */
export function Shortcuts() {
  const { keys } = useShortcuts()
  const navigate = useNavigate()
  const play = usePlayMode()
  const view = useNowPlayingView()
  const karaoke = useKaraoke()
  const first = useRef<{ combo: string; at: number } | null>(null)
  // (The latest of these, for the one listener.)
  const now = useRef({ keys, navigate, play, view, karaoke })
  now.current = { keys, navigate, play, view, karaoke }

  useEffect(() => {
    const run = (id: ShortcutId) => {
      const { navigate: go, play: inPlay, view: np, karaoke: ko } = now.current
      const p = getPlayerState()
      const playing = p.status !== 'idle'
      // Over the page, the panels are now playing's own (karaoke, over that, has none).
      const inNowPlaying = (panel: NowPlayingPanel) => {
        if (!np.open && !ko) return false
        if (!ko) setPanel(np.panel === panel ? null : panel)
        return true
      }
      switch (id) {
        case 'playPause':
          return playing && toggle()
        case 'next':
          return playing && next()
        case 'previous':
          return playing && previous()
        case 'forward':
          return playing && seek(p.position + 10)
        case 'back':
          return playing && seek(p.position - 10)
        case 'volumeUp':
          return setVolume(Math.round((p.volume + 0.05) * 100) / 100)
        case 'volumeDown':
          return setVolume(Math.round((p.volume - 0.05) * 100) / 100)
        case 'mute':
          return toggleMute()
        case 'shuffle':
          return playing && void toggleShuffle()
        case 'repeat':
          return playing && !controlling() && cycleRepeat()
        case 'queue': {
          if (inNowPlaying('queue')) return
          const q = getPanels().queue
          return q.pinned ? showQueue(!q.shown) : pinQueue(true)
        }
        case 'about':
        case 'lyrics': {
          if (inNowPlaying(id)) return
          const i = getPanels().info
          return i.shown && i.tab === id ? showInfo(false) : infoTab(id)
        }
        case 'nowPlaying':
          return np.open ? closeNowPlaying() : playing && openNowPlaying()
        case 'karaoke':
          return ko ? openKaraoke(null) : playing && openKaraoke('karaoke')
        case 'search':
          return document.querySelector<HTMLInputElement>('input[aria-label="Search the library"]')?.focus()
        case 'home':
          return go(inPlay ? '/play' : '/')
        case 'albums':
          return go('/library/albums')
        case 'artists':
          return go('/library/artists')
        case 'radios':
          return go('/play/radios')
        case 'settings':
          return go(inPlay ? '/settings/play' : '/settings')
        case 'soniverseNames':
        case 'soniverseTurn':
        case 'soniverseWhole':
          return void window.dispatchEvent(new CustomEvent(SONIVERSE_KEY, { detail: id }))
        case 'stepPrevious':
        case 'stepNext': {
          // (On an artist's or an album's page: as its arrows go.)
          const to = pageStep(id === 'stepNext' ? 'next' : 'previous')
          return to && go(to)
        }
      }
    }
    const onKey = (e: KeyboardEvent) => {
      if (e.defaultPrevented || e.repeat || typing(e.target) || otherDialog()) return
      const combo = comboOf(e)
      if (!combo) return
      // (Space on a button or a link is that button's.)
      if (
        combo === 'Space' &&
        (e.target as HTMLElement | null)?.closest?.('button, a, [role=button], [role=menuitem], [role=tab], [role=option], summary')
      )
        return
      const { keys: k } = now.current
      const before = first.current
      first.current = null
      // The second of two (G, then H)?
      if (before && performance.now() - before.at < SECOND_KEY_MS) {
        const id = shortcutFor(k, `${before.combo} ${combo}`)
        if (id) {
          e.preventDefault()
          return void run(id)
        }
      }
      const id = shortcutFor(k, combo)
      if (id) {
        e.preventDefault()
        return void run(id)
      }
      if (startsOne(k, combo)) first.current = { combo, at: performance.now() }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])
  return null
}
