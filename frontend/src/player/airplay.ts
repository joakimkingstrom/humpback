import { useEffect, useSyncExternalStore } from 'react'
import { deckElements, playingElement, setAirPlayScreen, setOneDeck } from './engine'

/**
 * AirPlay (Safari only: its own picker, from an audio element). Whether there's an AirPlay
 * device to play on, and whether it's playing on one; while it is, the engine plays on one
 * deck (AirPlay takes one element).
 */

type AirPlay = { supported: boolean; available: boolean; connected: boolean }
type WebKitAudio = HTMLAudioElement & { webkitShowPlaybackTargetPicker?: () => void; webkitCurrentPlaybackTargetIsWireless?: boolean }

const supported = () => typeof window !== 'undefined' && 'WebKitPlaybackTargetAvailabilityEvent' in window
let state: AirPlay = { supported: false, available: false, connected: false }
const listeners = new Set<() => void>()
function set(next: Partial<AirPlay>) {
  state = { ...state, ...next }
  for (const l of listeners) l()
}

// The now-playing screen (a still video) for an Apple TV: not when AirPlay was started for the
// sound only (now playing's button), nor again this session once a TV dropped AirPlay as the
// video started (it then flips between AirPlay and its screensaver).
let screenWanted = true
let screenAt = 0
let screenFailed = false
const FLAP_MS = 6000

let watching = false
/** Listen on the decks (once). */
export function watchAirPlay() {
  if (watching || !supported()) return
  watching = true
  set({ supported: true })
  for (const el of deckElements()) {
    el.addEventListener('webkitplaybacktargetavailabilitychanged', (e) => {
      if ((e as Event & { availability?: string }).availability === 'available') set({ available: true })
    })
    el.addEventListener('webkitcurrentplaybacktargetiswirelesschanged', () => {
      const on = deckElements().some((x) => Boolean((x as WebKitAudio).webkitCurrentPlaybackTargetIsWireless))
      setOneDeck(on)
      // (Dropped just as the screen started: the sound only from now on, so it can't loop.)
      if (!on && screenAt && Date.now() - screenAt < FLAP_MS) screenFailed = true
      const screen = on && screenWanted && !screenFailed
      screenAt = screen ? Date.now() : 0
      void setAirPlayScreen(screen) // (an Apple TV shows the now-playing screen)
      set({ connected: on })
    })
  }
}

export function useAirPlay(): AirPlay {
  useEffect(watchAirPlay, [])
  return useSyncExternalStore(
    (l) => {
      listeners.add(l)
      return () => listeners.delete(l)
    },
    () => state,
    () => state,
  )
}

/** Safari's AirPlay picker (to start, change or stop): with the now-playing screen for a TV,
 * or (`screen` false: now playing's button) the sound only. */
export function pickAirPlay(screen = true) {
  screenWanted = screen
  ;(playingElement() as WebKitAudio).webkitShowPlaybackTargetPicker?.()
}
