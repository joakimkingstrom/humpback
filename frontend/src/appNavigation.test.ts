import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { buttonTo, connectAppNavigation, keysAreTaken, keyTo, SWIPE_DISTANCE, swipeTracker, type Swipe } from './appNavigation'

const press = (key: string, mods: Partial<Record<'metaKey' | 'altKey' | 'ctrlKey' | 'shiftKey', boolean>> = {}) => ({
  key,
  metaKey: false,
  altKey: false,
  ctrlKey: false,
  shiftKey: false,
  ...mods,
})

describe('the keys', () => {
  it('are ⌘← and ⌘→ on a Mac', () => {
    expect(keyTo(press('ArrowLeft', { metaKey: true }), true)).toBe('back')
    expect(keyTo(press('ArrowRight', { metaKey: true }), true)).toBe('forward')
    expect(keyTo(press('ArrowLeft', { altKey: true }), true)).toBeNull() // (a word left)
  })
  it('are Alt+← and Alt+→ elsewhere', () => {
    expect(keyTo(press('ArrowLeft', { altKey: true }), false)).toBe('back')
    expect(keyTo(press('ArrowRight', { altKey: true }), false)).toBe('forward')
    expect(keyTo(press('ArrowLeft', { metaKey: true }), false)).toBeNull()
  })
  it('include a keyboard’s own Back and Forward', () => {
    expect(keyTo(press('BrowserBack'), true)).toBe('back')
    expect(keyTo(press('BrowserForward'), false)).toBe('forward')
  })
  it('leave arrows alone otherwise (Play’s own shortcuts use some)', () => {
    expect(keyTo(press('ArrowLeft'), true)).toBeNull()
    expect(keyTo(press('ArrowLeft', { metaKey: true, shiftKey: true }), true)).toBeNull()
    expect(keyTo(press('ArrowRight', { altKey: true, ctrlKey: true }), false)).toBeNull()
  })
  it('belong to fields and sliders while they have the focus', () => {
    const field = document.createElement('input')
    const box = document.createElement('input')
    box.type = 'checkbox'
    const slider = document.createElement('div')
    slider.setAttribute('role', 'slider')
    expect(keysAreTaken(field)).toBe(true)
    expect(keysAreTaken(document.createElement('textarea'))).toBe(true)
    expect(keysAreTaken(slider)).toBe(true)
    expect(keysAreTaken(box)).toBe(false)
    expect(keysAreTaken(document.createElement('button'))).toBe(false)
  })
})

it('a mouse’s fourth and fifth buttons go back and forward', () => {
  expect(buttonTo(3)).toBe('back')
  expect(buttonTo(4)).toBe('forward')
  expect(buttonTo(0)).toBeNull()
  expect(buttonTo(1)).toBeNull()
})

describe('a two-finger swipe', () => {
  beforeEach(() => vi.useFakeTimers())
  afterEach(() => vi.useRealTimers())

  function tracker() {
    const seen: Swipe[] = []
    const went: string[] = []
    const feed = swipeTracker(
      (s) => seen.push(s),
      (w) => went.push(w),
    )
    let t = 0
    const wheel = (deltaX: number, deltaY = 0, extra: { ctrlKey?: boolean; defaultPrevented?: boolean; sideways?: boolean } = {}) => {
      t += 16
      feed(
        { deltaX, deltaY, deltaMode: 0, ctrlKey: extra.ctrlKey ?? false, timeStamp: t, defaultPrevented: extra.defaultPrevented ?? false },
        extra.sideways ?? false,
      )
    }
    return { seen, went, wheel }
  }

  it('goes back with the fingers moving right, once, with the arrow filling', () => {
    const { seen, went, wheel } = tracker()
    for (let i = 0; i < 20; i++) wheel(-20)
    expect(went).toEqual(['back'])
    expect(seen.at(-1)).toEqual({ to: 'back', progress: 1 })
    const progress = seen.filter(Boolean).map((s) => s!.progress)
    expect(progress).toEqual([...progress].sort((a, b) => a - b))
    vi.advanceTimersByTime(300)
    expect(seen.at(-1)).toBeNull()
  })

  it('goes forward the other way', () => {
    const { went, wheel } = tracker()
    for (let i = 0; i < 20; i++) wheel(20)
    expect(went).toEqual(['forward'])
  })

  it('doesn’t go if it stops short, or turns back', () => {
    const { went, seen, wheel } = tracker()
    for (let i = 0; i < 4; i++) wheel(-20)
    for (let i = 0; i < 4; i++) wheel(20)
    expect(went).toEqual([])
    expect(seen.at(-1)).toEqual({ to: 'back', progress: 0 })
    vi.advanceTimersByTime(300)
    expect(seen.at(-1)).toBeNull()
  })

  it('isn’t a scroll down, a pinch, or a swipe something else took', () => {
    const down = tracker()
    for (let i = 0; i < 30; i++) down.wheel(-6, 20)
    expect(down.went).toEqual([])

    const pinch = tracker()
    for (let i = 0; i < 30; i++) pinch.wheel(-20, 0, { ctrlKey: true })
    expect(pinch.went).toEqual([])

    const taken = tracker()
    for (let i = 0; i < 30; i++) taken.wheel(-20, 0, { defaultPrevented: true })
    expect(taken.went).toEqual([])
  })

  it('isn’t on something that scrolls sideways itself', () => {
    const { went, wheel } = tracker()
    for (let i = 0; i < 30; i++) wheel(-20, 0, { sideways: true })
    expect(went).toEqual([])
  })

  it('starts again after a pause', () => {
    const { went, wheel } = tracker()
    for (let i = 0; i < 30; i++) wheel(-20)
    vi.advanceTimersByTime(300)
    for (let i = 0; i < 30; i++) wheel(-20)
    expect(went).toEqual(['back', 'back'])
    expect(SWIPE_DISTANCE).toBeLessThan(30 * 20)
  })
})

describe('in the desktop app', () => {
  let stop = () => undefined as void
  afterEach(() => stop())

  it('goes back and forward from the keys and the mouse, but not from a field', () => {
    const back = vi.spyOn(window.history, 'back').mockImplementation(() => undefined)
    const forward = vi.spyOn(window.history, 'forward').mockImplementation(() => undefined)
    stop = connectAppNavigation({ platform: 'darwin', version: 2, onHistory: () => () => undefined, twoFingerSwipe: true })
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowLeft', metaKey: true }))
    window.dispatchEvent(new MouseEvent('mouseup', { button: 4 }))
    const field = document.createElement('input')
    document.body.append(field)
    field.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowLeft', metaKey: true, bubbles: true }))
    field.remove()
    expect(back).toHaveBeenCalledTimes(1)
    expect(forward).toHaveBeenCalledTimes(1)
  })
})
