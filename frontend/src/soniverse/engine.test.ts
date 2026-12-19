import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { prepare } from './colours'
import { centreMost, SoniverseMap } from './engine'
import { fakeCanvas } from './testCanvas'

// Five artists in a row along x (A to E), and one off to the side (F), who sounds like A.
const DATA = {
  state: 'ready' as const,
  missing: 0,
  artists: [
    { key: 10, name: 'A', x: 0, genre: 'rock', style: 'Indie Rock', near: [20, 60] },
    { key: 20, name: 'B', x: 0.2, genre: 'rock', style: 'Indie Rock', near: [10] },
    { key: 30, name: 'C', x: 0.4, genre: 'rock', style: 'Punk', near: [20] },
    { key: 40, name: 'D', x: 0.6, genre: 'pop', style: null, near: [30] },
    { key: 50, name: 'E', x: 0.8, genre: 'jazz', style: 'Bop', near: [40, 999] },
    { key: 60, name: 'F', x: 0, genre: 'what', style: null, near: [10], side: 0.7 },
  ].map((a) => ({ ...a, tracks: 3, p3: [a.x, a.side ?? 0, 0], p2: [a.x, a.side ?? 0], crowd3: 0.5, crowd2: 0.5 })),
}

beforeEach(fakeCanvas)
afterEach(() => vi.restoreAllMocks())

describe('the soniverse', () => {
  it('finds the artist most at the centre, of those shown', () => {
    const { artists } = prepare(DATA)
    expect(artists[centreMost(artists, new Set(), '3d')].name).toBe('C')
    expect(artists[centreMost(artists, new Set(), '2d')].name).toBe('C')
    // (Without jazz, the middle moves towards A: B's nearer.)
    expect(artists[centreMost(artists, new Set([artists[4].gi]), '3d')].name).toBe('B')
    expect(centreMost(artists, new Set(artists.map((a) => a.gi)), '3d')).toBe(-1)
  })

  it('takes the server’s artists, their genres and styles, and who they sound like', () => {
    const { artists, genres } = prepare(DATA)
    expect(artists.map((a) => genres[a.gi].key)).toEqual(['rock', 'rock', 'rock', 'pop', 'jazz', 'other'])
    // (Styles by how many artists have them: Indie Rock first in Rock.)
    expect(genres[0].styles).toEqual(['Indie Rock', 'Punk'])
    expect(artists.map((a) => a.si)).toEqual([0, 0, 1, 0, 0, 0])
    // Neighbours as places in the list; ones not on the map left out.
    expect(artists[0].near).toEqual([1, 5])
    expect(artists[4].near).toEqual([3])
    expect(genres.map((g) => g.count)).toEqual([3, 1, 0, 0, 0, 1, 0, 0, 1])
  })

  it('chooses one, several, and the artists on the way', () => {
    const { artists, genres } = prepare(DATA)
    const map = new SoniverseMap(document.createElement('canvas'))
    const said = vi.fn()
    map.onChoice = said
    map.setData(artists, genres)
    map.select(0)
    expect([map.sel, map.picked]).toEqual([0, [0]])
    // ⌘-click: another; the ones that sound like them come along, after who brought them.
    map.toggle(4)
    expect(map.picked).toEqual([0, 4])
    expect(map.everyone()).toEqual([0, 1, 5, 4, 3])
    expect(map.similarCount()).toBe(3)
    map.setWithSimilar(false)
    expect(map.everyone()).toEqual([0, 4])
    map.setWithSimilar(true)
    // Shift-click: from the first to this one, everyone on the line between, in order.
    map.select(0)
    map.between(2)
    expect(map.picked).toEqual([0, 1, 2])
    expect(map.paths).toEqual([{ a: 0, b: 2, way: [0, 1, 2] }])
    // Shift-⌘-click goes on from there.
    map.between(4, true)
    expect(map.picked).toEqual([0, 1, 2, 3, 4])
    expect(map.paths.map((p) => [p.a, p.b])).toEqual([
      [0, 2],
      [2, 4],
    ])
    // Hiding a genre takes its artists out of the choice.
    map.setHidden(new Set([5]))
    expect(map.picked).toEqual([0, 1, 2, 3])
    map.select(-1)
    expect(map.picked).toEqual([])
    expect(said).toHaveBeenCalled()
    map.destroy()
  })

  it('zooms with two fingers, moves with them, and zooms in on a double tap', () => {
    const { artists, genres } = prepare(DATA)
    const canvas = document.createElement('canvas')
    const map = new SoniverseMap(canvas)
    map.setData(artists, genres)
    map.setView('2d')
    const cam = () => ({ ...(map as unknown as { cam2: { x: number; y: number; s: number } }).cam2 })
    const finger = (type: string, id: number, x: number, y: number) =>
      canvas.dispatchEvent(
        Object.assign(new MouseEvent(type, { clientX: x, clientY: y, button: 0, bubbles: true }), { pointerId: id, pointerType: 'touch' }),
      )
    const start = cam()
    // Spread apart: twice as far, twice as close in.
    finger('pointerdown', 1, 100, 100)
    finger('pointerdown', 2, 200, 100)
    finger('pointermove', 2, 300, 100)
    expect(cam().s).toBeCloseTo(start.s * 2)
    // Moved together: the map moves with them, as close in as it was.
    const before = cam()
    finger('pointermove', 1, 150, 150)
    finger('pointermove', 2, 350, 150)
    expect(cam().s).toBeCloseTo(before.s)
    expect(cam().y).not.toBeCloseTo(before.y)
    finger('pointerup', 1, 150, 150)
    finger('pointerup', 2, 350, 150)
    // (Lifting them chose nothing.)
    expect(map.sel).toBe(-1)
    // Two taps, quickly, where there's no artist: twice as close in.
    const zoomed = cam().s
    for (let tap = 0; tap < 2; tap++) {
      finger('pointerdown', 3, 600, 600)
      finger('pointerup', 3, 600, 600)
    }
    expect(cam().s).toBeCloseTo(zoomed * 2)
  })
})
