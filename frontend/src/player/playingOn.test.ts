import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '../api/client'
import type { CommandAnswer, OtherPlayer } from '../api/player'

// The line (player/commands.ts), as the test says it.
const line = vi.hoisted(() => {
  const listeners = new Set<() => void>()
  const state = {
    list: [] as OtherPlayer[],
    heard: 0,
    answer: null as ((a: CommandAnswer) => void) | null,
    set(list: OtherPlayer[]) {
      state.list = list
      for (const l of listeners) l()
    },
    listeners,
  }
  return state
})
vi.mock('./commands', () => ({
  heardAt: () => line.heard,
  lineLibrary: () => 1,
  onCommandAnswer: (l: (a: CommandAnswer) => void) => {
    line.answer = l
    return () => undefined
  },
  onRated: () => () => undefined,
  otherPlayers: () => line.list,
  subscribeOtherPlayers: (l: () => void) => {
    line.listeners.add(l)
    return () => line.listeners.delete(l)
  },
  useOtherPlayers: () => line.list,
}))

const api = vi.hoisted(() => {
  const queue = (queue_id: number) => ({ queue_id, version: 1, items: [{ item_id: queue_id * 10, item_key: 1 }], selected_item_id: null })
  return {
    sendCommand: vi.fn<(...args: unknown[]) => Promise<unknown>>(async () => ({})),
    createQueue: vi.fn<(...args: unknown[]) => Promise<unknown>>(async () => queue(30)),
    addToQueue: vi.fn<(...args: unknown[]) => Promise<unknown>>(async () => ({ ...queue(7), version: 4 })),
  }
})
vi.mock('../api/player', async (original) => ({
  ...(await original<object>()),
  sendCommand: api.sendCommand,
  createQueue: api.createQueue,
  addToQueue: api.addToQueue,
}))

// This player (player/engine.ts), as far as these use it.
const here = vi.hoisted(() => {
  const listeners = new Set<() => void>()
  return {
    state: { queueId: 9 as number | null, status: 'playing', libraryId: 1, volume: 1, muted: false, position: 0 } as Record<
      string,
      unknown
    >,
    listeners,
    toggle: vi.fn(),
    next: vi.fn(),
    seek: vi.fn(),
    setVolume: vi.fn(),
    showNote: vi.fn(),
    showError: vi.fn(),
    carryOn: vi.fn<(...args: unknown[]) => Promise<boolean>>(async () => true),
    start: vi.fn<(...args: unknown[]) => Promise<void>>(async () => undefined),
    queueSongs: vi.fn<(...args: unknown[]) => Promise<void>>(async () => undefined),
    current: vi.fn(() => ({ item_id: 90 })),
    playingTime: vi.fn(() => 42.5),
  }
})
vi.mock('./engine', async (original) => ({
  ...(await original<object>()),
  toggle: here.toggle,
  next: here.next,
  seek: here.seek,
  setVolume: here.setVolume,
  showNote: here.showNote,
  showError: here.showError,
  carryOn: here.carryOn,
  start: here.start,
  queueSongs: here.queueSongs,
  current: here.current,
  playingTime: here.playingTime,
  getPlayerState: () => here.state,
  subscribePlayer: (l: () => void) => {
    here.listeners.add(l)
    return () => here.listeners.delete(l)
  },
}))

const on = await import('./playingOn')

const mac = (more: Partial<OtherPlayer> = {}): OtherPlayer =>
  ({
    player: 'mac',
    client: 'Humpback on Studio Mac',
    kind: 'desktop',
    there: true,
    state: 'playing',
    playing: true,
    can_start: true,
    volume: 0.8,
    muted: false,
    queue_id: 7,
    queue_version: 3,
    item_id: 70,
    item_key: 700,
    title: 'Lighthouse',
    artist: 'Saltwater Choir',
    album: 'Low Tide Songs',
    thumb: null,
    position_ms: 60_000,
    duration_ms: 235_000,
    reported_at: '2026-12-24T10:00:00Z',
    ...more,
  }) as OtherPlayer

const told = () => api.sendCommand.mock.calls.map((c) => c[2])

beforeEach(() => {
  api.sendCommand.mockClear()
  api.sendCommand.mockImplementation(async () => ({}))
  for (const f of [here.toggle, here.next, here.seek, here.setVolume, here.showNote, here.carryOn, here.start, here.queueSongs])
    f.mockClear()
  api.createQueue.mockClear()
  api.addToQueue.mockClear()
  line.heard = Date.now()
  line.set([mac()])
  on.control(null)
})
afterEach(() => {
  vi.useRealTimers()
})

describe('playing on another player', () => {
  it('names players for people', () => {
    expect(on.nameOf({ client: 'Humpback on Studio Mac' })).toBe('Studio Mac')
    expect(on.nameOf({ client: 'Firefox · macOS' })).toBe('Firefox on macOS')
    expect(on.nameOf({ client: 'Humpback iOS v. 0.5' })).toBe('The iPhone app')
  })

  it('with none chosen, the controls are this player’s', () => {
    on.toggle()
    on.setVolume(0.5)
    expect(here.toggle).toHaveBeenCalled()
    expect(here.setVolume).toHaveBeenCalledWith(0.5)
    expect(api.sendCommand).not.toHaveBeenCalled()
  })

  it('chosen: each control tells it, and what was pressed shows at once', async () => {
    on.control('mac')
    on.toggle()
    on.setVolume(0.4)
    on.seek(30)
    on.jumpTo(71)
    on.next()
    await vi.waitFor(() => expect(api.sendCommand).toHaveBeenCalledTimes(5))
    expect(api.sendCommand.mock.calls[0].slice(0, 2)).toEqual([1, 'mac'])
    expect(told()).toEqual([
      { command: 'pause' },
      { command: 'volume', level: 0.4, muted: false },
      { command: 'seek', ms: 30_000 },
      { command: 'jump', item_id: 71 },
      { command: 'next' },
    ])
    const shown = on.getShownPlayer()
    expect([shown.status, shown.volume, Math.round(shown.position)]).toEqual(['paused', 0.4, 30])
    expect(here.toggle).not.toHaveBeenCalled()
    // (Once it's said what it did, that's what shows.)
    line.heard = Date.now() + 1
    line.set([mac({ playing: false, state: 'paused', volume: 0.4, position_ms: 31_000 })])
    expect(on.getShownPlayer().position).toBe(31)
  })

  it('shows another player’s state: its place counted on while it plays', () => {
    const own = { ...here.state, note: 'A word', items: [], index: -1 } as never
    const now = Date.now()
    line.heard = now - 5_000
    const shown = on.shownState(own, mac(), 1, null, now)
    expect(shown.status).toBe('playing')
    expect(shown.position).toBeCloseTo(65, 1)
    expect(shown.duration).toBe(235)
    // (Until its queue comes: the track on its own.)
    expect(shown.items.map((x) => x.title)).toEqual(['Lighthouse'])
    expect(shown.index).toBe(0)
    expect(shown.queueId).toBe(7)
    // (This player's words show with it.)
    expect(shown.note).toBe('A word')
    expect(on.shownState(own, mac({ playing: false, state: 'paused' }), 1, null, now).position).toBe(60)
  })

  it('one that has closed: says so, and the controls are this player’s again', async () => {
    api.sendCommand.mockRejectedValueOnce(new ApiError(409, 'That player isn’t open.'))
    on.control('mac')
    on.next()
    await vi.waitFor(() => expect(on.controlling()).toBeNull())
    expect(here.showNote).toHaveBeenCalledWith('Studio Mac isn’t open any more')
  })

  it('moves the music there: from this place, playing, and controls it', async () => {
    const mine = line.list[0]
    await on.moveMusicTo(mine)
    expect(told()).toEqual([{ command: 'carry_on', queue_id: 9, item_id: 90, ms: 42_500, playing: true }])
    expect(on.controlling()).toBe('mac')
  })

  it('moves the music here: from its place, taking over from it', async () => {
    on.control('mac')
    line.heard = Date.now() - 2_000
    await on.moveMusicHere(mac())
    expect(on.controlling()).toBeNull()
    const [libraryId, queueId, itemId, at, from] = here.carryOn.mock.calls[0]
    expect([libraryId, queueId, itemId, from]).toEqual([1, 7, 70, 'mac'])
    expect(at).toBeGreaterThanOrEqual(62)
  })

  it('says why, when the other couldn’t do as told', () => {
    const off = on.followChosen()
    line.answer?.({ id: 3, player: 'mac', command: 'play', failed: 'needs a click' })
    expect(here.showNote).toHaveBeenCalledWith('Click once in Studio Mac first: a browser can’t start playing until you do')
    expect(on.failedNote('nothing loaded', 'Studio Mac')).toBe('Nothing’s loaded on Studio Mac. Move the music there instead.')
    off()
  })

  it('lets go when it closes (not while its line opens again, nor when something starts here)', () => {
    vi.useFakeTimers()
    const off = on.followChosen()
    on.control('mac')
    // (Its line opening again: gone for a moment.)
    line.set([mac({ there: false })])
    vi.advanceTimersByTime(3_000)
    line.set([mac()])
    vi.advanceTimersByTime(10_000)
    expect(on.controlling()).toBe('mac')
    // Closed.
    line.set([mac({ there: false })])
    vi.advanceTimersByTime(9_000)
    expect(on.controlling()).toBeNull()
    expect(here.showNote).toHaveBeenCalledWith('Studio Mac closed')
    // (Something new here, a carry-on, say: it's still the one the controls are for.)
    on.control('mac')
    here.state = { ...here.state, queueId: 12 }
    for (const l of here.listeners) l()
    expect(on.controlling()).toBe('mac')
    here.state = { ...here.state, queueId: 9 }
    off()
  })

  it('with none chosen, what starts something plays it here', async () => {
    await on.start(1, { kind: 'album', key: 5 }, 'Low Tide Songs')
    await on.queueSongs(1, [11], 'next')
    expect(here.start).toHaveBeenCalledWith(1, { kind: 'album', key: 5 }, 'Low Tide Songs')
    expect(here.queueSongs).toHaveBeenCalledWith(1, [11], 'next', null)
    expect(api.sendCommand).not.toHaveBeenCalled()
  })

  it('chosen: it plays there, and what plays here plays on', async () => {
    on.control('mac')
    await on.start(1, { kind: 'album', key: 5 }, 'Low Tide Songs')
    expect(api.createQueue).toHaveBeenCalledWith(1, { kind: 'album', key: 5 })
    expect(told()).toEqual([{ command: 'carry_on', queue_id: 30, item_id: 300, ms: 0, playing: true, moved: false }])
    expect(here.start).not.toHaveBeenCalled()
    // (A station's queue is made as one.)
    await on.startItemRadio(1, 'artist', 8, 'Saltwater Choir')
    expect(api.createQueue.mock.calls[1][1]).toMatchObject({ kind: 'station', station: { name: 'Saltwater Choir radio' } })
    expect(on.controlling()).toBe('mac')
  })

  it('chosen: Play next goes into its queue, right after its track', async () => {
    on.control('mac')
    await on.queueSongs(1, [11, 12], 'next')
    expect(api.addToQueue).toHaveBeenCalledWith(1, 7, [11, 12], 70)
    expect(told()).toEqual([{ command: 'queue', queue_id: 7, version: 4 }])
    // (With nothing loaded there, they play.)
    line.set([mac({ queue_id: null, item_id: null, item_key: null })])
    await on.queueSongs(1, [11], 'end')
    expect(told()[1]).toMatchObject({ command: 'carry_on', queue_id: 30, moved: false })
  })

  it('Play on…: plays it on the one picked, and controls it', async () => {
    await on.playOn('mac', () => on.start(1, { kind: 'song', key: 3 } as never))
    expect(on.controlling()).toBe('mac')
    expect(told()[0]).toMatchObject({ command: 'carry_on', moved: false })
    await on.playOn(null, () => on.start(1, { kind: 'song', key: 3 } as never))
    expect(on.controlling()).toBeNull()
    expect(here.start).toHaveBeenCalledTimes(1)
  })
})

describe('a rating given elsewhere', () => {
  it("changes the track's rating in the other player's queue, as read here", () => {
    const q = {
      queue_id: 7,
      version: 2,
      items: [
        { item_id: 1, item_key: 40, user_rating: null },
        { item_id: 2, item_key: 41, user_rating: 6 },
      ],
    } as never
    const rated = on.withRating(q, { item_key: 41, user_rating: 9 }) as { items: { item_key: number; user_rating: number | null }[] }
    expect(rated.items.map((x) => [x.item_key, x.user_rating])).toEqual([
      [40, null],
      [41, 9],
    ])
    // (Not in this part of the queue: the same queue, read again as it is.)
    expect(on.withRating(q, { item_key: 99, user_rating: 2 })).toBe(q)
  })
})
