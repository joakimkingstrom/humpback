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
      void setAirPlayScreen(on) // (an Apple TV shows the now-playing screen)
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

/** Safari's AirPlay picker (to start, change or stop). */
export function pickAirPlay() {
  ;(playingElement() as WebKitAudio).webkitShowPlaybackTargetPicker?.()
}
