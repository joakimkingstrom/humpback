/** Where a header button's panel (the appearance and notification menus) goes. From `sm` up
 * it hangs under its button, its right edge on the button's; on a phone the button isn't at
 * the screen's right edge (more buttons follow it), so the panel is placed against the
 * header instead and spans the screen with a margin: nothing runs off the left edge. The
 * header is the positioned ancestor. (`flex`, or the line the button would stand on leaves
 * room under it, and its icon sits higher than the ones beside it.) */
export const POPOVER_ROOT = 'relative flex max-sm:static'
export const POPOVER_PANEL = 'absolute right-0 top-full z-30 mt-2 max-sm:inset-x-2 max-sm:w-auto'
