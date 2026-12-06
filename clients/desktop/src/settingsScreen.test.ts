import { describe, expect, it } from 'vitest'
import { DEFAULTS } from './settings'
import { settingsChange, settingsView } from './settingsScreen'

const state = { mac: true, version: '0.1.0', failed: [], recording: null, note: null, update: null }

describe('the settings window', () => {
  it('shows the shortcuts as the system shows keys', () => {
    const view = settingsView(DEFAULTS, state)
    expect(view.shortcuts[0]).toEqual({ action: 'play-pause', name: 'Play or pause', keys: '⌥⌘P', isDefault: true, taken: false })
    expect(settingsView(DEFAULTS, { ...state, mac: false }).shortcuts[1].keys).toBe('Ctrl+Alt+→')
  })

  it('marks what’s changed, turned off, or taken by another app', () => {
    const settings = {
      ...DEFAULTS,
      shortcuts: { ...DEFAULTS.shortcuts, next: 'Command+Alt+Right', previous: null, moar: 'Control+Shift+M' },
    }
    const rows = settingsView(settings, { ...state, failed: ['Control+Shift+M'] }).shortcuts
    const row = (action: string) => rows.find((r) => r.action === action)
    expect(row('next')).toMatchObject({ isDefault: true, taken: false })
    expect(row('previous')).toMatchObject({ keys: null, isDefault: false })
    expect(row('moar')).toMatchObject({ keys: '⌃⇧M', isDefault: false, taken: true })
  })

  it('takes only the changes it can ask for', () => {
    expect(settingsChange({ kind: 'toggle', setting: 'keepPlaying', on: false })).toEqual({
      kind: 'toggle',
      setting: 'keepPlaying',
      on: false,
    })
    expect(settingsChange({ kind: 'toggle', setting: 'server', on: true })).toBeNull()
    expect(settingsChange({ kind: 'toggle', setting: 'updates', on: 'yes' })).toBeNull()
    expect(settingsChange({ kind: 'record', action: 'rate-3' })).toEqual({ kind: 'record', action: 'rate-3' })
    expect(settingsChange({ kind: 'clear', action: 'constructor' })).toBeNull()
    expect(settingsChange({ kind: 'defaults', extra: 1 })).toEqual({ kind: 'defaults' })
    expect(settingsChange('defaults')).toBeNull()
    expect(settingsChange({ kind: 'eval' })).toBeNull()
  })
})
