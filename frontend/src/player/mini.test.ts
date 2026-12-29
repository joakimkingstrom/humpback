import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { PlayerState } from './engine'

/** Windows on the same channel, each with its own copy of the message (as a browser gives it:
 * what can't be copied throws). */
class Channel extends EventTarget {
  static all: Channel[] = []
  readonly name: string
  constructor(name: string) {
    super()
    this.name = name
    Channel.all.push(this)
  }
  postMessage(data: unknown) {
    const copy = structuredClone(data)
    for (const c of Channel.all) if (c !== this && c.name === this.name) c.dispatchEvent(new MessageEvent('message', { data: copy }))
  }
  close() {
    Channel.all = Channel.all.filter((c) => c !== this)
  }
}

/** The other window: what it hears, and says. */
function other(name: string) {
  const ch = new Channel(name)
  const heard: { type: string; [k: string]: unknown }[] = []
  ch.addEventListener('message', (e) => heard.push((e as MessageEvent).data as (typeof heard)[number]))
  return { heard, say: (m: unknown) => ch.postMessage(m), types: () => heard.map((m) => m.type) }
}

let stop: (() => void) | undefined
beforeEach(() => {
  vi.resetModules()
  vi.useFakeTimers()
  Channel.all = []
  localStorage.clear()
  sessionStorage.clear()
  vi.stubGlobal('BroadcastChannel', Channel)
})
afterEach(() => {
  stop?.()
  stop = undefined
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('the window that plays', () => {
  it('does what the mini window asks, and opens its pages', async () => {
    sessionStorage.setItem('humpback-mini-id', 'abc')
    const mini = await import('./mini')
    const { getPlayerState } = await import('./engine')
    const [go, saved] = [vi.fn(), vi.fn()]
    vi.spyOn(window, 'focus').mockImplementation(() => undefined)
    stop = mini.serveMini(go, saved)
    // (The id is this page's alone: a copy of the tab doesn't answer the same mini window.)
    expect(sessionStorage.getItem('humpback-mini-id')).toBeNull()
    const it = other('humpback-mini-abc')
    it.say({ type: 'hello', fresh: true })
    expect(it.types()).toEqual(['here'])
    expect(getPlayerState().repeat).toBe('off')
    it.say({ type: 'do', action: 'cycleRepeat', args: [] })
    expect(getPlayerState().repeat).not.toBe('off')
    it.say({ type: 'do', action: 'notOne', args: [] })
    it.say({ type: 'open', path: '/library/artists/1' })
    expect(go).toHaveBeenCalledWith('/library/artists/1')
    it.say({ type: 'saved' })
    expect(saved).toHaveBeenCalledOnce()
    // Reloading keeps the id, so the mini window is found again.
    window.dispatchEvent(new Event('pagehide'))
    expect(it.types()).toContain('gone')
    expect(sessionStorage.getItem('humpback-mini-id')).toBe('abc')
  })

  it('tells only the place when nothing else changed', async () => {
    const { news } = await import('./mini')
    const { getPlayerState } = await import('./engine')
    const own: PlayerState = { ...getPlayerState(), status: 'playing', position: 3 }
    const now = { own, shown: null, controlled: null, others: [] }
    expect(news(null, now).type).toBe('state')
    expect(news(now, { ...now, own: { ...own, position: 4 } })).toMatchObject({ type: 'at', own: 4, shown: null })
    expect(news(now, { ...now, own: { ...own, status: 'paused' } }).type).toBe('state')
    expect(news(now, { ...now, shown: own, controlled: 'phone' }).type).toBe('state')
    // (A note's button can't be sent, only its words.)
    const noted = news(now, { ...now, own: { ...own, note: 'Removed', noteAction: { label: 'Undo', run: () => undefined } } })
    expect(() => structuredClone(noted)).not.toThrow()
    expect(noted).toMatchObject({ state: { own: { noteAction: { label: 'Undo' } } } })
  })
})

describe('the mini window', () => {
  const follow = async () => {
    const mini = await import('./mini')
    const engine = await import('./engine')
    const playingOn = await import('./playingOn')
    const on = { ready: vi.fn(), saved: vi.fn(), gone: vi.fn() }
    const player = other('humpback-mini-abc')
    stop = mini.followPlayer('abc', on)
    const own: PlayerState = { ...engine.getPlayerState(), status: 'playing', position: 10, duration: 60 }
    const state = (more: object = {}) =>
      player.say({ type: 'state', state: { own: { ...own, ...more }, shown: null, controlled: null, others: [] }, sentAt: Date.now() })
    return { mini, engine, playingOn, on, player, state }
  }

  it('shows what the other plays, moving on between words, and asks it for every press', async () => {
    const { engine, playingOn, on, player, state } = await follow()
    expect(player.heard).toEqual([{ type: 'hello', fresh: true }])
    state()
    expect(on.ready).toHaveBeenCalledOnce()
    vi.advanceTimersByTime(1000)
    expect(engine.getPlayerState().position).toBeCloseTo(11)
    engine.cycleRepeat()
    playingOn.toggle()
    playingOn.seek(30)
    expect(player.heard.filter((m) => m.type === 'do').map((m) => [m.action, m.args])).toEqual([
      ['cycleRepeat', []],
      ['toggle', []],
      ['seek', [30]],
    ])
    // (Nothing was done here.)
    expect(engine.getPlayerState().repeat).toBe('off')
  })

  it('keeps what a note’s button does where it was asked for', async () => {
    const { engine, player, state } = await follow()
    state()
    const undo = vi.fn()
    engine.showNote('Removed', { label: 'Undo', run: undo })
    expect(player.heard.at(-1)).toMatchObject({ action: 'showNote', args: ['Removed', 'Undo'] })
    state({ note: 'Removed', noteAction: { label: 'Undo' } })
    engine.getPlayerState().noteAction?.run()
    expect(player.heard.at(-1)).toEqual({ type: 'note-action' })
    player.say({ type: 'note-action' })
    expect(undo).toHaveBeenCalledOnce()
  })

  it('closes with the other, but stays over its reload', async () => {
    const { on, player, state } = await follow()
    state()
    player.say({ type: 'gone' })
    vi.advanceTimersByTime(2000)
    player.say({ type: 'here' })
    vi.advanceTimersByTime(6000)
    expect(on.gone).not.toHaveBeenCalled()
    player.say({ type: 'gone' })
    vi.advanceTimersByTime(8000)
    expect(on.gone).toHaveBeenCalled()
  })

  it('keeps its size, if it makes sense', async () => {
    const { keptBounds, keepBounds } = await import('./mini')
    expect(keptBounds()).toEqual({ w: 340, h: 624 })
    keepBounds()
    expect(keptBounds()).toMatchObject({ w: window.innerWidth, h: window.innerHeight })
    localStorage.setItem('humpback-mini-window', '{"w":3,"h":9}')
    expect(keptBounds()).toEqual({ w: 340, h: 624 })
  })
})
