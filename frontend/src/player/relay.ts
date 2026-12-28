/**
 * Doing it in the window that plays. The mini window (player/mini.ts) has the player's controls
 * but plays nothing: there, each control hands what it was asked to the window that plays, and
 * what that did comes back as the player's state. In every other window this does nothing.
 */

/** The controls that can be handed over: the engine's own, and the remote control's
 * (player/playingOn.ts), which decide which player they're for. */
export type RelayedAction =
  | 'cycleRepeat'
  | 'dismissError'
  | 'goBack'
  | 'hideNote'
  | 'moar'
  | 'setGuestDj'
  | 'setItemRating'
  | 'showError'
  | 'showNote'
  | 'stop'
  | 'tuneStation'
  | 'control'
  | 'jumpTo'
  | 'moveMusicHere'
  | 'moveMusicTo'
  | 'moveQueueItem'
  | 'next'
  | 'previous'
  | 'queueSongs'
  | 'removeWithUndo'
  | 'resumeSession'
  | 'seek'
  | 'setVolume'
  | 'start'
  | 'startItemRadio'
  | 'startStation'
  | 'toggle'
  | 'toggleMute'
  | 'toggleShuffle'

let hand: ((action: RelayedAction, args: unknown[]) => void) | null = null

/** Hand the controls' work over (null: do it here). */
export function relayTo(to: typeof hand) {
  hand = to
}

/** Whether another window plays, and this one only shows it. */
export function relaying(): boolean {
  return hand !== null
}

/** Hand this over, if another window plays: true when it was. */
export function relayed(action: RelayedAction, ...args: unknown[]): boolean {
  if (!hand) return false
  hand(action, args)
  return true
}
