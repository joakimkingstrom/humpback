import { describe, expect, it } from 'vitest'
import { DEFAULTS } from './settings'
import { settingsChange, settingsView } from './settingsScreen'

const state = { mac: true, version: '0.1.0', failed: [], recording: null, note: null, update: null }

describe('the settings window', () => {
  it('shows the shortcuts as the system shows keys', () => {
    const view = settingsView(DEFAULTS, state)
    expect(view.shortcuts[0]).toEqual({ action: 'play-pause', name: 'Play or pause', keys: null, isDefault: true, taken: false })
    expect(view.shortcuts[3]).toEqual({ action: 'moar', name: 'MOAR!', keys: '⌥⌘M', isDefault: true, taken: false })
    expect(settingsView(DEFAULTS, { ...state, mac: false }).shortcuts[4].keys).toBe('Ctrl+Alt+1')
  })

  it('marks what’s changed, turned off, or taken by another app', () => {
    const settings = {
      ...DEFAULTS,
      shortcuts: { ...DEFAULTS.shortcuts, 'rate-1': 'Command+Alt+1', next: 'Command+Alt+Right', moar: null, 'rate-2': 'Control+Shift+M' },
    }
    const rows = settingsView(settings, { ...state, failed: ['Control+Shift+M'] }).shortcuts
    const row = (action: string) => rows.find((r) => r.action === action)
    expect(row('rate-1')).toMatchObject({ isDefault: true, taken: false })
    expect(row('next')).toMatchObject({ keys: '⌥⌘→', isDefault: false })
    expect(row('previous')).toMatchObject({ keys: null, isDefault: true })
    expect(row('moar')).toMatchObject({ keys: null, isDefault: false })
    expect(row('rate-2')).toMatchObject({ keys: '⌃⇧M', isDefault: false, taken: true })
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
