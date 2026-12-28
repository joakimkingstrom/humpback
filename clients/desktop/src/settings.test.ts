import { mkdtempSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { DEFAULTS, loadSettings, onScreen, saveSettings } from './settings'

describe('settings', () => {
  const file = () => join(mkdtempSync(join(tmpdir(), 'humpback-')), 'settings.json')
  it('start as the defaults, and come back as saved', () => {
    const f = file()
    expect(loadSettings(f)).toEqual(DEFAULTS)
    saveSettings(f, { ...DEFAULTS, server: 'https://m.example', notifications: { track: false, paused: true } })
    expect(loadSettings(f)).toMatchObject({ server: 'https://m.example', notifications: { track: false, paused: true } })
  })
  it('fill in what an older file hasn’t got, and survive one that’s broken', () => {
    const f = file()
    writeFileSync(f, JSON.stringify({ server: 'https://m.example', shortcuts: { moar: null } }))
    const s = loadSettings(f)
    expect(s.shortcuts.moar).toBeNull()
    expect(s.shortcuts['play-pause']).toBe(DEFAULTS.shortcuts['play-pause'])
    expect(s.keepPlaying).toBe(true)
    writeFileSync(f, '{ not json')
    expect(loadSettings(f)).toEqual(DEFAULTS)
  })
  it('forget a window place that’s on no screen now', () => {
    const screens = [{ x: 0, y: 0, width: 1920, height: 1080 }]
    expect(onScreen({ x: 100, y: 50, width: 1200, height: 800, maximised: false }, screens)).toMatchObject({ x: 100, y: 50 })
    expect(onScreen({ x: 2500, y: 50, width: 1200, height: 800, maximised: false }, screens)).toEqual({
      width: 1200,
      height: 800,
      maximised: false,
    })
    expect(onScreen({ ...DEFAULTS.mini, x: 2500, y: 50 }, screens)).toEqual(DEFAULTS.mini)
  })
})
