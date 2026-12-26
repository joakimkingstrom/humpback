/**
 * Whether this player can start sound without a click: the desktop app always can (it lets
 * audio start by itself); a browser tab once someone has clicked, tapped or pressed a key in
 * it. Another of the person's players telling this one to play needs it (see commands.ts):
 * a tab that can't answers "needs a click", and its remote says so.
 */
export function canStartSound(): boolean {
  if ((globalThis as { humpback?: { native?: unknown } }).humpback?.native) return true
  // (A browser that can't say: as if it can. If it can't after all, the play says so.)
  return globalThis.navigator?.userActivation?.hasBeenActive ?? true
}

/** What a command answers when the browser wouldn't start sound. */
export const NEEDS_A_CLICK = 'needs a click'

/** Whether an error is the browser refusing to start sound without a click. */
export function refusedToStart(error: unknown): boolean {
  return error instanceof DOMException && error.name === 'NotAllowedError'
}
