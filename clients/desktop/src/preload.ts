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
  colours: 'humpback:colours',
}
const BRIDGE_VERSION = 3

// (The app's version comes in on the command line: the sandbox has no other way to read it.)
const app = process.argv.find((a) => a.startsWith('--humpback-app='))?.slice('--humpback-app='.length) ?? '0.0.0'
// (So does whether two fingers swipe between pages: read as the window opens.)
const twoFingerSwipe = !process.argv.includes('--humpback-swipe=0')
// (And the window's own title bar: the room its buttons take, and a usual title bar's height.)
const bar = process.argv
  .find((a) => a.startsWith('--humpback-bar='))
  ?.slice('--humpback-bar='.length)
  .split(',')
  .map(Number)
const titleBar = bar && bar.length === 3 && bar.every(Number.isFinite) ? { left: bar[0], right: bar[1], height: bar[2] } : null

/** Until Play says it draws the title bar (as its header), any page gets a strip at the top to
 * drag the window by, and the window buttons' strip (on Windows and Linux) takes its colours. */
let playBar = false
function plainBar() {
  if (!titleBar || playBar || document.getElementById('humpback-title-bar')) return
  const strip = document.createElement('div')
  strip.id = 'humpback-title-bar'
  strip.setAttribute('aria-hidden', 'true')
  strip.style.cssText = `position:fixed;inset:0 0 auto 0;height:${titleBar.height}px;z-index:2147483647;-webkit-app-region:drag;app-region:drag`
  document.documentElement.append(strip)
  document.documentElement.classList.add('humpback-bar')
  ipcRenderer.send(CHANNEL.colours, pageColours())
}

/** The page's own colours: its body's, or the page's, or white with black text. */
function pageColours() {
  const solid = (c: string) => c && c !== 'transparent' && !/^rgba\(.*,\s*0\)$/.test(c)
  const [body, page] = [getComputedStyle(document.body), getComputedStyle(document.documentElement)]
  return {
    background: [body.backgroundColor, page.backgroundColor].find(solid) ?? 'rgb(255, 255, 255)',
    text: [body.color, page.color].find(solid) ?? 'rgb(0, 0, 0)',
  }
}

if (titleBar) {
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', plainBar, { once: true })
  else plainBar()
}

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
    handles(what: ('reload' | 'titlebar')[]) {
      if (titleBar && Array.isArray(what) && what.includes('titlebar')) {
        playBar = true
        document.getElementById('humpback-title-bar')?.remove()
        document.documentElement.classList.remove('humpback-bar')
      }
      ipcRenderer.send(CHANNEL.handles, what)
    },
    twoFingerSwipe,
    titleBar: titleBar && { left: titleBar.left, right: titleBar.right },
    colours: (colours: { background: string; text: string }) => ipcRenderer.send(CHANNEL.colours, colours),
  }
  contextBridge.exposeInMainWorld('humpback', { native })
}
