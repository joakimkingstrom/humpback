/**
 * The only code that runs inside the app's window. On your server's pages it gives Play the
 * bridge (`window.plekstender.native`); on the app's own pages (the connect screen, the settings
 * window), the calls they need.
 *
 * Sandboxed: it can load nothing but Electron's own parts, so the channels' names are written
 * out here (preload.test.ts checks they match bridge.ts) and bridge.ts is only used for types.
 */
import { contextBridge, ipcRenderer } from 'electron'
import type { Command, History, NativeBridge, NowPlaying } from './bridge'
import type { SettingsChange, SettingsView } from './settingsScreen'

const CHANNEL = {
  nowPlaying: 'plekstender:now-playing',
  command: 'plekstender:command',
  connect: 'plekstender:connect',
  connectInfo: 'plekstender:connect-info',
  settingsView: 'plekstender:settings-view',
  settingsChange: 'plekstender:settings-change',
  settingsChanged: 'plekstender:settings-changed',
  history: 'plekstender:history',
  historyNow: 'plekstender:history-now',
  handles: 'plekstender:handles',
}
const BRIDGE_VERSION = 2

// (The app's version comes in on the command line: the sandbox has no other way to read it.)
const app = process.argv.find((a) => a.startsWith('--plekstender-app='))?.slice('--plekstender-app='.length) ?? '0.0.0'
// (So does whether two fingers swipe between pages: read as the window opens.)
const twoFingerSwipe = !process.argv.includes('--plekstender-swipe=0')

if (location.protocol === 'file:') {
  contextBridge.exposeInMainWorld('plekstenderDesktop', {
    /** Connect to the server at this address; resolves with an error message, or null once
     * the app is on its way there. */
    connect: (address: string): Promise<string | null> => ipcRenderer.invoke(CHANNEL.connect, address),
    /** The address saved and why the screen's showing (a first start, or the server didn't answer). */
    info: (): Promise<{ server: string | null; problem: string | null; app: string }> => ipcRenderer.invoke(CHANNEL.connectInfo),
    /** The settings window's: what to show, a change, and what to show after one. */
    settings: {
      view: (): Promise<SettingsView | null> => ipcRenderer.invoke(CHANNEL.settingsView),
      change: (change: SettingsChange): Promise<void> => ipcRenderer.invoke(CHANNEL.settingsChange, change),
      onView(listener: (view: SettingsView) => void) {
        ipcRenderer.on(CHANNEL.settingsChanged, (_: unknown, view: SettingsView) => listener(view))
      },
    },
  })
} else {
  const native: NativeBridge = {
    version: BRIDGE_VERSION,
    platform: process.platform as NativeBridge['platform'],
    app,
    nowPlaying: (now: NowPlaying | null) => ipcRenderer.send(CHANNEL.nowPlaying, now),
    onCommand(listener: (command: Command) => void) {
      const handler = (_: unknown, command: Command) => listener(command)
      ipcRenderer.on(CHANNEL.command, handler)
      return () => {
        ipcRenderer.removeListener(CHANNEL.command, handler)
      }
    },
    onHistory(listener: (history: History) => void) {
      const handler = (_: unknown, history: History) => listener(history)
      ipcRenderer.on(CHANNEL.history, handler)
      void ipcRenderer.invoke(CHANNEL.historyNow).then((history: History | null) => history && listener(history))
      return () => {
        ipcRenderer.removeListener(CHANNEL.history, handler)
      }
    },
    handles: (what: 'reload'[]) => ipcRenderer.send(CHANNEL.handles, what),
    twoFingerSwipe,
  }
  contextBridge.exposeInMainWorld('plekstender', { native })
}
