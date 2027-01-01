import { useEffect, useLayoutEffect, useState, type RefObject } from 'react'

/** What Tab stops at. */
const STOPS = 'a[href], button, input, select, textarea, summary, audio[controls], video[controls], [contenteditable="true"], [tabindex]'
/** What may open over a full-screen view without being in it (drawn at the end of the page). */
const OVER = '[role=menu], [role=dialog], [role=listbox]'

/** Where Tab stops in `root`, in order. */
export function tabStops(root: HTMLElement): HTMLElement[] {
  const all = [...root.querySelectorAll<HTMLElement>(STOPS)].filter(
    (el) =>
      el.tabIndex >= 0 &&
      !el.matches(':disabled') &&
      !el.closest('[inert]') &&
      (el.checkVisibility?.({ visibilityProperty: true }) ?? true),
  )
  // (Of a group of radio buttons, Tab only stops at the chosen one.)
  const chosen = new Set(all.filter((el) => isRadio(el) && el.checked).map((el) => (el as HTMLInputElement).name))
  return all.filter((el) => !isRadio(el) || el.checked || !chosen.has(el.name))
}

const isRadio = (el: HTMLElement): el is HTMLInputElement => el instanceof HTMLInputElement && el.type === 'radio'

/** Where the focus goes back to from each menu and dialog that's open. */
const openers = new WeakMap<Element, HTMLElement[]>()

/** Where the focus is now and, if that's in a menu or dialog, where it goes back to from there:
 * a dialog opened from a menu outlives the menu, and goes back to what opened the menu. */
export function focusTrail(): HTMLElement[] {
  const at = document.activeElement
  if (!(at instanceof HTMLElement) || at === document.body) return []
  for (let el: Element | null = at; el; el = el.parentElement) {
    const before = openers.get(el)
    if (before) return [at, ...before]
  }
  return [at]
}

/** The focus, back to the nearest place in `trail` that's still on the page; not if it has
 * already moved on, out of `from`. */
function giveBack(trail: HTMLElement[], from: HTMLElement | null) {
  const at = document.activeElement
  if (at && at !== document.body && !from?.contains(at)) return
  trail.find((el) => el.isConnected && !from?.contains(el))?.focus({ preventScroll: true })
}

/** For a menu that's drawn on its own: as it closes, the focus goes back where it was. */
export function useFocusBack(box: RefObject<HTMLElement | null>) {
  const [trail] = useState(focusTrail)
  useLayoutEffect(() => {
    const el = box.current
    if (el) openers.set(el, trail)
    return () => giveBack(trail, el)
  }, [box, trail])
}

/** For Esc in a popover kept beside its button: the focus back to the button, if it was in the
 * popover. (`root` holds both.) */
export function focusOpener(root: HTMLElement | null) {
  if (root?.contains(document.activeElement)) root.querySelector<HTMLElement>('[aria-expanded]')?.focus()
}

/** The full-screen views and dialogs open now: only the last one keeps Tab to itself. */
const layers: HTMLElement[] = []

/** For a dialog or a full-screen view, while `on`: the focus moves in, Tab stays in, and as it
 * closes the focus goes back where it was. (`root` needs tabIndex={-1}, to take the focus when
 * nothing in it has.) */
export function useModalFocus(root: RefObject<HTMLElement | null>, on = true) {
  const [trail] = useState(focusTrail)
  useEffect(() => {
    const el = root.current
    if (!on || !el) return
    layers.push(el)
    openers.set(el, trail)
    if (!el.contains(document.activeElement)) el.focus({ preventScroll: true })
    const key = (e: KeyboardEvent) => {
      if (e.key === 'Tab' && !e.defaultPrevented && layers.at(-1) === el) keepTab(e, el)
    }
    document.addEventListener('keydown', key)
    return () => {
      document.removeEventListener('keydown', key)
      layers.splice(layers.lastIndexOf(el), 1)
      giveBack(trail, el)
    }
  }, [root, on, trail])
}

/** As useModalFocus, for a dialog that's only part of a component: put it in the dialog. */
export function ModalFocus({ root }: { root: RefObject<HTMLElement | null> }) {
  useModalFocus(root)
  return null
}

function keepTab(e: KeyboardEvent, root: HTMLElement) {
  const at = document.activeElement
  const inside = root.contains(at)
  if (!inside && at !== document.body && at?.closest(OVER)) return
  const stops = tabStops(root)
  const to = e.shiftKey ? stops.at(-1) : stops[0]
  const edge = e.shiftKey ? stops[0] : stops.at(-1)
  if (inside && at !== edge && !(at === root && (e.shiftKey || !to))) return
  e.preventDefault()
  to?.focus()
}

/** For a popover drawn at the end of the page, far from its button: opened by a key, the focus
 * moves in; Tab past either end goes back to the button. (Esc: `focusAnchor`.) */
export function usePopoverFocus(box: RefObject<HTMLElement | null>, anchor: () => HTMLElement | null | undefined) {
  useEffect(() => {
    const el = box.current
    const button = anchor()
    if (!el) return
    if (button && document.activeElement === button && byKey(button)) el.focus({ preventScroll: true })
    const key = (e: KeyboardEvent) => {
      if (e.key !== 'Tab' || e.defaultPrevented) return
      const stops = tabStops(el)
      const at = document.activeElement
      if (at !== (e.shiftKey ? stops[0] : stops.at(-1)) && !(at === el && (e.shiftKey || !stops.length))) return
      e.preventDefault()
      anchor()?.focus()
    }
    el.addEventListener('keydown', key)
    return () => el.removeEventListener('keydown', key)
    // (Once, as it opens.)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])
}

/** As usePopoverFocus, for a popover that's only part of a component: put it in the popover. */
export function PopoverFocus({ box, anchor }: { box: RefObject<HTMLElement | null>; anchor: () => HTMLElement | null | undefined }) {
  usePopoverFocus(box, anchor)
  return null
}

/** The focus back to a popover's button, if it was in the popover. */
export function focusAnchor(box: HTMLElement | null, anchor: HTMLElement | null | undefined) {
  if (box?.contains(document.activeElement)) anchor?.focus()
}

/** Whether the last press was a key, not a click. */
function byKey(el: HTMLElement): boolean {
  try {
    return el.matches(':focus-visible')
  } catch {
    return false
  }
}
