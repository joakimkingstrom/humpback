# Plekstender for desktop

Your server's Play in an app of its own, for macOS, Windows and Linux. The app adds what a browser tab can't:

- **Shortcuts that work from anywhere**, even when the app isn't in front. Ctrl+Alt (⌘⌥ on a Mac) with:
  - P: play or pause
  - → and ←: next and previous
  - M: MOAR!
  - 1–5: rate the track playing

  The system's media keys work too, through Play.

- **Notifications** when a track starts (with its cover) and when the music's paused. Each can be turned off in the menu.
- **The tray** (the menu bar on a Mac), showing what's playing, with the controls and stars.
- **Keeps playing** when the window's closed, if you want it to. That's on by default; quit from the tray or the menu.

It's a shell around your server's own Play (`/play`): everything else is your server's. An update to the server reaches the app with nothing to install.

## How it fits together

- `src/main.ts`: the app (Electron's main process). It runs the window, tray, menu, shortcuts and notifications, and keeps the settings.
- `src/preload.ts`: the only code inside the window. On your server's pages it gives Play the bridge, `window.plekstender.native`. Play's side is `frontend/src/player/native.ts`: it tells the app what's playing and does what the app asks.
- `src/bridge.ts`: the bridge's types and version. A new version of the app can add to the bridge; Play checks the version before it uses anything new.
- `src/connect/`: the screen that asks for your server's address. It shows on the first start, from **Change server…**, and when the server doesn't answer.

The window only loads your server and Plex's sign-in. Other links open in your browser.

## Settings

Kept in `settings.json` in the app's data folder:

| System  | Folder                                      |
| ------- | ------------------------------------------- |
| macOS   | `~/Library/Application Support/Plekstender` |
| Windows | `%APPDATA%\Plekstender`                     |
| Linux   | `~/.config/Plekstender`                     |

The shortcuts are there too, under `shortcuts`. Each one is an [Electron accelerator](https://www.electronjs.org/docs/latest/api/accelerator), or `null` to turn it off. Restart the app after changing them.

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

## Releases

`.github/workflows/desktop.yml` checks and builds the app on every pull request and push that changes it. On main, it releases each new version: raise `version` in `package.json` to make one.

- The releases are tagged `desktop-v<version>` and are never marked latest. The latest release is always the server's: the website reads the API's description from it.
- A change only to `clients/` doesn't run the server's CI, so it never makes a server image or a server release.

### Updates

The app looks for a new version shortly after it starts, then every six hours. It finds its newest release itself, from GitHub's list of the repository's releases. electron-updater's own GitHub lookup only reads the latest release, which is always the server's. The new version downloads in the background and is installed when the app quits. The tray and the menu offer **Restart to update** once it's ready.

- **Update by itself** in the menu turns the looking off; **Check for updates…** looks now.
- A copy that can't update itself shows **Download Plekstender …** instead, linking to the release's page. That's an unsigned Mac app (macOS only installs signed updates), or a run from source.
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
