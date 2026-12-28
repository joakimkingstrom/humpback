# Humpback for desktop

Your server's Play in an app of its own, for macOS, Windows and Linux. The app adds what a browser tab can't:

- **Shortcuts that work from anywhere**, even when the app isn't in front. Ctrl+Alt (⌘⌥ on a Mac) with:
  - M: MOAR!
  - 1–5: rate the track playing (a notification says so, with Undo)

  Play or pause, next and previous have no shortcut at first: the system's media keys do them, through Play. You can give them keys in the settings.

- **Notifications** when a track starts (with its cover), and, if you turn it on, when the music's paused. They clear themselves after a while.
- **The tray** (the menu bar on a Mac), showing what's playing, with the controls and stars.
- **A widget on the Mac** (macOS 14 or later), on the desktop or in Notification Centre: what's playing, with its buttons, in three sizes.
  - Small: the cover, with play and pause.
  - Medium: the cover and what's playing, the rating (as the person rates), the progress bar, previous, play and pause, next, the DJ, and MOAR!
  - Large: the same, plus Up next, where a click plays a track.

  The DJ's logo turns the DJ off, or on again when it's dimmed. **Edit Widget** chooses which DJ that is: the last one, or one by name. A click anywhere else opens the app at Now playing.

- **Keeps playing** when the window's closed, if you want it to. That's on by default; quit from the tray or the menu.
- **Back and forward as in a browser**: the header's arrows, ⌘[ and ⌘] (Ctrl+[ and Ctrl+] elsewhere), ⌘← and ⌘→ (Alt+← and Alt+→), a mouse's back and forward buttons, and swiping sideways on a trackpad (two fingers, or three when macOS is set to that). This works before you've signed in too, on your server's sign-in page and on a sign-in provider's pages.
- **Reload keeps the music playing**: the header's reload button or ⌘R (Ctrl+R) fetches everything again and draws the page afresh, while the player carries on. When your server has a new version, or with ⇧⌘R (Reload fully), the whole page loads again and the music carries on where it was once it has.
- **Signing in from your browser**, where passkeys and sign-in providers work: the app opens your server's sign-in page there, and comes back signed in. A name and password still work in the app.
- **Goes by your computer's name** (`src/device.ts`): your server hears which computer this is, so your other players can carry on from "Humpback on Studio Mac". On a Mac it's the name in Sharing settings, elsewhere the host name. It goes to your server only, in the `X-Humpback-Device` header.
- **The mini window**: Now playing in a small window of its own, from the right end of the play bar. Make it any size, with the system's frame or without one, and let it stay on top or not. The app remembers how you left it.
- **Casting**: the Cast button lists the Chromecasts on your network, and plays on the one you choose. macOS asks once whether Humpback may look for devices on the local network. On a Mac, AirPlay is first in the list: it opens Apple's own picker of speakers and TVs.
- **The title bar is the app's**, in its colours: Play's header is the title bar, with the window's buttons in it, and any other page (a sign-in page, say) has a strip at the top to drag the window by.

It's a shell around your server's own Play (`/play`): everything else is your server's. An update to the server reaches the app with nothing to install.

## How it fits together

- `src/main.ts`: the app (Electron's main process). It runs the window, tray, menu, shortcuts and notifications, and keeps the settings.
- `src/preload.ts`: the only code inside the window. On your server's pages it gives Play the bridge, `window.humpback.native`. Play's side is `frontend/src/player/native.ts`: it tells the app what's playing and does what the app asks.
- `src/navigation.ts`: back, forward and Reload in the window. Play does most of it (`frontend/src/appNavigation.ts` and `frontend/src/reload.ts`); the app tells it where the window can go, and sends it ⌘R once Play has said it handles it (the bridge's version 2).
- `src/browserSignIn.ts`: signing in from your browser. The app keeps a secret, opens your server's `/app-sign-in` page with its hash, and listens on 127.0.0.1 for the code the browser brings back; Play swaps the two for a session (the bridge's version 4).
- `src/titleBar.ts`: the window's own title bar. Play draws it as its header once it has said it handles it (the bridge's version 3); on Windows and Linux, the window's buttons take the page's colours.
- `src/miniWindow.ts`: the mini window, Play's `/mini` page in a window of its own (the bridge's version 9). It starts without the system's frame and stays over the other windows; both can be changed from the buttons that show with the pointer over it.
- `src/cast/`: casting (the bridge's version 10), as Google's library works only in Chrome. `find.ts` finds the Chromecasts (multicast DNS), `message.ts` packs and unpacks the protocol's messages, `session.ts` is the line to one of them, and `asked.ts` checks what the page asks for. `airplay.ts` is AirPlay on a Mac, over `native/airplay.swift` (Apple's player and picker). To have it when running from the sources: `bash native/build.sh`.
- `src/widget.ts` and `macos-widget/`: the Mac widget, a SwiftUI widget extension inside the app (`Contents/PlugIns`). The app writes what's playing into a folder the two share (the App Group `NMZYQ23YQ8.com.humpback.desktop`, which macOS gives the app through `native/widgets.node`) and asks macOS to draw the widget again. The widget's buttons write what they ask into the folder's `requests/` and signal the app, which passes it on to Play (the bridge's version 7). Its DJ logos are made from Play's with `macos-widget/update-dj-logos.py`.
- `src/links.ts`: public links opened in the app. "Open in Humpback" on a link's page opens `humpback://shared?link=…`, and the app takes only a public link's https address from it. Play looks for it in your library (the bridge's version 8) and opens the album there. If it isn't there, or you aren't signed in, the link's own page opens in a window of its own (`showLink` in `src/main.ts`), with nothing of the app: no bridge, no permissions, no downloads, and a session of its own. A broadcast's link (`/live/…`) always opens in that window.
- `src/bridge.ts`: the bridge's types and version. A new version of the app can add to the bridge; Play checks the version before it uses anything new.
- `src/connect/`: the screen that asks for your server's address. It shows on the first start, from **Change server…**, and when the server doesn't answer.
- `src/settings-screen/`: the settings window's page. `src/settingsScreen.ts` makes what it shows and checks what it asks for; `src/keys.ts` turns the keys pressed into a shortcut.

The window only loads your server, and other links open in your browser. Signing in on another site stays in the window, as long as your server sent it there: your OpenID Connect provider, or Cloudflare Access in front of the server. Once you're back on your server, signed in, that site's links open in the browser again (`SignInTrip` in `src/server.ts`).

## Settings

Kept in `settings.json` in the app's data folder:

| System  | Folder                                   |
| ------- | ---------------------------------------- |
| macOS   | `~/Library/Application Support/Humpback` |
| Windows | `%APPDATA%\Humpback`                     |
| Linux   | `~/.config/Humpback`                     |

They're changed in the app's **Settings…** (⌘, on a Mac, Ctrl+, elsewhere, or from the tray): the server, the shortcuts, the notifications, keeping playing and updates. Each change counts at once.

- **Shortcuts:** click one, then press the keys. Escape cancels. Keys another shortcut had move to this one (the window says so), and a shortcut another app already has is marked: it won't work until one of them gives the keys up. A key needs ⌘, ⌥ or ⌃ with it (Ctrl or Alt elsewhere), so it isn't taken from every app; F1–F24 can be on their own.
- In the file, each shortcut is an [Electron accelerator](https://www.electronjs.org/docs/latest/api/accelerator), or `null` for none.

## Working on it

```sh
cd clients/desktop
npm install
npm start            # builds, then opens the app
npm test             # and npm run lint, npm run format:check, npm run typecheck
npm run dist         # the installers for this system, in release/
```

To try Play's changes in the app, point it at a server running your branch (**Change server…**). A local Vite server works too, for example `http://localhost:5173`.

On a Mac with signing certificates in the keychain, `npm run dist` tries to sign with them. To build unsigned, use `CSC_IDENTITY_AUTO_DISCOVERY=false npm run dist`.

On a Mac, `npm run dist` also builds the widget and `widgets.node`, which needs Xcode (`scripts/after-pack.cjs` puts them in the app and signs the widget). The widget's Xcode project is made from `macos-widget/project.yml` with [XcodeGen](https://github.com/yonaskolb/XcodeGen) when it's installed, and kept in the repository for when it isn't: run `xcodegen` in `macos-widget/` after adding or removing a file. macOS only shows the widget from a signed app. To work on how it looks, open `macos-widget/HumpbackWidget.xcodeproj` and use its previews.

## Releases

`.github/workflows/desktop.yml` checks and builds the app on every pull request and push that changes it. On main, it releases each new version: raise `version` in `package.json` to make one.

- The releases are tagged `desktop-v<version>` and are never marked latest. The latest release is always the server's: the website reads the API's description from it.
- A change only to `clients/` doesn't run the server's CI, so it never makes a server image or a server release.

### Updates

The app looks for a new version shortly after it starts, then every six hours. It finds its newest release itself, from GitHub's list of the repository's releases. electron-updater's own GitHub lookup only reads the latest release, which is always the server's. The new version downloads in the background and is installed when the app quits. The tray and the menu offer **Restart to update** once it's ready.

- **Update by itself** in the settings turns the looking off; **Check for updates…** (in the menu, and in the settings) looks now.
- A copy that can't update itself shows **Download Humpback …** instead, linking to the release's page. That's an unsigned Mac app (macOS only installs signed updates), or a run from source.
- Each release carries what the app updates from: `latest.yml` (Windows), `latest-mac.yml`, `latest-linux.yml` and `latest-linux-arm64.yml`, and the blockmaps that let it fetch only what changed.

### Signing

Without these repository secrets the builds are unsigned, and macOS and Windows warn the first time they're opened. With them, CI signs the builds from main, and notarises the Mac one.

| Secret                                                     | What                                                                                  |
| ---------------------------------------------------------- | ------------------------------------------------------------------------------------- |
| `MAC_CERTIFICATE`                                          | A **Developer ID Application** certificate and its key, exported as .p12, then base64 |
| `MAC_CERTIFICATE_PASSWORD`                                 | The .p12's password                                                                   |
| `APPLE_ID`, `APPLE_APP_SPECIFIC_PASSWORD`, `APPLE_TEAM_ID` | For notarising                                                                        |
| `WINDOWS_CERTIFICATE`, `WINDOWS_CERTIFICATE_PASSWORD`      | A code-signing certificate (.pfx as base64) and its password                          |

An **Apple Distribution** certificate (for the App Store) won't do: apps outside the store need **Developer ID Application**.
