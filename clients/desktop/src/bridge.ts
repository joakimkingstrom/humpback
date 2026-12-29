/**
 * The bridge between the desktop app and Play, as your server serves it: what Play can tell the
 * app (`window.humpback.native`), and what the app asks Play to do. Play looks for it and,
 * in a plain browser, where there's none, does what it always has.
 *
 * Versioned: a change that an older Play wouldn't understand gets a new version, and Play
 * checks `version` before using what's new. (Only types here: the preload can't load more.)
 */

export const BRIDGE_VERSION = 10
// 1: what's playing, and the commands.
// 2: going back and forward (`onHistory`, `twoFingerSwipe`), and Reload done by Play (`handles`,
//    the `reload` command).
// 3: the title bar drawn by Play (`handles(['titlebar'])`, `titleBar`, `colours`).
// 4: signing in from your browser (`signInWithBrowser`, `cancelSignIn`, `accessSeen`).
// 5: Undo on a shortcut's rating (`rate`'s `id`, the `undo-rating` command, sent only once Play
//    `handles(['undo-rating'])`).
// 6: how the person rates (`scale` and `like` on what's playing), and `rate`'s `rating`: what
//    the tray and the shortcuts give as they rate (halves, a like), which a Play that sends
//    `scale` understands (an older one goes by `stars`).
// 7: for the Mac widget: the time, the DJ, the buttons that work, and what's next on what's
//    playing; the `dj`, `play-item` and `now-playing` commands.
// 8: public links opened in the app: the `shared` command (sent only once Play
//    `handles(['shared'])`), and `openLink` for one that isn't in the library here.
// 9: the mini window (`openMini`, `closeMini`), and in that window, its own `mini`.
// 10: casting to a Chromecast, and on a Mac AirPlay (`cast`).

/** What the app asks Play to do: from a shortcut, the tray or the menu. */
export type Command =
  | { kind: 'play-pause' }
  | { kind: 'next' }
  | { kind: 'previous' }
  | { kind: 'moar' }
  /** Rate the track playing: 1 to 5 stars (kept as 2 to 10); (6) `rating`, 1 to 10, as the
   * person rates (a half star, a like), and `stars` its whole stars for an older Play. */
  | { kind: 'rate'; stars: 1 | 2 | 3 | 4 | 5; rating?: number; id?: number }
  /** (2) Reload (the menu's, ⌘R), sent only once Play has said it `handles` it: Play reloads
   * keeping the music going. `fully`: the whole page (⇧⌘R), carrying on where it was. */
  | { kind: 'reload'; fully: boolean }
  /** (5) Undo the rating a shortcut made (its `rate` command's `id`): its notification's Undo. */
  | { kind: 'undo-rating'; id: number }
  /** (7) Turn the DJ off (null), or on: this one (a station's own, or the guest DJ). */
  | { kind: 'dj'; dj: string | null }
  /** (7) Play this queue item (one of `upNext`); nothing if it's left the queue. */
  | { kind: 'play-item'; id: number }
  /** (7) Open Now playing. */
  | { kind: 'now-playing' }
  /** (8) Open a public link: in the library here, or with `openLink`. */
  | { kind: 'shared'; link: string; token: string }

/** (2) What Play can do itself when the app asks: Reload, (3) drawing the title bar, (5) undoing
 * a shortcut's rating, (8) opening public links. */
export type Handled = 'reload' | 'titlebar' | 'undo-rating' | 'shared'

/** (2) Whether the window can go back and forward. */
export type History = { back: boolean; forward: boolean }

/** What's playing, as Play tells the app (null: nothing). */
export type NowPlaying = {
  /** The same for as long as the same track plays (its queue item). */
  key: string
  title: string
  artist: string | null
  album: string | null
  /** The cover's address on the server (absolute), for the notification. */
  cover: string | null
  playing: boolean
  /** 0 to 10 (half stars), or null. */
  rating: number | null
  /** (6) How the person rates: five stars with halves, whole stars, or likes and dislikes; and
   * what a like is kept as (6, 8 or 10). None from an older Play: whole stars. */
  scale?: 'half' | 'whole' | 'thumbs'
  like?: number
  /** (7) Where in the track: `position` seconds at `at` (ms since 1970), of `duration`. Told
   * again when it jumps (a pause, a seek), not as it runs. */
  time?: { position: number; duration: number; at: number }
  /** (7) The DJ on now (a station's own, or the guest DJ; null: none), and the one turning it
   * on brings back. */
  dj?: { on: string | null; last: string | null; station: boolean }
  /** (7) Whether previous and next work (a station's rules can stop them). */
  can?: { previous: boolean; next: boolean }
  /** (7) The next few tracks, by their queue items. */
  upNext?: UpNext[]
}

/** (7) A track coming up: its queue item, for `play-item`, and its small cover's address. */
export type UpNext = { id: number; title: string; artist: string | null; cover: string | null }

export type NativeBridge = {
  version: number
  platform: 'darwin' | 'win32' | 'linux'
  /** The app's own version (0.1.0). */
  app: string
  /** What's playing changed: the tray, the window's title and the notifications follow it. */
  nowPlaying(now: NowPlaying | null): void
  /** Commands from the app; returns a function that stops listening. */
  onCommand(listener: (command: Command) => void): () => void
  /** (2) Whether the window can go back and forward: now, and whenever it changes. Returns a
   * function that stops listening. */
  onHistory(listener: (history: History) => void): () => void
  /** (2) What Play does itself when asked: the app then sends it those commands instead of
   * doing them (until the page is loaded again). */
  handles(what: Handled[]): void
  /** (2) Whether a two-finger sideways swipe goes back and forward: macOS's "Swipe between
   * pages" setting (on as it comes), and on elsewhere. */
  twoFingerSwipe: boolean
  /** (3) The room the window's own buttons take at the top's left and right, in pixels, once
   * Play says it `handles` the title bar: its header then is the title bar, with the window's
   * buttons in it (null: the window has its usual title bar). */
  titleBar: { left: number; right: number } | null
  /** (3) Play's colours, for the window buttons' strip on Windows and Linux: plain colours
   * (#rrggbb, rgb()), as they change. */
  colours(colours: { background: string; text: string }): void
  /** (4) Sign in from your browser, where passkeys and sign-in providers work: the app opens
   * your server's /app-sign-in page and waits for the code it sends back. Play swaps the code
   * and the secret for a session. A problem to show, or null when cancelled. */
  signInWithBrowser(): Promise<BrowserSignIn>
  /** (4) Stop waiting for the browser. */
  cancelSignIn(): void
  /** (4) Whether the window has been through Cloudflare Access's sign-in since the app
   * started: then your browser may ask for it too. */
  accessSeen(): Promise<boolean>
  /** (8) Show a public link's own page, in a window of the app's. */
  openLink(link: string): void
  /** (9) Open Play's mini window (its /mini page) for the page with this id, or show it. */
  openMini(id: string): void
  /** (9) Close it (Play, or the mini window itself). */
  closeMini(): void
  /** (9) In the mini window: the window itself (null in any other). */
  mini: MiniWindow | null
  /** (10) Casting from the app itself: Google's own library, which Play uses in Chrome, doesn't
   * work here. */
  cast: NativeCast
}

/** (10) A Chromecast on the network, as Play lists it. */
export type CastTarget = { id: string; name: string; model: string | null; screen: boolean }

/** (10) A track for it: `url` and `cover` are links it fetches itself. */
export type CastTrack = {
  url: string
  contentType: string
  cover: string | null
  title: string
  artist: string
  album: string
  itemKey: number
}

/** (10) What happens while casting. */
export type CastEvent =
  /** It's casting to this one (told again to a page that starts listening). */
  | { kind: 'casting'; target: CastTarget }
  /** Where it is: as it changes, and twice a second as it plays. */
  | { kind: 'playing'; state: 'playing' | 'paused' | 'buffering'; time: number }
  /** The track came to its end, or couldn't be played. */
  | { kind: 'finished' }
  | { kind: 'failed' }
  /** Something from Humpback's own receiver (JSON). */
  | { kind: 'message'; text: string }
  /** It's over: stopped here (or this Mac chosen in AirPlay's picker), ended on the device (or
   * taken over, or gone), or the line was lost. */
  | { kind: 'over'; why: 'stopped' | 'ended' | 'lost' }

/** (10) Casting. */
export type NativeCast = {
  /** Look for Chromecasts: the whole list each time it changes. Returns a function that stops
   * looking. (macOS asks once whether the app may use the local network.) */
  look(listener: (targets: CastTarget[]) => void): () => void
  /** Cast to one that was found, with this receiver (its app id). Whether it worked (`unproven`:
   * it couldn't prove it's a real Chromecast, so it was sent nothing). */
  start(id: string, receiver: string): Promise<boolean | 'unproven'>
  stop(): void
  /** On a Mac: show Apple's AirPlay picker at this place in the page. A speaker or TV chosen there
   * comes as `casting` (its id: `airplay`), and then goes as a Chromecast does. Whether it could
   * be shown. */
  pickAirPlay?(at: { x: number; y: number; width: number; height: number }): Promise<boolean>
  /** Play a track on it, from `at` seconds. Whether it took it. */
  load(track: CastTrack, at: number, autoplay: boolean): Promise<boolean>
  play(): void
  pause(): void
  seek(seconds: number): void
  volume(level: number, muted: boolean): void
  /** Something for Humpback's own receiver (JSON). */
  say(message: string): void
  onEvent(listener: (event: CastEvent) => void): () => void
}

/** (9) How the mini window is: with the system's frame or without one, and over the other
 * windows or not. */
export type MiniLook = { frame: boolean; onTop: boolean }

/** (9) What the mini window's page can do with its window. */
export type MiniWindow = {
  /** How it is, now and as it changes. Returns a function that stops listening. */
  onLook(listener: (look: MiniLook) => void): () => void
  /** Change it. (With or without a frame, it's another window with the same page.) */
  setLook(change: Partial<MiniLook>): void
  /** Whether the pointer is over the window: without a frame, the page itself hears nothing of a
   * pointer over the parts the window's moved by. Returns a function that stops listening. */
  onPointer(listener: (over: boolean) => void): () => void
  /** Bring the app's window forward. */
  showApp(): void
}

/** (4) What signing in from the browser comes to. */
export type BrowserSignIn = { code: string; secret: string } | { problem: string } | null

/** The channels between the preload and the app's main process. */
export const CHANNEL = {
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
} as const
