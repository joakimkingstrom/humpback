/**
 * The mini window: Play's /mini page (Now playing, small) in a window of the app's own. It starts
 * without the system's frame: it's moved by its background, and its page draws its own buttons
 * (close, stay on top, the frame, the app). What it plays is the app's own window's.
 */
import type { MiniLook } from './bridge'

/** The smallest it gets: just the cover, with the buttons over it. */
export const MINI_LEAST = 140

/** The page's address for the page in the app's window with this id (null: not an id). */
export function miniAddress(server: string | null, id: unknown): string | null {
  return server && typeof id === 'string' && /^[a-z0-9]{4,32}$/.test(id) ? `${server}/mini?with=${id}` : null
}

/** What the page asks to change of the window: only what it knows of. */
export function lookChange(sent: unknown): Partial<MiniLook> {
  const { frame, onTop } = (sent && typeof sent === 'object' ? sent : {}) as Record<string, unknown>
  return { ...(typeof frame === 'boolean' ? { frame } : {}), ...(typeof onTop === 'boolean' ? { onTop } : {}) }
}

type Rect = { x: number; y: number; width: number; height: number }

/** Whether the pointer is over the window. */
export function isOver(at: { x: number; y: number }, w: Rect): boolean {
  return at.x >= w.x && at.x < w.x + w.width && at.y >= w.y && at.y < w.y + w.height
}
