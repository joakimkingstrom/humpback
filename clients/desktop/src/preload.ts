/**
 * The only code that runs inside the app's window. On your server's pages it gives Play the
 * bridge (`window.humpback.native`); on the app's own pages (the connect screen, the settings
 * window), the calls they need.
 *
 * Sandboxed: it can load nothing but Electron's own parts, so the channels' names are written
 * out here (preload.test.ts checks they match bridge.ts) and bridge.ts is only used for types.
 */
import { contextBridge, ipcRenderer } from 'electron'
import type {
  BrowserSignIn,
  CastEvent,
  CastTarget,
  CastTrack,
  Command,
  Handled,
  History,
  MiniLook,
  NativeBridge,
  NowPlaying,
} from './bridge'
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
  signInBrowser: 'humpback:sign-in-browser',
  cancelSignIn: 'humpback:cancel-sign-in',
  accessSeen: 'humpback:access-seen',
  awayPage: 'humpback:away-page',
  go: 'humpback:go',
  openLink: 'humpback:open-link',
  miniOpen: 'humpback:mini-open',
  miniClose: 'humpback:mini-close',
  miniLook: 'humpback:mini-look',
  miniLookNow: 'humpback:mini-look-now',
  miniPointer: 'humpback:mini-pointer',
  miniApp: 'humpback:mini-app',
  castLook: 'humpback:cast-look',
  castFound: 'humpback:cast-found',
  castStart: 'humpback:cast-start',
  castLoad: 'humpback:cast-load',
  castDo: 'humpback:cast-do',
  castAirPlay: 'humpback:cast-airplay',
  castEvent: 'humpback:cast-event',
  castNow: 'humpback:cast-now',
}
const BRIDGE_VERSION = 10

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
    handles(what: Handled[]) {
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
    signInWithBrowser: (): Promise<BrowserSignIn> => ipcRenderer.invoke(CHANNEL.signInBrowser),
    cancelSignIn: () => ipcRenderer.send(CHANNEL.cancelSignIn),
    accessSeen: (): Promise<boolean> => ipcRenderer.invoke(CHANNEL.accessSeen),
    openLink: (link: string) => ipcRenderer.send(CHANNEL.openLink, link),
    openMini: (id: string) => ipcRenderer.send(CHANNEL.miniOpen, id),
    closeMini: () => ipcRenderer.send(CHANNEL.miniClose),
    // (Only in the mini window: the app opens it so.)
    mini: process.argv.includes('--humpback-mini')
      ? {
          onLook(listener: (look: MiniLook) => void) {
            const handler = (_: unknown, look: MiniLook) => listener(look)
            ipcRenderer.on(CHANNEL.miniLook, handler)
            void ipcRenderer.invoke(CHANNEL.miniLookNow).then((look: MiniLook | null) => look && listener(look))
            return () => {
              ipcRenderer.removeListener(CHANNEL.miniLook, handler)
            }
          },
          setLook: (change: Partial<MiniLook>) => ipcRenderer.send(CHANNEL.miniLook, change),
          onPointer(listener: (over: boolean) => void) {
            const handler = (_: unknown, over: boolean) => listener(over)
            ipcRenderer.on(CHANNEL.miniPointer, handler)
            return () => {
              ipcRenderer.removeListener(CHANNEL.miniPointer, handler)
            }
          },
          showApp: () => ipcRenderer.send(CHANNEL.miniApp),
        }
      : null,
    cast: {
      look(listener: (targets: CastTarget[]) => void) {
        const handler = (_: unknown, targets: CastTarget[]) => listener(targets)
        ipcRenderer.on(CHANNEL.castFound, handler)
        ipcRenderer.send(CHANNEL.castLook, true)
        return () => {
          ipcRenderer.removeListener(CHANNEL.castFound, handler)
          if (!ipcRenderer.listenerCount(CHANNEL.castFound)) ipcRenderer.send(CHANNEL.castLook, false)
        }
      },
      start: (id: string, receiver: string): Promise<boolean | 'unproven'> => ipcRenderer.invoke(CHANNEL.castStart, id, receiver),
      load: (track: CastTrack, at: number, autoplay: boolean): Promise<boolean> =>
        ipcRenderer.invoke(CHANNEL.castLoad, track, at, autoplay),
      stop: () => ipcRenderer.send(CHANNEL.castDo, 'stop'),
      ...(process.platform === 'darwin'
        ? { pickAirPlay: (at: object): Promise<boolean> => ipcRenderer.invoke(CHANNEL.castAirPlay, at) }
        : {}),
      play: () => ipcRenderer.send(CHANNEL.castDo, 'play'),
      pause: () => ipcRenderer.send(CHANNEL.castDo, 'pause'),
      seek: (seconds: number) => ipcRenderer.send(CHANNEL.castDo, 'seek', seconds),
      volume: (level: number, muted: boolean) => ipcRenderer.send(CHANNEL.castDo, 'volume', level, muted),
      say: (message: string) => ipcRenderer.send(CHANNEL.castDo, 'say', message),
      onEvent(listener: (event: CastEvent) => void) {
        const handler = (_: unknown, event: CastEvent) => listener(event)
        ipcRenderer.on(CHANNEL.castEvent, handler)
        void ipcRenderer.invoke(CHANNEL.castNow).then((event: CastEvent | null) => event && listener(event))
        return () => {
          ipcRenderer.removeListener(CHANNEL.castEvent, handler)
        }
      },
    },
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
