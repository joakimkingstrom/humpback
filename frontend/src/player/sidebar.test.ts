import { expect, it } from 'vitest'
import { inOrder, itemId, playedPin, refill, sections, withPlayed } from './sidebar'

it('keeps the sections in the saved order, each once, adding any new kind', () => {
  expect(sections(null).map((s) => s.id)).toEqual(['sessions', 'pinned', 'recent', 'radios', 'playlists'])
  const saved = sections([
    { id: 'playlists', shown: true, count: 3 },
    { id: 'pinned', shown: false, count: null },
    { id: 'playlists', shown: false, count: null },
  ])
  expect(saved.map((s) => [s.id, s.shown, s.count])).toEqual([
    ['playlists', true, 3],
    ['pinned', false, null],
    ['sessions', true, null],
    ['recent', true, 5],
    ['radios', true, null],
  ])
})

it('remembers albums, playlists and radios played (not tracks), newest first, once each', () => {
  const lists = [{ id: 4, name: 'Rainy Sunday', playlist_key: 900 }]
  const item = { album: 'Mezzanine', artist: 'Massive Attack', thumb: '/t/201' }
  const album = playedPin({ kind: 'album', key: 201, item_keys: [] }, null, item, 'Mezzanine', lists)!
  expect(album).toMatchObject({ kind: 'album', key: '201', title: 'Mezzanine', subtitle: 'Massive Attack' })
  const list = playedPin({ kind: 'playlist', key: 900, item_keys: [] }, null, item, 'Rainy Sunday', lists)!
  expect(itemId(list)).toBe('playlist:4')
  const radio = playedPin({ kind: 'songs', item_keys: [1] }, { id: 7, name: 'Sunday morning' }, item, null, lists)!
  expect(itemId(radio)).toBe('radio:7')
  expect(playedPin({ kind: 'songs', item_keys: [1, 2] }, null, item, 'x', lists)).toBeNull()
  expect(withPlayed(withPlayed([album, list], radio), album).map(itemId)).toEqual(['album:201', 'radio:7', 'playlist:4'])
})

it('puts playlists in the order they were dragged into, the rest after them as they came', () => {
  const lists = ['playlist:1', 'playlist:2', 'playlist:other:9', 'playlist:3'].map((id) => ({ id }))
  expect(inOrder(lists, ['playlist:3', 'playlist:1', 'playlist:gone']).map((x) => x.id)).toEqual([
    'playlist:3',
    'playlist:1',
    'playlist:2',
    'playlist:other:9',
  ])
})

it('puts the ones shown in their new order, the rest keeping their places among them', () => {
  // (radio:2 is pinned or taken off: not shown, so it stays second.)
  expect(refill(['radio:1', 'radio:2', 'radio:3', 'radio:4'], ['radio:4', 'radio:1', 'radio:3'])).toEqual([
    'radio:4',
    'radio:2',
    'radio:1',
    'radio:3',
  ])
  // One brought in from Pinned takes the place it had among them all.
  expect(refill(['radio:1', 'radio:2', 'radio:3'], ['radio:2', 'radio:3', 'radio:1'])).toEqual(['radio:2', 'radio:3', 'radio:1'])
})
