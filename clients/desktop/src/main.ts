/**
 * Humpback for desktop: a window showing Play from your own server (so the app and the
 * server are always the same version), plus what a browser can't do: shortcuts that work when
 * the app isn't in front, notifications, the tray, and music that keeps playing when the
 * window's closed.
 */
import {
  app,
  BrowserWindow,
  dialog,
  globalShortcut,
  ipcMain,
  Menu,
  nativeImage,
  net,
  Notification,
  screen,
  session,
  shell,
  systemPreferences,
  Tray,
  type IpcMainEvent,
  type IpcMainInvokeEvent,
  type MenuItemConstructorOptions,
} from 'electron'
import { autoUpdater } from 'electron-updater'
import { rmSync } from 'node:fs'
import { mkdir, readdir, readFile, rename, rm, writeFile } from 'node:fs/promises'
import { join } from 'node:path'
import { CHANNEL, type CastEvent, type CastTarget, type Command, type History, type NowPlaying } from './bridge'
import { CLEAR_AFTER, NO_NOTICES, nowPlayingFrom, noticeStep, ratedNotice, titleFor, type Notice } from './notices'
import { awayFromServer, checkServer, onServer, opensOutside, serverAddress, SignInTrip } from './server'
import { isAccessPage, startBrowserSignIn, type BrowserSignIn } from './browserSignIn'
import { recordKey } from './keys'
import { linkFrom, publicLink, sharedLink, type SharedLink } from './links'
import { deviceHeader, deviceName } from './device'
import { handledFrom, reloadAction, shouldClearHistory, swipeTo, twoFingerSwipe, type Handled } from './navigation'
import { AirPlay, type AirPlayNative } from './cast/airplay'
import { isReceiver, level, placeAsked, seconds, trackAsked } from './cast/asked'
import { look, type CastDevice } from './cast/find'
import { NotGenuine } from './cast/genuine'
import { CastSession } from './cast/session'
import { isOver, lookChange, MINI_LEAST, miniAddress } from './miniWindow'
import { DEFAULTS, loadSettings, onScreen, saveSettings, type Settings } from './settings'
import { settingsChange, settingsView, type SettingsChange } from './settingsScreen'
import { ACTION_NAMES, assign, commandFor, toRegister, type Action } from './shortcuts'
import { APP_COLOURS, barColoursFrom, buttonsRoom, overlay, plainBar, trafficLights } from './titleBar'
import { ratingChoices, trayMenu, type Line } from './trayMenu'
import { rateCommand, scaleOf, shortcutRating } from './ratings'
import { EVERY, feedFor, newerRelease, RELEASES_API, updateLabel, type Release, type UpdateState } from './updates'
import {
  commandFromRequest,
  COVER_WIDTH,
  linkCommand,
  UP_NEXT_WIDTH,
  upNextFile,
  WIDGET_GROUP,
  WIDGET_REQUEST,
  WIDGET_REQUESTS,
  WIDGET_STATE,
  widgetCoverUrl,
  widgetState,
} from './widget'

const MAC = process.platform === 'darwin'
const ICON = join(__dirname, '..', 'build', 'icon.png')
// On a Mac the menu bar icon is a template: black and see-through, which macOS colours to suit a
// light or dark menu bar. The @2x copy beside it is picked up for sharp screens.
const TRAY_ICON = join(__dirname, '..', 'build', MAC ? 'trayTemplate.png' : 'tray.png')
const CONNECT = join(__dirname, 'connect', 'index.html')
const SETTINGS_SCREEN = join(__dirname, 'settings-screen', 'index.html')
const settingsFile = () => join(app.getPath('userData'), 'settings.json')

let settings: Settings
let win: BrowserWindow | null = null
let settingsWin: BrowserWindow | null = null
/** The mini window (miniWindow.ts), and the page it follows. */
let miniWin: BrowserWindow | null = null
let miniId: string | null = null
/** The shortcut listening for its keys in the settings window (its keys go to it, not to the
 * shortcuts, until it has them). */
let recording: Action | null = null
/** The settings window's word about the last change. */
let note: string | null = null
/** The shortcuts that couldn't be registered: another app has their keys. */
let failed: string[] = []
let tray: Tray | null = null
let now: NowPlaying | null = null
let notices = NO_NOTICES
/** Why the connect screen is showing (null: a first start, or asked for from the menu). */
let problem: string | null = null
let quitting = false
let update: UpdateState = { kind: 'idle' }
/** What the page in the window said it does itself (Play: Reload), until it's loaded again. */
let handled = new Set<Handled>()
/** Whether Play draws the window's title bar (its header), until the window leaves the server. */
let playBar = false
/** The colours of the page in the window, for the window buttons' strip on Windows and Linux. */
let pageColours = APP_COLOURS
/** The release being updated to. */
let release: Release | null = null
/** A sign-in from your browser the app is waiting for (browserSignIn.ts). */
let signingIn: { cancel: () => void } | null = null
/** Whether the window has been through Cloudflare Access's sign-in since the app started. */
let accessSeen = false

// One app at a time: starting it again brings the window back (also the way back to it where
// the system has no tray to click).
if (!app.requestSingleInstanceLock()) app.quit()
app.on('second-instance', (_e, argv) => {
  show()
  const link = linkFrom(argv)
  if (link) openLinkIn(link)
})
// The Mac widget's links (humpback://now-playing): the window, then what the link asks. (Before
// Play's there, it waits until Play first says what's playing.) And a public link's, from its
// page (humpback://shared). A Mac sends them as events; elsewhere they're on the command line.
app.on('open-url', (e, link) => {
  e.preventDefault()
  show()
  openLinkIn(link)
})
function openLinkIn(address: string) {
  const shared = sharedLink(address)
  if (shared) return openShared(shared)
  const command = linkCommand(address)
  if (command && !send(command)) linkWaiting = command
}
// (A Mac knows the app's links from its Info.plist, and Linux's packages from their .desktop file.)
if (app.isPackaged && process.platform === 'win32') app.setAsDefaultProtocolClient('humpback')

app.setName('Humpback')
// (The server can tell the app from a browser, should it need to.)
app.userAgentFallback = `${app.userAgentFallback} HumpbackDesktop/${app.getVersion()}`

void app.whenReady().then(() => {
  settings = loadSettings(settingsFile())
  guardPermissions()
  nameThisDevice()
  createWindow()
  createTray()
  setAppMenu()
  registerShortcuts()
  open()
  startUpdates()
  startWidget()
  const link = MAC ? null : linkFrom(process.argv)
  if (link) openLinkIn(link)
  else if (sharedWaiting) openShared(sharedWaiting)
})

app.on('activate', show)
app.on('before-quit', () => {
  quitting = true
  rememberBounds()
  rememberMini()
})
app.on('will-quit', (e) => {
  // (The TV stops too: it's told before the app goes.)
  if (casting) {
    e.preventDefault()
    void stopCasting().then(() => app.quit())
    return
  }
  globalShortcut.unregisterAll()
  // (Nothing left behind in the notification centre.)
  for (const note of showing) note.close()
  // (And the widget offers to open the app.)
  forgetWidget()
})
app.on('window-all-closed', () => {
  if (!MAC) app.quit()
})

// --- the window ----------------------------------------------------------------------------

/** The windows' title bars are the app's own, in the page's colours (titleBar.ts). */
function ownTitleBar() {
  return {
    titleBarStyle: 'hidden' as const,
    ...(MAC ? {} : { titleBarOverlay: overlay(false, APP_COLOURS, process.platform) }),
  }
}

/** For the preload: the room the window's buttons take, and a usual title bar's height. */
function barArgument() {
  const room = buttonsRoom(process.platform)
  return `--humpback-bar=${room.left},${room.right},${plainBar(process.platform)}`
}

/** Play draws the title bar (its header, with the window's buttons in it), or not. */
function playDrawsBar(play: boolean) {
  playBar = play
  if (!win) return
  if (MAC) win.setWindowButtonPosition(trafficLights(play))
  else win.setTitleBarOverlay(overlay(play, pageColours, process.platform))
}

function createWindow() {
  const bounds = onScreen(
    settings.bounds,
    screen.getAllDisplays().map((d) => d.workArea),
  )
  win = new BrowserWindow({
    ...bounds,
    minWidth: 900,
    minHeight: 600,
    title: 'Humpback',
    backgroundColor: '#0b1c2c',
    show: false,
    autoHideMenuBar: true,
    icon: MAC ? undefined : ICON,
    ...ownTitleBar(),
    webPreferences: {
      preload: join(__dirname, 'preload.js'),
      contextIsolation: true,
      sandbox: true,
      nodeIntegration: false,
      spellcheck: false,
      // (Play resumes where it was, and the next track starts by itself, with no click first.)
      autoplayPolicy: 'no-user-gesture-required',
      additionalArguments: [`--humpback-app=${app.getVersion()}`, `--humpback-swipe=${swipesWithTwoFingers() ? 1 : 0}`, barArgument()],
    },
  })
  if (settings.bounds.maximised) win.maximize()
  win.once('ready-to-show', () => win?.show())
  win.on('close', (e) => {
    rememberBounds()
    // Closing the window keeps the music playing; Quit (in the menu or the tray) stops it.
    if (!quitting && settings.keepPlaying) {
      e.preventDefault()
      win?.hide()
    }
  })
  // (Gone, so is what the mini window follows.)
  win.on('closed', () => {
    miniWin?.close()
    lookForCasts(false)
    void stopCasting()
  })
  followHistory(win)
  win.webContents.on('did-fail-load', (_e, code, description, _url, mainFrame) => {
    // (-3: a load replaced by another, which isn't a failure.)
    if (mainFrame && code !== -3) showConnect(`${settings.server ?? 'Your server'} didn’t answer (${description}).`)
  })
}

/** Your server's Play, or the connect screen if there's no server yet. */
function open() {
  if (!win) return
  if (!settings.server) return showConnect(null)
  now = null
  void win.loadURL(`${settings.server}/play`).catch(() => undefined)
}

function showConnect(why: string | null) {
  problem = why
  now = null
  updateTray()
  void win?.loadFile(CONNECT)
}

function show() {
  if (!win) return
  if (win.isMinimized()) win.restore()
  win.show()
  win.focus()
}

function rememberBounds() {
  if (!win || win.isDestroyed()) return
  const maximised = win.isMaximized()
  settings.bounds = maximised ? { ...settings.bounds, maximised } : { ...win.getNormalBounds(), maximised }
  save()
}

function save() {
  try {
    saveSettings(settingsFile(), settings)
  } catch {
    // (Not writable: they're kept for this time.)
  }
}

// --- back, forward and reload -------------------------------------------------------------

/** macOS's "Swipe between pages" (read as the window opens). */
function swipesWithTwoFingers(): boolean {
  return twoFingerSwipe(process.platform, () =>
    MAC ? String(systemPreferences.getUserDefault('AppleEnableSwipeNavigateWithScrolls', 'string') ?? '') : '',
  )
}

function historyNow(): History | null {
  if (!win || win.isDestroyed()) return null
  const nav = win.webContents.navigationHistory
  return { back: nav.canGoBack(), forward: nav.canGoForward() }
}

/** Play hears whether it can go back and forward as the window moves; the connect screen
 * leaves the history once Play's there; and a new page has said nothing yet of what it does. */
function followHistory(w: BrowserWindow) {
  const contents = w.webContents
  const tell = () => {
    const history = historyNow()
    if (history && settings.server && onServer(contents.getURL(), settings.server)) contents.send(CHANNEL.history, history)
  }
  contents.on('did-start-navigation', (details) => {
    if (!details.isMainFrame || details.isSameDocument) return
    handled = new Set()
    // (Play's pages keep their title bar as they load; any other page has the usual one.)
    if (playBar && !(settings.server && onServer(details.url, settings.server))) playDrawsBar(false)
  })
  contents.on('did-navigate', () => {
    const nav = contents.navigationHistory
    const server = settings.server
    if (
      server &&
      shouldClearHistory(
        nav.getAllEntries().map((e) => e.url),
        contents.getURL(),
        (url) => onServer(url, server),
      )
    )
      nav.clear()
    tell()
  })
  contents.on('did-navigate-in-page', (_e, _url, isMainFrame) => {
    if (isMainFrame) tell()
  })
  // (A three-finger swipe, when macOS is set to it: two-finger ones are Play's, as scrolling.)
  w.on('swipe', (_e, direction) => go(swipeTo(direction)))
}

function go(where: 'back' | 'forward' | null) {
  const nav = win?.webContents.navigationHistory
  if (where === 'back' && nav?.canGoBack()) nav.goBack()
  if (where === 'forward' && nav?.canGoForward()) nav.goForward()
}

/** The menu's Reload: Play reloads keeping the music going, once it's said it can. */
function reload(fully: boolean) {
  if (!win) return
  const onPlay = Boolean(settings.server && onServer(win.webContents.getURL(), settings.server))
  const how = reloadAction(onPlay && handled.has('reload'), fully)
  if (how === 'play') send({ kind: 'reload', fully })
  else if (how === 'reload-ignoring-cache') win.webContents.reloadIgnoringCache()
  else win.webContents.reload()
}

// --- where the window may go -------------------------------------------------------------

// Every window the app opens (Play's TV window too): your server's pages stay in the app; any
// other link opens in your browser. A sign-in your server sends the window to (its sign-in
// provider, or Cloudflare Access) stays in the window until it's back (SignInTrip).
app.on('web-contents-created', (_e, contents) => {
  const trip = new SignInTrip(() => settings.server)
  contents.on('did-start-navigation', (details) => {
    if (details.isMainFrame && !details.isSameDocument) trip.starts(details.url)
  })
  contents.on('will-redirect', (details) => {
    if (details.isMainFrame) trip.redirected(details.url)
  })
  contents.on('did-navigate', (_e, url) => {
    trip.arrived(url)
    if (contents === win?.webContents && isAccessPage(url)) accessSeen = true
  })
  contents.setWindowOpenHandler(({ url }) => {
    if (settings.server && onServer(url, settings.server))
      return { action: 'allow', overrideBrowserWindowOptions: { autoHideMenuBar: true } }
    if (opensOutside(url)) void shell.openExternal(url)
    return { action: 'deny' }
  })
  contents.on('will-navigate', (e, url) => {
    if (url.startsWith('file:') && contents === win?.webContents) return
    if (settings.server && onServer(url, settings.server)) return
    if (trip.mayGo(url)) return
    e.preventDefault()
    if (opensOutside(url)) void shell.openExternal(url)
  })
})

/** Your server's pages get what Play asks for (full screen, copying); nothing else gets any. */
function guardPermissions() {
  const allowed = new Set(['fullscreen', 'clipboard-sanitized-write', 'media', 'speaker-selection'])
  session.defaultSession.setPermissionRequestHandler((contents, permission, done) => {
    done(Boolean(settings.server && onServer(contents.getURL(), settings.server) && allowed.has(permission)))
  })
}

/** Your server hears which computer this is ("Humpback on Studio Mac"): no one else does. */
function nameThisDevice() {
  let name: string | null = null
  void deviceName().then((found) => (name = found))
  session.defaultSession.webRequest.onBeforeSendHeaders((details, done) => {
    const ours = name && settings.server && onServer(details.url, settings.server)
    done({ requestHeaders: ours ? { ...details.requestHeaders, 'X-Humpback-Device': deviceHeader(name!) } : details.requestHeaders })
  })
}

// --- talking with Play and the connect screen -----------------------------------------------

const fromConnect = (e: IpcMainEvent | IpcMainInvokeEvent) =>
  e.sender === win?.webContents && (e.senderFrame?.url ?? '').startsWith('file:')
const fromServer = (e: IpcMainEvent | IpcMainInvokeEvent) =>
  e.sender === win?.webContents && Boolean(settings.server && onServer(e.senderFrame?.url ?? '', settings.server))

ipcMain.handle(CHANNEL.connectInfo, (e) => (fromConnect(e) ? { server: settings.server, problem, app: app.getVersion() } : null))

ipcMain.handle(CHANNEL.connect, async (e, typed: unknown) => {
  if (!fromConnect(e)) return 'Not from here.'
  try {
    const origin = serverAddress(String(typed ?? ''))
    await checkServer(origin, (url) => net.fetch(url))
    settings.server = origin
    save()
    problem = null
    open()
    return null
  } catch (error) {
    return error instanceof Error ? error.message : String(error)
  }
})

ipcMain.handle(CHANNEL.historyNow, (e) => (fromServer(e) ? historyNow() : null))

// A sign-in page away from your server (its provider, Cloudflare Access): no Play there, so the
// page's own two-finger swipes and mouse buttons come here to go back and forward.
const fromAwayPage = (e: IpcMainEvent | IpcMainInvokeEvent) =>
  e.sender === win?.webContents && awayFromServer(e.senderFrame?.url ?? '', settings.server)

ipcMain.handle(CHANNEL.awayPage, (e) => fromAwayPage(e))

ipcMain.on(CHANNEL.go, (e, where: unknown) => {
  if (fromAwayPage(e) && (where === 'back' || where === 'forward')) go(where)
})

// Signing in from your browser: Play asks, the app opens it and waits for the code.
ipcMain.handle(CHANNEL.signInBrowser, async (e): Promise<BrowserSignIn> => {
  if (!fromServer(e) || !settings.server) return { problem: 'Not from your server.' }
  signingIn?.cancel()
  const started = startBrowserSignIn(settings.server, (url) => shell.openExternal(url))
  signingIn = started
  const result = await started.done
  if (signingIn === started) signingIn = null
  // (Back to the app, signed in, from the browser.)
  if (result && 'code' in result) show()
  return result
})

ipcMain.on(CHANNEL.cancelSignIn, (e) => {
  if (fromServer(e)) signingIn?.cancel()
})

ipcMain.handle(CHANNEL.accessSeen, (e) => fromServer(e) && accessSeen)

ipcMain.on(CHANNEL.handles, (e, sent: unknown) => {
  if (!fromServer(e)) return
  handled = handledFrom(sent)
  if (handled.has('titlebar') && !playBar) playDrawsBar(true)
  if (handled.has('shared') && sharedWaiting) openShared(sharedWaiting)
})

// --- public links (src/links.ts) --------------------------------------------------------------

/** A public link waiting for Play to load, and how long it waits. */
let sharedWaiting: SharedLink | null = null
let sharedTimer: NodeJS.Timeout | undefined
const SHARED_WAIT = 8000
/** The window with a public link's own page. */
let linkWin: BrowserWindow | null = null

/** Opens a public link: Play looks for it in the library here, once it's loaded; when it can't
 * (no server yet, not signed in, an older Play), the link's own page shows. A broadcast's page
 * shows at once. */
function openShared(shared: SharedLink) {
  clearTimeout(sharedTimer)
  sharedWaiting = null
  const { link, token, live } = shared
  if (app.isReady() && (live || !settings.server)) return showLink(link)
  if (!live && handled.has('shared') && send({ kind: 'shared', link, token })) return
  sharedWaiting = shared
  // (Before the app's ready there's nothing to wait for yet: it's opened again once it is.)
  if (!app.isReady()) return
  sharedTimer = setTimeout(() => {
    sharedWaiting = null
    showLink(shared.link)
  }, SHARED_WAIT)
}

ipcMain.on(CHANNEL.openLink, (e, sent: unknown) => {
  const shared = fromServer(e) ? publicLink(sent) : null
  if (shared) showLink(shared.link)
})

/** A public link's own page, in a window of the app's: someone else's server, so it gets nothing
 * of the app (no bridge, a session of its own that's forgotten, no permissions, no downloads),
 * and the window's title is always the address it's from. */
function showLink(link: string) {
  if (!linkWin) {
    const own = session.fromPartition('links')
    own.setPermissionRequestHandler((_contents, _permission, done) => done(false))
    own.setPermissionCheckHandler(() => false)
    own.removeAllListeners('will-download')
    own.on('will-download', (e) => e.preventDefault())
    const made = new BrowserWindow({
      width: 1080,
      height: 760,
      minWidth: 380,
      minHeight: 520,
      backgroundColor: '#0b1c2c',
      autoHideMenuBar: true,
      icon: MAC ? undefined : ICON,
      webPreferences: { contextIsolation: true, sandbox: true, nodeIntegration: false, spellcheck: false, session: own },
    })
    made.on('page-title-updated', (e) => e.preventDefault())
    made.webContents.on('did-navigate', (_e, url) => made.setTitle(new URL(url).host))
    // (One thing plays at a time: the library's music pauses as the link's starts.)
    made.webContents.on('media-started-playing', () => {
      if (now?.playing) send({ kind: 'play-pause' })
    })
    made.on('closed', () => {
      if (linkWin === made) linkWin = null
    })
    linkWin = made
  }
  linkWin.setTitle(new URL(link).host)
  void linkWin.loadURL(link).catch(() => undefined)
  linkWin.show()
  linkWin.focus()
}

// (Any page's colours, Play's or a sign-in page's: only the strip with the window's buttons
// on Windows and Linux takes them, as macOS's buttons sit on the page.)
ipcMain.on(CHANNEL.colours, (e, sent: unknown) => {
  const colours = barColoursFrom(sent)
  const w = BrowserWindow.fromWebContents(e.sender)
  if (!colours || MAC || !w || (w !== win && w !== settingsWin)) return
  if (w === win) pageColours = colours
  w.setTitleBarOverlay(overlay(w === win && playBar, colours, process.platform))
})

ipcMain.on(CHANNEL.nowPlaying, (e, sent: unknown) => {
  if (!fromServer(e)) return
  const scaleBefore = JSON.stringify(scaleOf(now))
  now = nowPlayingFrom(sent)
  const [state, notice] = noticeStep(notices, now, settings.notifications)
  notices = state
  if (notice) void showNotice(notice)
  updateTray()
  tellWidget()
  // (The Playback menu's Rate follows how the person rates.)
  if (now && JSON.stringify(scaleOf(now)) !== scaleBefore) setAppMenu()
  if (linkWaiting && send(linkWaiting)) linkWaiting = null
})

// --- the Mac widget (macos-widget/, src/widget.ts) ----------------------------------------------

/** The folder the app and the widget share, as macOS gives it (widgets.node); null when there's
 * no widget: not a Mac, or not the packaged app (which alone carries it). (Made or found any
 * other way, macOS refuses it.) */
let widgetFolder: string | null = null
/** widgets.node: asks macOS to draw the widget again, and for the shared folder. */
let widgetNative: { reload?: () => void; folder?: () => string | undefined } = {}
/** The covers written for the widget, by their files: the addresses they came from. */
const widgetCovers = new Map<string, string>()
/** Whether the widget's being written, and whether it's to be written again after that. */
let widgetBusy = false
let widgetAgain = false
/** A link's command, waiting for Play. */
let linkWaiting: Command | null = null

async function writeWhole(file: string, data: string | Buffer) {
  await writeFile(`${file}.new`, data)
  await rename(`${file}.new`, file)
}

function startWidget() {
  if (!MAC || !app.isPackaged) return
  try {
    const module = { exports: {} as typeof widgetNative }
    process.dlopen(module, join(process.resourcesPath, 'widgets.node'))
    widgetNative = module.exports
    widgetFolder = widgetNative.folder?.() ?? null
  } catch (e) {
    console.error(`The widget: widgets.node didn't load: ${String(e)}`)
  }
  if (!widgetFolder) return console.error(`The widget: no folder for ${WIDGET_GROUP}`)
  systemPreferences.subscribeNotification(WIDGET_REQUEST, () => void onWidgetRequest())
  // (Anything asked while the app wasn't running is let go; what's playing starts as nothing.)
  void onWidgetRequest()
  tellWidget()
}

/** What's playing changed: tell the widget (once at a time, the latest). */
function tellWidget() {
  if (!widgetFolder) return
  if (widgetBusy) {
    widgetAgain = true
    return
  }
  widgetBusy = true
  void writeForWidget(widgetFolder).finally(() => {
    widgetBusy = false
    if (widgetAgain) {
      widgetAgain = false
      tellWidget()
    }
  })
}

/** A cover from the server, as `file` in the widget's folder, no wider than `width`: the file,
 * or null when there's none (or it couldn't be had). Written again only when it changes. */
async function widgetCoverFile(folder: string, address: string | null, file: string, width: number): Promise<string | null> {
  if (!address || !settings.server || !onServer(address, settings.server) || !win) return null
  if (widgetCovers.get(file) === address) return file
  try {
    const response = await win.webContents.session.fetch(widgetCoverUrl(address, width))
    if (!response.ok) return null
    let image = nativeImage.createFromBuffer(Buffer.from(await response.arrayBuffer()))
    if (image.isEmpty()) return null
    if (image.getSize().width > width) image = image.resize({ width, quality: 'best' })
    await writeWhole(join(folder, file), image.toJPEG(85))
    widgetCovers.set(file, address)
    return file
  } catch {
    // (The server's away, say: the widget goes without this cover for now.)
    return null
  }
}

async function writeForWidget(folder: string) {
  const playing = now
  try {
    const file = join(folder, WIDGET_STATE)
    if (playing) {
      const cover = await widgetCoverFile(folder, playing.cover, 'cover.jpg', COVER_WIDTH)
      const upNext = await Promise.all((playing.upNext ?? []).map((x, i) => widgetCoverFile(folder, x.cover, upNextFile(i), UP_NEXT_WIDTH)))
      await writeWhole(file, JSON.stringify(widgetState(playing, { cover, upNext })))
    } else {
      await rm(file, { force: true })
    }
    widgetNative.reload?.()
  } catch (e) {
    console.error(`The widget: couldn't write what's playing: ${String(e)}`)
  }
}

/** The app's quitting: the widget shows nothing playing, with a way to open the app. */
function forgetWidget() {
  if (!widgetFolder) return
  try {
    rmSync(join(widgetFolder, WIDGET_STATE), { force: true })
    widgetNative.reload?.()
  } catch {
    // (It's quitting either way.)
  }
}

/** The widget's buttons asked for something: each request is a file, read in order and taken
 * away. */
async function onWidgetRequest() {
  if (!widgetFolder) return
  const folder = join(widgetFolder, WIDGET_REQUESTS)
  try {
    await mkdir(folder, { recursive: true })
    for (const name of (await readdir(folder)).filter((n) => n.endsWith('.json')).sort()) {
      const file = join(folder, name)
      let sent: unknown = null
      try {
        sent = JSON.parse(await readFile(file, 'utf8'))
      } catch {
        // (Half written, or not ours: taken away all the same.)
      }
      await rm(file, { force: true })
      const command = commandFromRequest(sent)
      if (command) send(command)
    }
  } catch (e) {
    console.error(`The widget: couldn't read what it asked: ${String(e)}`)
  }
  // (Drawn again, whatever happened: a track no longer in the queue, say.)
  widgetNative.reload?.()
}

/** Ask Play to do something (a shortcut, the tray, the menu). False: Play isn't there. */
function send(command: Command): boolean {
  if (!win || !settings.server || !onServer(win.webContents.getURL(), settings.server)) return false
  win.webContents.send(CHANNEL.command, command)
  return true
}

/** The shortcuts' ratings so far, each with its own number (for Undo). */
let ratings = 0
/** The notifications showing, kept until they're cleared (so their clicks and Undo still
 * answer); the latest rating's too, as a new rating replaces it. */
const showing = new Set<Notification>()
let ratedNote: Notification | null = null

/** A shortcut pressed: ask Play. A rating is said in a notification, with Undo, as keys pressed
 * for another app rate the track playing too. */
function shortcut(action: Action) {
  const command = commandFor(action)
  if (command.kind !== 'rate') return void send(command)
  // As the person rates: with likes and dislikes, ⌘⌥1 dislikes, ⌘⌥2 likes, and the rest do nothing.
  const playing = now
  const scale = scaleOf(playing)
  const rating = shortcutRating(command.stars, scale)
  if (rating === null) return
  const id = ++ratings
  if (!send(rateCommand(rating, id)) || !playing) return
  const undo = handled.has('undo-rating') ? () => send({ kind: 'undo-rating', id }) : undefined
  void showNotice(ratedNotice(playing, rating, scale), undo)
}

/** Undo: a button on the notification (macOS and Windows; elsewhere, none). */
async function showNotice(notice: Notice, undo?: () => void) {
  if (!Notification.isSupported()) return
  let icon: Electron.NativeImage | undefined
  // The cover, fetched as the window would (signed in), when it's from your server.
  if (notice.cover && settings.server && onServer(notice.cover, settings.server) && win) {
    try {
      const response = await win.webContents.session.fetch(notice.cover)
      if (response.ok) icon = nativeImage.createFromBuffer(Buffer.from(await response.arrayBuffer()))
    } catch {
      // (No cover, then.)
    }
  }
  const withUndo = undo && (MAC || process.platform === 'win32')
  const actions = withUndo ? [{ type: 'button' as const, text: 'Undo' }] : undefined
  const note = new Notification({ title: notice.title, body: notice.body, icon, silent: true, actions })
  note.on('click', show)
  if (withUndo) note.on('action', () => undo?.())
  if (notice.kind === 'rated') {
    ratedNote?.close()
    ratedNote = note
  }
  // Cleared by itself, from the notification centre too, rather than piling up there.
  showing.add(note)
  const clear = () => {
    showing.delete(note)
    note.close()
  }
  const timer = setTimeout(clear, CLEAR_AFTER[notice.kind])
  note.on('close', () => {
    clearTimeout(timer)
    showing.delete(note)
  })
  note.show()
}

// --- shortcuts, the tray, the menu ------------------------------------------------------------

function registerShortcuts() {
  globalShortcut.unregisterAll()
  failed = []
  // (None while the settings window listens for keys: pressing them there sets them.)
  if (recording) return
  for (const [key, action] of toRegister(settings.shortcuts, MAC)) {
    try {
      // (false: another app has it; the others still work.)
      if (!globalShortcut.register(key, () => shortcut(action))) failed.push(key)
    } catch {
      // (Not a key the system knows.)
      failed.push(key)
    }
  }
}

function createTray() {
  let image = nativeImage.createFromPath(TRAY_ICON)
  if (MAC) image.setTemplateImage(true)
  else image = image.resize({ width: 22, height: 22 })
  tray = new Tray(image)
  tray.on('click', () => (MAC ? undefined : show()))
  updateTray()
}

function updateTray() {
  if (!tray) return
  tray.setToolTip(titleFor(now))
  tray.setContextMenu(Menu.buildFromTemplate(trayMenu(now, Boolean(settings?.server), updateLabel(update)).map(menuItem)))
}

function menuItem(line: Line): MenuItemConstructorOptions {
  switch (line.kind) {
    case 'label':
      return { label: line.label, enabled: false }
    case 'separator':
      return { type: 'separator' }
    case 'command':
      return { label: line.label, enabled: line.enabled, click: () => send(line.command) }
    case 'stars':
      return {
        label: line.label,
        enabled: line.enabled,
        submenu: line.choices.map((choice) => ({
          label: choice.label,
          type: 'checkbox',
          checked: choice.checked,
          click: () => send(rateCommand(choice.rating)),
        })),
      }
    case 'update':
      return { label: line.label, enabled: update.kind !== 'downloading', click: onUpdate }
    case 'show':
      return { label: 'Show Humpback', click: show }
    case 'settings':
      return { label: 'Settings…', click: openSettings }
    case 'change-server':
      return { label: 'Change server…', click: changeServer }
    case 'quit':
      return { label: 'Quit Humpback', click: quit }
  }
}

function changeServer() {
  miniWin?.close()
  show()
  showConnect(null)
}

function quit() {
  quitting = true
  app.quit()
}

function setAppMenu() {
  const settingsMenu: MenuItemConstructorOptions[] = [
    { label: 'Settings…', accelerator: 'CommandOrControl+,', click: openSettings },
    { label: 'Change server…', click: changeServer },
    { label: 'Check for updates…', click: () => void lookForUpdate(true) },
  ]
  const playback: MenuItemConstructorOptions = {
    label: 'Playback',
    submenu: [
      { label: 'Play or pause', click: () => send({ kind: 'play-pause' }) },
      { label: 'Next', click: () => send({ kind: 'next' }) },
      { label: 'Previous', click: () => send({ kind: 'previous' }) },
      { label: 'MOAR!', click: () => send({ kind: 'moar' }) },
      {
        label: 'Rate',
        submenu: ratingChoices(now).map((choice) => ({ label: choice.label, click: () => send(rateCommand(choice.rating)) })),
      },
    ],
  }
  const template: MenuItemConstructorOptions[] = [
    ...(MAC
      ? [
          {
            label: 'Humpback',
            submenu: [
              { role: 'about' },
              { type: 'separator' },
              ...settingsMenu,
              { type: 'separator' },
              { role: 'services' },
              { type: 'separator' },
              { role: 'hide' },
              { role: 'hideOthers' },
              { role: 'unhide' },
              { type: 'separator' },
              { label: 'Quit Humpback', accelerator: 'Command+Q', click: quit },
            ],
          } satisfies MenuItemConstructorOptions,
        ]
      : [
          {
            label: 'File',
            submenu: [...settingsMenu, { type: 'separator' }, { label: 'Quit Humpback', accelerator: 'Control+Q', click: quit }],
          } satisfies MenuItemConstructorOptions,
        ]),
    { role: 'editMenu' },
    playback,
    {
      label: 'View',
      submenu: [
        { label: 'Back', accelerator: 'CommandOrControl+[', click: () => go('back') },
        { label: 'Forward', accelerator: 'CommandOrControl+]', click: () => go('forward') },
        { type: 'separator' },
        { label: 'Reload', accelerator: 'CommandOrControl+R', click: () => reload(false) },
        { label: 'Reload fully', accelerator: 'Shift+CommandOrControl+R', click: () => reload(true) },
        { role: 'toggleDevTools' },
        { type: 'separator' },
        { role: 'resetZoom' },
        { role: 'zoomIn' },
        { role: 'zoomOut' },
        { type: 'separator' },
        { role: 'togglefullscreen' },
      ],
    },
    { role: 'windowMenu' },
  ]
  Menu.setApplicationMenu(Menu.buildFromTemplate(template))
}

// --- updating itself ----------------------------------------------------------------------------

/** Look shortly after starting, then every few hours (when it may update by itself). */
function startUpdates() {
  autoUpdater.logger = null
  autoUpdater.autoDownload = true
  autoUpdater.autoInstallOnAppQuit = true
  autoUpdater.on('update-downloaded', (info) => {
    setUpdate({ kind: 'ready', version: info.version })
    if (Notification.isSupported()) {
      const note = new Notification({
        title: `Humpback ${info.version} is ready`,
        body: 'It’s installed when you quit, or now from the menu: Restart to update.',
        silent: true,
      })
      note.on('click', onUpdate)
      note.show()
    }
  })
  // (This copy can't update itself, an unsigned Mac app say: the release's page, to download it.)
  autoUpdater.on('error', cannotUpdate)
  setTimeout(() => settings.updates && void lookForUpdate(false), 30_000)
  setInterval(() => settings.updates && void lookForUpdate(false), EVERY)
}

/** Look for a newer release, and fetch it (asked: from the menu, so say what was found). */
async function lookForUpdate(asked: boolean) {
  const say = (message: string, detail?: string) => asked && void dialog.showMessageBox({ type: 'info', message, detail, buttons: ['OK'] })
  if (update.kind === 'ready' || update.kind === 'downloading') return say(updateLabel(update) ?? '')
  let found: Release | null
  try {
    const response = await net.fetch(RELEASES_API, { headers: { accept: 'application/vnd.github+json' } })
    found = newerRelease(await response.json(), app.getVersion())
  } catch {
    return say('Couldn’t look for updates', 'GitHub didn’t answer. The app looks again later by itself.')
  }
  if (!found) return say(`Humpback ${app.getVersion()} is the newest`)
  release = found
  // (Run from its source, it can't install anything: the release's page.)
  if (!app.isPackaged) return cannotUpdate()
  setUpdate({ kind: 'downloading', version: found.version })
  say(`Humpback ${found.version} is out`, 'It’s downloading, and is installed when you quit.')
  try {
    autoUpdater.setFeedURL({ provider: 'generic', url: feedFor(found.tag) })
    await autoUpdater.checkForUpdates()
  } catch {
    cannotUpdate()
  }
}

function cannotUpdate() {
  if (release && update.kind !== 'ready') setUpdate({ kind: 'download', version: release.version, page: release.page })
}

function setUpdate(state: UpdateState) {
  update = state
  updateTray()
  showSettings()
}

/** The tray's or the notification's update line: restart into it, or download it. */
function onUpdate() {
  if (update.kind === 'ready') {
    quitting = true
    rememberBounds()
    autoUpdater.quitAndInstall()
  } else if (update.kind === 'download') void shell.openExternal(update.page)
}

// --- the mini window (src/miniWindow.ts) -------------------------------------------------------

/** Open it for the page with this id, or show it if it's open for that page already. */
function openMini(id: string) {
  const address = miniAddress(settings.server, id)
  if (!address) return
  if (miniWin && miniId === id) return miniWin.show()
  miniWin?.destroy()
  miniId = id
  makeMini(address)
}

function makeMini(address: string, instead?: BrowserWindow) {
  const { frame, onTop, ...bounds } = onScreen(
    settings.mini,
    screen.getAllDisplays().map((d) => d.workArea),
  )
  const made = new BrowserWindow({
    ...bounds,
    useContentSize: true,
    minWidth: MINI_LEAST,
    minHeight: MINI_LEAST,
    title: 'Now playing',
    backgroundColor: '#0b1c2c',
    show: false,
    frame,
    alwaysOnTop: onTop,
    // (Without a frame, a double-click on its background would fill the screen with it.)
    maximizable: frame,
    fullscreenable: false,
    autoHideMenuBar: true,
    icon: MAC ? undefined : ICON,
    webPreferences: {
      preload: join(__dirname, 'preload.js'),
      contextIsolation: true,
      sandbox: true,
      nodeIntegration: false,
      spellcheck: false,
      additionalArguments: [`--humpback-app=${app.getVersion()}`, '--humpback-mini'],
    },
  })
  miniWin = made
  if (!MAC) made.removeMenu()
  made.once('ready-to-show', () => {
    made.show()
    instead?.destroy()
  })
  // Without a frame, its page can't tell when the pointer's over it: it's told.
  let over = false
  const pointer = frame
    ? undefined
    : setInterval(() => {
        if (made.isDestroyed() || !made.isVisible()) return
        const at = isOver(screen.getCursorScreenPoint(), made.getBounds())
        if (at !== over) made.webContents.send(CHANNEL.miniPointer, (over = at))
      }, 150)
  made.on('close', rememberMini)
  made.on('closed', () => {
    clearInterval(pointer)
    instead?.destroy()
    if (miniWin === made) miniWin = miniId = null
  })
  void made.loadURL(address).catch(() => undefined)
}

/** Its place on the screen, and the size of what's in it (the frame comes and goes). */
function rememberMini() {
  if (!miniWin || miniWin.isDestroyed()) return
  const { x, y } = miniWin.getNormalBounds()
  if (!miniWin.isMaximized()) {
    const { width, height } = miniWin.getContentBounds()
    settings.mini = { ...settings.mini, x, y, width, height }
  }
  save()
}

const fromMini = (e: IpcMainEvent | IpcMainInvokeEvent) =>
  Boolean(miniWin && settings.server && e.sender === miniWin.webContents && onServer(e.senderFrame?.url ?? '', settings.server))
const miniLook = () => ({ frame: settings.mini.frame, onTop: settings.mini.onTop })

ipcMain.on(CHANNEL.miniOpen, (e, id: unknown) => {
  if (fromServer(e) && typeof id === 'string') openMini(id)
})
ipcMain.on(CHANNEL.miniClose, (e) => {
  if (fromServer(e) || fromMini(e)) miniWin?.close()
})
ipcMain.handle(CHANNEL.miniLookNow, (e) => (fromMini(e) ? miniLook() : null))
ipcMain.on(CHANNEL.miniLook, (e, sent: unknown) => {
  if (!miniWin || !fromMini(e)) return
  const before = settings.mini.frame
  rememberMini()
  settings.mini = { ...settings.mini, ...lookChange(sent) }
  save()
  miniWin.setAlwaysOnTop(settings.mini.onTop)
  const address = miniAddress(settings.server, miniId)
  // (A window has a frame or not from the start: another one takes its place.)
  if (settings.mini.frame !== before && address) makeMini(address, miniWin)
  else miniWin.webContents.send(CHANNEL.miniLook, miniLook())
})
ipcMain.on(CHANNEL.miniApp, (e) => {
  if (fromMini(e)) show()
})

// --- casting (src/cast) --------------------------------------------------------------------------

/** The Chromecasts found, and the one in use (or AirPlay). (Looked for only while Play shows its list: macOS
 * asks whether the app may use the local network the first time.) */
let castFound: CastDevice[] = []
let stopLooking: (() => void) | null = null
let casting: CastSession | AirPlay | null = null

const castTarget = ({ id, name, model, screen }: CastTarget): CastTarget => ({ id, name, model, screen })
const tellCast = (event: CastEvent) => win?.webContents.send(CHANNEL.castEvent, event)

function lookForCasts(on: boolean) {
  stopLooking?.()
  stopLooking = on
    ? look((devices) => {
        castFound = devices
        win?.webContents.send(CHANNEL.castFound, devices.map(castTarget))
      })
    : null
}

/** Stop casting, if it is: done once the Chromecast has been told (or doesn't take it). */
async function stopCasting() {
  const session = casting
  casting = null
  if (session) await Promise.race([session.stop(), new Promise((done) => setTimeout(done, 500))])
}

ipcMain.on(CHANNEL.castLook, (e, on: unknown) => {
  if (fromServer(e)) lookForCasts(on === true)
})
ipcMain.handle(CHANNEL.castStart, async (e, id: unknown, receiver: unknown) => {
  const device = castFound.find((d) => d.id === id)
  if (!fromServer(e) || !device || !isReceiver(receiver)) return false
  const before = casting
  await stopCasting()
  const session: CastSession = new CastSession(device, (event) => {
    if (casting !== session) return
    if (event.kind === 'over') casting = null
    tellCast(event)
  })
  try {
    await session.start(receiver)
  } catch (e) {
    // (What it was casting to before has stopped by now.)
    if (before && !casting) tellCast({ kind: 'over', why: 'ended' })
    return e instanceof NotGenuine ? 'unproven' : false
  }
  await stopCasting() // (Another that was started meanwhile.)
  casting = session
  tellCast({ kind: 'casting', target: castTarget(device) })
  return true
})
ipcMain.handle(CHANNEL.castNow, (e): CastEvent | null =>
  fromServer(e) && casting?.device ? { kind: 'casting', target: castTarget(casting.device) } : null,
)

/** AirPlay (on a Mac), once it's first asked for: undefined till then, null if it can't be had. */
let airPlay: AirPlay | null | undefined
function airPlayHere(): AirPlay | null {
  if (airPlay !== undefined) return airPlay
  airPlay = null
  if (!MAC) return null
  try {
    const module = { exports: {} as AirPlayNative }
    // (From the sources, it's where native/build.sh puts it.)
    process.dlopen(module, join(app.isPackaged ? process.resourcesPath : join(__dirname, '..', 'native', 'build'), 'airplay.node'))
    const made = new AirPlay(module.exports, (event) => {
      if (event.kind === 'casting') {
        if (casting !== made) void stopCasting()
        casting = made
      } else if (casting !== made) return
      if (event.kind === 'over') casting = null
      tellCast(event)
    })
    airPlay = made
  } catch (e) {
    console.error(`AirPlay: airplay.node didn't load: ${String(e)}`)
  }
  return airPlay
}
ipcMain.handle(CHANNEL.castAirPlay, (e, at: unknown) => {
  const place = placeAsked(at, win?.webContents.getZoomFactor() ?? 1)
  const air = airPlayHere()
  if (!fromServer(e) || !win || !place || !air) return false
  air.pick(win.getNativeWindowHandle(), place)
  return true
})
ipcMain.handle(CHANNEL.castLoad, async (e, sent: unknown, at: unknown, autoplay: unknown) => {
  const track = trackAsked(sent)
  if (!fromServer(e) || !casting || !track) return false
  return casting.load(track, seconds(at), autoplay === true).then(
    () => true,
    () => false,
  )
})
ipcMain.on(CHANNEL.castDo, (e, what: unknown, a: unknown, b: unknown) => {
  if (!fromServer(e) || !casting) return
  if (what === 'play') casting.play()
  else if (what === 'pause') casting.pause()
  else if (what === 'seek') casting.seek(seconds(a))
  else if (what === 'volume') casting.volume(level(a), b === true)
  else if (what === 'say' && typeof a === 'string') casting.say(a)
  else if (what === 'stop') {
    const session = casting
    void session.stop()
  }
})

// --- the settings window --------------------------------------------------------------------

function openSettings() {
  if (settingsWin) {
    settingsWin.show()
    settingsWin.focus()
    return
  }
  note = null
  settingsWin = new BrowserWindow({
    width: 540,
    height: 860,
    minWidth: 440,
    minHeight: 400,
    title: 'Settings',
    backgroundColor: '#0b1c2c',
    show: false,
    autoHideMenuBar: true,
    minimizable: false,
    fullscreenable: false,
    icon: MAC ? undefined : ICON,
    ...ownTitleBar(),
    webPreferences: {
      preload: join(__dirname, 'preload.js'),
      contextIsolation: true,
      sandbox: true,
      nodeIntegration: false,
      spellcheck: false,
      additionalArguments: [`--humpback-app=${app.getVersion()}`, barArgument()],
    },
  })
  settingsWin.once('ready-to-show', () => settingsWin?.show())
  // Keys pressed while a shortcut listens are its keys: they go to it (and not to the menu,
  // so ⌘W or Ctrl+Q can be set too). Escape cancels; otherwise it closes the window.
  settingsWin.webContents.on('before-input-event', (e, input) => {
    if (input.type !== 'keyDown') return
    if (!recording) {
      if (input.key === 'Escape' && !input.meta && !input.control && !input.alt && !input.shift) settingsWin?.close()
      return
    }
    e.preventDefault()
    onKeys(recordKey(input, MAC))
  })
  settingsWin.on('blur', stopRecording)
  settingsWin.on('closed', () => {
    settingsWin = null
    stopRecording()
  })
  void settingsWin.loadFile(SETTINGS_SCREEN)
}

const fromSettings = (e: IpcMainInvokeEvent) =>
  Boolean(settingsWin) && e.sender === settingsWin?.webContents && (e.senderFrame?.url ?? '').startsWith('file:')

const currentView = () =>
  settingsView(settings, { mac: MAC, version: app.getVersion(), failed, recording, note, update: updateLabel(update) })

/** Show the settings window what's what, after a change. */
function showSettings() {
  if (settingsWin && !settingsWin.isDestroyed()) settingsWin.webContents.send(CHANNEL.settingsChanged, currentView())
}

ipcMain.handle(CHANNEL.settingsView, (e) => (fromSettings(e) ? currentView() : null))

ipcMain.handle(CHANNEL.settingsChange, (e, sent: unknown) => {
  const change = fromSettings(e) ? settingsChange(sent) : null
  if (change) onSettingsChange(change)
})

function onSettingsChange(change: SettingsChange) {
  note = null
  switch (change.kind) {
    case 'toggle':
      if (change.setting === 'track' || change.setting === 'paused') settings.notifications[change.setting] = change.on
      else settings[change.setting] = change.on
      if (change.setting === 'updates' && change.on) void lookForUpdate(false)
      save()
      break
    case 'record':
      recording = change.action
      registerShortcuts()
      break
    case 'stop':
      return stopRecording()
    case 'clear':
      settings.shortcuts = assign(settings.shortcuts, change.action, null, MAC).shortcuts
      recording = null
      save()
      registerShortcuts()
      break
    case 'defaults':
      settings.shortcuts = { ...DEFAULTS.shortcuts }
      recording = null
      save()
      registerShortcuts()
      break
    case 'check-updates':
      void lookForUpdate(true)
      break
    case 'update':
      return onUpdate()
    case 'change-server':
      return changeServer()
  }
  showSettings()
}

/** Keys pressed for the shortcut listening: set them, or say what's wrong with them. */
function onKeys(recorded: ReturnType<typeof recordKey>) {
  if (!recording || 'waiting' in recorded) return
  if ('cancel' in recorded) return stopRecording()
  if ('problem' in recorded) {
    note = recorded.problem
    return showSettings()
  }
  const { shortcuts, moved } = assign(settings.shortcuts, recording, recorded.accelerator, MAC)
  settings.shortcuts = shortcuts
  note = moved ? `Taken from “${ACTION_NAMES[moved]}”, which now has none.` : null
  recording = null
  save()
  registerShortcuts()
  showSettings()
}

function stopRecording() {
  if (!recording) return
  recording = null
  registerShortcuts()
  showSettings()
}
