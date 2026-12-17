/**
 * The only code that runs inside the app's window. On your server's pages it gives Play the
 * bridge (`window.humpback.native`); on the app's own pages (the connect screen, the settings
 * window), the calls they need.
 *
 * Sandboxed: it can load nothing but Electron's own parts, so the channels' names are written
 * out here (preload.test.ts checks they match bridge.ts) and bridge.ts is only used for types.
 */
import { contextBridge, ipcRenderer } from 'electron'
import type { Command, History, NativeBridge, NowPlaying } from './bridge'
import type { SettingsChange, SettingsView } from './settingsScreen'

const CHANNEL = {
  nowPlaying: 'humpback:now-playing',
  command: 'humpback:command',
  connect: 'humpback:connect',
  connectInfo: 'humpback:connect-info',
  settingsView: 'humpback:settings-view',
  settingsChange: 'humpback:settings-change',
  settingsChanged: 'humpback:settings-changed',
  history: 'humpback:history',
  historyNow: 'humpback:history-now',
  handles: 'humpback:handles',
  awayPage: 'humpback:away-page',
  go: 'humpback:go',
}
const BRIDGE_VERSION = 2

// (The app's version comes in on the command line: the sandbox has no other way to read it.)
const app = process.argv.find((a) => a.startsWith('--humpback-app='))?.slice('--humpback-app='.length) ?? '0.0.0'
// (So does whether two fingers swipe between pages: read as the window opens.)
const twoFingerSwipe = !process.argv.includes('--humpback-swipe=0')

if (location.protocol === 'file:') {
  contextBridge.exposeInMainWorld('humpbackDesktop', {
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
  contextBridge.exposeInMainWorld('humpback', { native })
  // On a sign-in page away from your server (the app says which), the page's two-finger swipes
  // and a mouse's back and forward buttons go back and forward, as Play has them on its pages.
  void ipcRenderer.invoke(CHANNEL.awayPage).then((away: boolean) => {
    if (away) goByGestures((where) => ipcRenderer.send(CHANNEL.go, where))
  })
}

/** Two-finger swipes sideways (when macOS is set to them) and the fourth and fifth mouse
 * buttons, as Play takes them (frontend/src/appNavigation.ts): a gesture that starts sideways,
 * not a pinch, going 160 trackpad pixels. Fingers moving right go back. */
function goByGestures(go: (where: 'back' | 'forward') => void) {
  let gesture: {
    last: number
    across: number
    down: number
    pending: number
    to: 'back' | 'forward' | null
    sum: number
    gone: boolean
  } | null = null
  if (twoFingerSwipe)
    window.addEventListener(
      'wheel',
      (e) => {
        if (!gesture || e.timeStamp - gesture.last > 250)
          gesture = { last: e.timeStamp, across: 0, down: 0, pending: 0, to: null, sum: 0, gone: false }
        const g = gesture
        g.last = e.timeStamp
        const unit = e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? window.innerWidth : 1
        const dx = e.deltaX * unit
        if (g.to === null) {
          if (e.ctrlKey) return void (g.gone = true)
          g.across += Math.abs(dx)
          g.down += Math.abs(e.deltaY * unit)
          g.pending += dx
          if (g.across + g.down < 8) return
          if (g.across <= g.down * 1.5) return void (g.gone = true)
          g.to = g.pending < 0 ? 'back' : 'forward'
          g.sum = Math.abs(g.pending)
        } else g.sum = Math.max(0, g.sum + (g.to === 'back' ? -dx : dx))
        if (!g.gone && g.sum >= 160) {
          g.gone = true
          go(g.to)
        }
      },
      { passive: true },
    )
  window.addEventListener('mouseup', (e) => {
    if (e.button === 3 || e.button === 4) {
      e.preventDefault()
      go(e.button === 3 ? 'back' : 'forward')
    }
  })
}
