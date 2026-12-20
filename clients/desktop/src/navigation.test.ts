import { describe, expect, it } from 'vitest'
import { handledFrom, reloadAction, shouldClearHistory, swipeTo, twoFingerSwipe } from './navigation'

describe('Reload', () => {
  it('asks Play when Play says it can, however full', () => {
    expect(reloadAction(true, false)).toBe('play')
    expect(reloadAction(true, true)).toBe('play')
  })
  it('reloads the page otherwise', () => {
    expect(reloadAction(false, false)).toBe('reload')
    expect(reloadAction(false, true)).toBe('reload-ignoring-cache')
  })
})

describe('two-finger swipes', () => {
  it('follow macOS’s setting', () => {
    expect(twoFingerSwipe('darwin', () => '1')).toBe(true)
    expect(twoFingerSwipe('darwin', () => '0')).toBe(false)
  })
  it('are on when the setting was never changed (as macOS comes)', () => {
    expect(twoFingerSwipe('darwin', () => '')).toBe(true)
  })
  it('are on elsewhere', () => {
    expect(twoFingerSwipe('win32', () => '0')).toBe(true)
    expect(twoFingerSwipe('linux', () => '')).toBe(true)
  })
})

describe('three-finger swipes', () => {
  it('go back to the right and forward to the left', () => {
    expect(swipeTo('right')).toBe('back')
    expect(swipeTo('left')).toBe('forward')
    expect(swipeTo('up')).toBeNull()
  })
})

describe('the history after connecting', () => {
  const onServer = (url: string) => url.startsWith('https://music.example.com/')
  it('forgets the connect screen once Play is there', () => {
    expect(
      shouldClearHistory(['file:///app/connect/index.html', 'https://music.example.com/play'], 'https://music.example.com/play', onServer),
    ).toBe(true)
  })
  it('is left alone otherwise', () => {
    expect(
      shouldClearHistory(
        ['https://music.example.com/play', 'https://music.example.com/albums'],
        'https://music.example.com/albums',
        onServer,
      ),
    ).toBe(false)
    expect(shouldClearHistory(['file:///app/connect/index.html'], 'file:///app/connect/index.html', onServer)).toBe(false)
  })
})

describe('what Play handles', () => {
  it('keeps only what the app knows', () => {
    expect([...handledFrom(['reload', 'dance'])]).toEqual(['reload'])
    expect([...handledFrom(['titlebar', 'reload'])]).toEqual(['reload', 'titlebar'])
    expect([...handledFrom(['undo-rating'])]).toEqual(['undo-rating'])
    expect(handledFrom('reload').size).toBe(0)
    expect(handledFrom(null).size).toBe(0)
  })
})
