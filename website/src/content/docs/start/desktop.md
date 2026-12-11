---
title: On a computer
description: Humpback for desktop, for macOS, Windows and Linux.
---

Play works in any browser. **Humpback for desktop** is Play in an app of its own, for macOS, Windows and Linux. It adds what a browser tab can't do:

- **Shortcuts that work from anywhere**, even with another app in front. Hold Ctrl+Alt (⌘⌥ on a Mac) and press:
  - **P**: play or pause
  - **→** and **←**: next and previous track
  - **M**: MOAR!
  - **1** to **5**: rate the track playing, in stars

  Your keyboard's media keys work too.
- **Notifications** when a track starts (with its cover) and when the music's paused. Each can be turned off in the app's settings.
- **The tray** (the menu bar on a Mac) shows what's playing, with the controls and the stars.
- **Closing the window keeps the music playing.** Quit from the tray or the menu. You can turn this off in the app's settings.
- **An equaliser for each output**: the speakers and the headphones each keep their own. See [Settings](/play/settings/#equaliser).

## Getting it

Download it from the [desktop releases on GitHub](https://github.com/joakimkingstrom/humpback/releases?q=desktop-v&expanded=true). These are tagged `desktop-v…`:

- **macOS** (Apple silicon and Intel): the `.dmg`
- **Windows**: the `-windows-setup.exe`
- **Linux**: the `.AppImage`, or the `.deb` for Debian and Ubuntu

The first time it opens, it asks for your server's address, the one you open in a browser. Then you sign in with Plex: that opens in your browser, so Continue with Google, Apple and passkeys work as they do there. Once Plex says yes, the app carries on by itself, and you can close the tab. To connect to another server, choose **Change server…** in the app's menu.

## Updates

Everything you see in the app comes from your server, so when you update Humpback, the app has the new version too, with nothing to install. The app itself only needs a new version for new desktop features, such as new shortcuts. Those come as new desktop releases.

The app looks for a new desktop release shortly after it starts, then every few hours. It downloads it in the background and installs it when you quit; **Restart to update** in the tray does it straight away. **Check for updates…** in the menu looks now, and **Update by itself** in the settings turns the looking off.

On a Mac, the app can only update itself if it's signed. Until it is, the tray offers **Download Humpback …** instead, which opens the release to download.

## Settings

**Settings…** is in the app's menu (⌘, on a Mac, Ctrl+, elsewhere) and in the tray. It has your server, the shortcuts, the notifications, keeping the music playing when the window's closed, and updates. Changes count straight away.

To change a shortcut, click its keys, then press the ones you want. Escape cancels, and the cross beside it turns it off. The arrow at the top puts them all back as they were.

- Hold ⌘, ⌥ or ⌃ (Ctrl or Alt elsewhere) with the key, so typing in other apps doesn't set it off. F1 to F24 can be used on their own.
- Keys another shortcut had move to the new one, and the settings say so.
- If another app already has the keys, the shortcut is marked in red: it won't work until one of them gives the keys up.
